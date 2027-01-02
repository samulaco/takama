// Tests of ui/board-model.js: an agent's edits, controls, layouts and looks on the board.
import test from 'node:test'
import assert from 'node:assert/strict'
import {
  patchNodes,reach,choose,arrange,layOut,styleOf,spoken,limit,normalizeNode,colorFor,identity,isVector,shapeable,tied,paintable,palette,
  mid,rect,bounds,intersects,anchorAt,at,edge,line,freeSpot,endpoints,packArrow,strokeOf,withGroup,copies,without,
  onScreen,barSpot,centred,zoomed,distance,between,thread
} from '../board-model.js'

const n=(id,more={})=>({id,kind:'note',x:0,y:0,w:100,h:50,...more})

test('an agent’s edit joins the open board without touching what Robin changed since',()=>{
  const typing=n('a',{text:'Robin is typ',x:5}), list=[typing,n('mine')]
  const out=patchNodes(list,[n('a',{text:'old'}),n('gone')],[n('a',{text:'old',y:40,look:{warmth:.2}}),n('new',{by:'x'})])
  assert.equal(out[0],typing)
  assert.deepEqual([typing.text,typing.x,typing.y,typing.look],['Robin is typ',5,40,{warmth:.2}])
  assert.deepEqual(out.map(o=>o.id),['a','mine','new'])
})
test('undoing an agent’s edit takes its objects and fields away again',()=>{
  const out=patchNodes([n('a',{y:40,look:{blur:2}}),n('b')],[n('a',{y:40,look:{blur:2}}),n('b')],[n('a')])
  assert.deepEqual(out,[n('a')])
})

const panel={controls:[
  {id:'w',type:'slider',label:'Warmth',prop:'warmth',min:-1,max:.5,targets:['p','q']},
  {id:'l',type:'choice',label:'Look',targets:['p'],options:[{label:'Dawn',set:{warmth:.9,contrast:.8}},{label:'Plain'}]},
  {id:'m',type:'toggle',label:'Mute',set:{saturation:0},targets:['p']},
  {id:'c',type:'slider',label:'Columns',prop:'columns',min:1,max:4,targets:['p','q']}
],values:{w:.1,l:null,m:false,c:2}}
test('controls reach only their targets, and switching back leaves nothing behind',()=>{
  const dawn={...panel,values:choose(panel,panel.controls[1],'Dawn')}
  assert.equal(dawn.values.w,.5)
  const a=reach(dawn)
  assert.deepEqual(a.things.p.look,{warmth:.5,contrast:.8})
  assert.deepEqual(a.things.q.look,{warmth:.5})
  assert.deepEqual(a.grid.columns,{value:2,targets:['p','q']})
  const back=reach({...dawn,values:choose(dawn,panel.controls[1],'Plain')})
  assert.equal(back.things.p.look.contrast,undefined)
  assert.ok(back.things.p.touched.has('contrast'))
  assert.equal(reach({...panel,values:{...panel.values,m:true}}).things.p.look.saturation,0)
})
test('a grid keeps sizes and never overlaps',()=>{
  const out=arrange([n('a',{x:10,y:10}),n('b',{w:200,h:90}),n('c')],2,20)
  assert.deepEqual(out,{a:{x:0,y:0},b:{x:120,y:0},c:{x:0,y:110}})
})
test('looks become styles, and settings become words',()=>{
  assert.equal(styleOf().filter,'none')
  assert.equal(styleOf({brightness:1.2,blur:3}).filter,'brightness(1.2) blur(3px)')
  assert.equal(styleOf({zoom:2,panx:1}).transform,'translate(-50%,0%) scale(2)')
  assert.equal(spoken(panel).split('\n')[1],'- Look: not chosen')
})
test('a new layout gives callouts their room, moves what sits below, and goes back exactly',()=>{
  const board=[n('p',{h:100}),n('q',{x:140,h:100}),n('c',{kind:'callout',x:150,y:120,anchor:{id:'q'}}),
    n('under',{y:130}),n('aside',{x:900,y:400}),n('panel',{x:0,y:300})]
  const go=(list,cols)=>{const out=layOut(list,list.slice(0,2),cols,40,'panel');return list.map(o=>({...o,...out[o.id]}))}
  const one=go(board,1), y=Object.fromEntries(one.map(o=>[o.id,[o.x,o.y]]))
  assert.deepEqual(y,{p:[0,0],q:[0,140],c:[10,260],under:[0,270],aside:[900,400],panel:[0,300]})
  assert.deepEqual(go(one,2),board)
})

// -- kinds of object ------------------------------------------------------------------------------
test('an object gets an id, a place and a size, whatever was missing',()=>{
  const raw={kind:'note',text:'a'}, made=normalizeNode(raw)
  assert.deepEqual([made.x,made.y,made.w,made.h],[-117,-91,234,182])
  assert.match(made.id,/^b-/)
  assert.equal(raw.id,undefined)
  assert.deepEqual(normalizeNode({id:'k',kind:'unknown',x:5,y:6,w:-1,h:'tall'}),{id:'k',kind:'unknown',x:5,y:6,w:370,h:280})
  assert.deepEqual(normalizeNode(n('a',{x:1})),n('a',{x:1}))
})
test('an object’s colour is its own, or its kind’s',()=>{
  assert.equal(colorFor({kind:'note',color:'#ABCDEF'}),'#ABCDEF')
  assert.deepEqual(['note','text','callout','arrow'].map(kind=>colorFor({kind,color:'red'})),[palette[0],palette[1],palette[4],palette[0]])
})
test('what an object is decides when it is built again',()=>{
  assert.equal(identity(n('a',{text:'x'})),'note')
  assert.equal(identity({kind:'arrow',from:{id:'a'}}),'arrow')
  const file={id:'f',kind:'file',x:0,y:0,w:10,h:10,path:'a.png'}
  assert.equal(identity(file),identity({...file,x:9,w:99,look:{blur:1},color:'#000000',group:'g',edited:3}))
  assert.notEqual(identity(file),identity({...file,path:'b.png'}))
  assert.deepEqual([isVector({kind:'stroke'}),isVector({kind:'note'}),shapeable({kind:'file'}),shapeable({kind:'callout'})],[true,false,true,false])
  assert.deepEqual([tied({kind:'arrow',from:{id:'a'},to:{}}),tied({kind:'arrow',from:{u:0},to:{}}),tied({kind:'note',from:{id:'a'}})],[true,false,false])
  assert.deepEqual(paintable([{kind:'note'},{kind:'file'},{kind:'stroke'},{kind:'arrow'},{kind:'chat'}]).map(o=>o.kind),['note','stroke','arrow'])
})

// -- places and sizes -----------------------------------------------------------------------------
test('places and sizes',()=>{
  const a={x:0,y:0,w:100,h:50}
  assert.deepEqual(mid(a),{x:50,y:25})
  assert.deepEqual(rect({x:30,y:5},{x:10,y:25}),{x:10,y:5,w:20,h:20})
  assert.deepEqual(bounds([a,{x:-20,y:40,w:10,h:100}]),{x:-20,y:0,w:120,h:140})
  assert.deepEqual([intersects(a,{x:100,y:50,w:5,h:5}),intersects(a,{x:101,y:0,w:5,h:5}),intersects(a,{x:40,y:20,w:0,h:0})],[true,false,true])
  assert.equal(limit(7,0,5),5)
})
test('an anchor is a fraction of its object, and stays on it',()=>{
  const box={id:'b',x:100,y:100,w:200,h:100}
  assert.deepEqual(anchorAt(box,{x:150,y:175}),{id:'b',u:.25,v:.75})
  assert.deepEqual(anchorAt(box,{x:0,y:900}),{id:'b',u:0,v:1})
  assert.deepEqual(at({u:.25,v:.75},box),{x:150,y:175})
  assert.deepEqual(at({u:.25,v:.75},{...box,x:0,w:400}),{x:100,y:175})
})
test('a line leaves a box at its side and an ellipse at its curve',()=>{
  const box={kind:'rect',x:0,y:0,w:100,h:100}
  assert.deepEqual(edge(box,{x:250,y:50}),{x:100,y:50})
  assert.deepEqual(edge(box,{x:250,y:250}),{x:100,y:100})
  assert.deepEqual(edge(box,{x:60,y:60}),{x:50,y:50})
  const round=edge({...box,kind:'ellipse'},{x:250,y:250})
  assert.ok(Math.abs(Math.hypot(round.x-50,round.y-50)-50)<1e-9)
  assert.equal(line([[0,0],[1.234,5],[10,10.005]]),'M0.00,0.00 L1.23,5.00 L10.00,10.01')
})
test('a new object takes the nearest free place',()=>{
  const fresh={x:0,y:0,w:100,h:100}
  assert.deepEqual(freeSpot(fresh,[]),{x:0,y:0})
  assert.deepEqual(freeSpot(fresh,[{kind:'stroke',x:0,y:0,w:500,h:500}]),{x:0,y:0})
  const one=freeSpot(fresh,[{kind:'note',x:0,y:0,w:100,h:100}])
  assert.deepEqual([Math.round(one.x),Math.round(one.y)],[124,0])
  assert.deepEqual(freeSpot(fresh,[{kind:'note',x:-2000,y:-2000,w:4000,h:4000}]),{x:24,y:24})
})

// -- arrows and strokes ---------------------------------------------------------------------------
test('an arrow’s ends are its own fractions, or the sides of what it joins',()=>{
  const a={id:'a',kind:'rect',x:0,y:0,w:100,h:100}, b={id:'b',kind:'rect',x:300,y:0,w:100,h:100}
  const find=id=>[a,b].find(o=>o.id===id)
  assert.deepEqual(endpoints({x:10,y:20,w:100,h:50},find),[{x:10,y:20},{x:110,y:70}])
  assert.deepEqual(endpoints({x:10,y:20,w:100,h:50,from:{u:1,v:0},to:{u:0,v:1}},find),[{x:110,y:20},{x:10,y:70}])
  assert.deepEqual(endpoints({from:{id:'a'},to:{id:'b'}},find),[{x:100,y:50},{x:300,y:50}])
  assert.deepEqual(endpoints({x:0,y:0,w:10,h:10,from:{id:'a'},to:{id:'gone',u:1,v:1}},find),[{x:50,y:50},{x:10,y:10}])
})
test('an arrow’s box fits around its ends',()=>{
  const arrow={kind:'arrow',from:{id:'a'},to:{}}
  packArrow(arrow,{x:100,y:50},{x:300,y:150})
  assert.deepEqual([arrow.x,arrow.y,arrow.w,arrow.h],[94,44,212,112])
  assert.equal(arrow.from.id,'a')
  const [p,q]=endpoints({...arrow,from:{u:arrow.from.u,v:arrow.from.v}},()=>undefined)
  assert.deepEqual([Math.round(p.x),Math.round(p.y),Math.round(q.x),Math.round(q.y)],[100,50,300,150])
})
test('a stroke keeps its points as fractions of its box',()=>{
  const made=strokeOf([[10,10],[60,35],[110,10]],'#ff9896')
  assert.deepEqual(made,{x:7,y:7,w:106,h:31,kind:'stroke',points:[[.0283,.0968],[.5,.9032],[.9717,.0968]],color:'#ff9896'})
  assert.deepEqual(Object.keys(made),['x','y','w','h','kind','points','color'])
})

// -- groups, copies and removing ------------------------------------------------------------------
test('picking one of a group picks all of it',()=>{
  const all=[n('a',{group:'g'}),n('b',{group:'g'}),n('c'),n('d',{group:'h'})], alone=['c']
  assert.deepEqual(withGroup(all,['a']),['a','b'])
  assert.deepEqual(withGroup(all,['c','d','a']),['c','d','a','b'])
  assert.equal(withGroup(all,alone),alone)
  assert.deepEqual(withGroup(all,['gone']),['gone'])
})
test('copies get new ids and keep the links between them',()=>{
  let k=0
  const made=copies([
    n('a',{group:'g'}),n('b',{group:'g'}),
    {id:'ar',kind:'arrow',x:0,y:0,w:1,h:1,from:{id:'a'},to:{id:'outside'}},
    {id:'c',kind:'callout',x:0,y:0,w:1,h:1,anchor:{id:'b',u:0,v:0}},{id:'c2',kind:'callout',x:0,y:0,w:1,h:1,anchor:{id:'outside',u:0,v:0}}
  ],()=>'new'+(++k))
  assert.deepEqual(made.map(o=>o.id),['new1','new2','new3','new4','new5'])
  assert.deepEqual([made[0].group,made[1].group,made[0].x,made[0].y],['new6','new6',28,28])
  assert.deepEqual([made[2].from,made[2].to],[{id:'new1'},{}])
  assert.deepEqual([made[3].anchor.id,made[4].anchor.id],['new2','outside'])
})
test('removing an object frees what pointed at it',()=>{
  const all=[n('a'),n('b'),{id:'ar',kind:'arrow',from:{id:'a',u:0,v:0},to:{id:'b',u:1,v:1}},{id:'far',kind:'arrow',from:{id:'b'},to:{}},
    {id:'c',kind:'callout',anchor:{id:'a',u:0,v:0}},{id:'c2',kind:'callout',anchor:{id:'b',u:0,v:0}}]
  const {left,loose}=without(all,new Set(['a']))
  assert.deepEqual(left.map(o=>o.id),['b','ar','far','c','c2'])
  assert.deepEqual([left[1].from,left[1].to,left[3].anchor,left[4].anchor.id],[{u:0,v:0},{id:'b',u:1,v:1},undefined,'b'])
  assert.deepEqual(loose,['ar'])
  assert.deepEqual(without(all,new Set(['b'])).loose,['ar','far'])
  assert.deepEqual(without(left,new Set()).loose,[])
})

// -- the view -------------------------------------------------------------------------------------
test('a box on the board has a place on the page',()=>{
  const page={w:1000,h:600}
  assert.deepEqual(onScreen({x:0,y:0,w:100,h:50},{x:0,y:0,scale:1},page),{left:500,top:300,right:600,bottom:350})
  assert.deepEqual(onScreen({x:-100,y:10,w:100,h:50},{x:20,y:-30,scale:2},page),{left:320,top:290,right:520,bottom:390})
})
test('the bar of a selection goes above it, below it, or to the top of the frame',()=>{
  const f={x:25,y:124,w:950,h:400}, bar={w:200,h:40}
  assert.deepEqual(barSpot({left:400,top:300,right:600,bottom:350},f,bar),{left:500,top:246})
  assert.deepEqual(barSpot({left:400,top:130,right:600,bottom:200},f,bar),{left:500,top:210})
  assert.deepEqual(barSpot({left:400,top:130,right:600,bottom:500},f,bar),{left:500,top:118})
  assert.deepEqual(barSpot({left:-300,top:300,right:-100,bottom:350},f,bar),{left:106,top:246})
  assert.deepEqual(barSpot({left:1200,top:300,right:1400,bottom:350},f,bar),{left:894,top:246})
})
test('a view that frames a box, and one that zooms about a point',()=>{
  const page={w:1000,h:600}, f={x:0,y:100,w:1000,h:400}
  assert.deepEqual(centred({x:-50,y:-50,w:100,h:100},f,page),{scale:1,x:0,y:0})
  assert.deepEqual(centred({x:0,y:0,w:2000,h:400},f,page),{scale:.5,x:-500,y:-100})
  assert.deepEqual(centred({x:0,y:0,w:10,h:10},f,page,3),{scale:3,x:-15,y:-15})
  assert.equal(centred({x:0,y:0,w:1e9,h:1},f,page).scale,.08)
  const view={x:40,y:-10,scale:1}, point={x:100,y:50}, next=zoomed(view,2,point)
  assert.deepEqual(next,{scale:2,x:-60,y:-60})
  assert.deepEqual([point.x*view.scale+view.x,point.y*view.scale+view.y],[point.x*next.scale+next.x,point.y*next.scale+next.y])
  assert.deepEqual([zoomed(view,99,point).scale,zoomed(view,0,point).scale],[5,.08])
})
test('a trip between two views starts at one and ends at the other',()=>{
  const from={x:0,y:0,scale:1}, next={x:200,y:-100,scale:2}, flat={x:200,y:-100,scale:1}
  assert.deepEqual(between(from,next,0),from)
  assert.deepEqual(between(from,next,1),next)
  assert.deepEqual(between(from,flat,.5),{scale:1,x:100,y:-50})
  const part=between(from,next,.5)
  assert.ok(Math.abs(part.scale-Math.SQRT2)<1e-12&&part.x>0&&part.x<100)
  assert.equal(distance(from,flat),Math.hypot(200,100))
  assert.ok(Math.abs(distance(from,{x:0,y:0,scale:2})-Math.LN2*700)<1e-9)
  assert.equal(distance(from,from),0)
})
test('the thread of a traced line runs across or down, whichever is further',()=>{
  const a={x:0,y:0,w:100,h:100}
  assert.deepEqual(thread(a,{x:300,y:20,w:100,h:100}),{d:'M100,50C200,50 200,70 300,70',b:{x:300,y:70}})
  assert.deepEqual(thread(a,{x:20,y:-400,w:100,h:100}),{d:'M50,0C50,-150 70,-150 70,-300',b:{x:70,y:-300}})
  assert.deepEqual(thread(a,{x:110,y:0,w:100,h:100}).d,'M100,50C130,50 80,50 110,50')
})
