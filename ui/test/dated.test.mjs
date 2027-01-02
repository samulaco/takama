// Tests of ui/dated-model.js, the dated boards on a canvas, and of ui/board-sight.js, what a canvas loads.
import test from 'node:test'
import assert from 'node:assert/strict'
import {datedBoards,inBoard,nextBoard,taller,withContents,carried} from '../dated-model.js'
import {levelOf,heavy} from '../board-sight.js'

const n=(id,x,y,more={})=>({id,kind:'note',x,y,w:100,h:50,...more})
const s=(id,x,y,more={})=>({id,kind:'section',title:id,x,y,w:1000,h:400,...more})

test('the next board stands right of the last one, level with it, past anything in the way',()=>{
  assert.deepEqual(nextBoard([]),{x:-800,y:-320,w:1600,h:640})
  assert.deepEqual([nextBoard([n('a',0,20),n('b',300,90)])].map(b=>[b.x,b.y]),[[540,20]])
  assert.deepEqual([nextBoard([s('a',0,0),n('far',9000,0),s('b',2000,30)])].map(b=>[b.x,b.y]),[[3140,30]])
  assert.equal(nextBoard([s('a',0,0),n('wall',1500,1200)]).x,1740)
  assert.equal(nextBoard([s('a',0,0),n('below',1500,2600)]).x,1140)
})
test('boards are listed newest first, and hold what has its middle in them',()=>{
  const a=s('a',0,0,{at:'2026-12-29'}), b=s('b',2000,0,{at:'2026-12-30'}), nodes=[a,b,n('in',950,0),n('out',960,0),n('low',0,390)]
  assert.deepEqual(datedBoards(nodes).map(o=>o.id),['b','a'])
  assert.deepEqual(inBoard(a,nodes).map(o=>o.id),['in'])
})
test('a board grows around what is at its foot, and never shrinks',()=>{
  const a=s('a',0,0), b=s('b',2000,0)
  assert.deepEqual(taller([a,b,n('x',10,370),n('y',2010,10)]).map(([o,h])=>[o.id,h]),[['a',460]])
  assert.deepEqual(taller([a]),[])
})
test('a board is taken with what is in it and the comments on that',()=>{
  const a=s('a',0,0), nodes=[a,n('x',10,10),n('c',1200,0,{kind:'callout',anchor:{id:'x'}}),n('z',5000,0)]
  assert.deepEqual(withContents([a],nodes).map(o=>o.id),['a','x','c'])
  assert.deepEqual(withContents([nodes[3]],nodes).map(o=>o.id),['z'])
})
test('what goes to another canvas stands right of what is there, tied only to what comes along',()=>{
  const group=[n('x',500,500),n('c',600,600,{kind:'callout',anchor:{id:'gone',u:0,v:0}}),{...n('l',0,0),kind:'arrow',from:{id:'x'},to:{id:'gone'}}]
  const out=carried(group,[n('there',0,100)])
  assert.equal(out.find(o=>o.id==='x').x-out.find(o=>o.id==='l').x,500)
  assert.equal(Math.min(...out.map(o=>o.x)),240)
  assert.equal(Math.min(...out.map(o=>o.y)),100)
  assert.equal(out[1].anchor,undefined)
  assert.deepEqual([out[2].from.id,out[2].to.id],['x',undefined])
  assert.equal(group[1].anchor.id,'gone')
  assert.equal(carried([n('x',5,6)],[])[0].x,5)
})
test('a file is loaded near the view, small while it looks small, and let go far away',()=>{
  const sight={x:0,y:0,w:1000,h:600}, at=(x,now,scale=1,small=true)=>levelOf({x,y:0,w:300,h:400},now,{sight,scale,small})
  assert.equal(at(100,0),2)
  assert.equal(at(100,0,.5),1)
  assert.equal(at(100,2,.6),2)
  assert.equal(at(100,2,.5),1)
  assert.equal(at(100,0,.1,false),2)
  assert.deepEqual([at(1400,0),at(1600,0),at(1600,1),at(1600,2),at(2900,2),at(3100,2)],[2,0,1,2,2,0])
  assert(heavy({kind:'file'})&&!heavy({kind:'note'})&&!heavy({kind:'panel'}))
})
