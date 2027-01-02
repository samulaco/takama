// The board's rules, with no DOM: agents' edits, what a panel changes, the kinds of object, places and sizes, arrows, and where the view goes.
// Places and sizes are in board units, whatever the zoom. Anchors are fractions of an object, never pixels.

const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b)
export const limit=(n,min,max)=>Math.max(min,Math.min(n,max))
export const clone=data=>JSON.parse(JSON.stringify(data))

// -- agents' edits ---------------------------------------------------------------------------------

// Applies what changed between `basis` and `remote` to `list`, field by field, so the owner's newer changes stay.
// Objects are changed in place, which keeps the cursor of the one being typed in.
export function patchNodes(list,basis,remote){
  const was=new Map(basis.map(n=>[n.id,n])), now=new Map(remote.map(n=>[n.id,n])), here=new Set(list.map(n=>n.id))
  const out=[]
  for(const n of list){
    const before=was.get(n.id), after=now.get(n.id)
    if(before&&!after) continue
    if(before&&after) for(const key of new Set([...Object.keys(before),...Object.keys(after)])){
      if(same(before[key],after[key])) continue
      if(key in after) n[key]=structuredClone(after[key])
      else delete n[key]
    }
    out.push(n)
  }
  for(const n of remote) if(!was.has(n.id)&&!here.has(n.id)) out.push(structuredClone(n))
  return out
}

// -- panels and looks ------------------------------------------------------------------------------
export const LAYOUT=['columns','gap']
const NEAR=160   // board units from a callout to its object

// What a panel's controls ask of the objects they reach: {things:{id:{look,color,text}}, grid}.
// Uses the controls' values alone, so moving one back undoes exactly what it did.
export function reach(panel){
  const things={}, grid={}
  const on=id=>things[id]||=({look:{},touched:new Set()})
  const apply=(targets,set)=>{
    for(const [prop,value] of Object.entries(set)) for(const id of targets){
      if(LAYOUT.includes(prop)){(grid[prop]||={value,targets}).value=value;continue}
      on(id).look[prop]=value
    }
  }
  for(const c of panel.controls){
    const props=[c.prop,...Object.keys(c.set||{}),...(c.options||[]).flatMap(o=>Object.keys(o.set||{}))]
    for(const id of c.targets) for(const prop of props) if(prop&&!LAYOUT.includes(prop)&&prop!=='color'&&prop!=='text') on(id).touched.add(prop)
  }
  const value=c=>panel.values?.[c.id]
  for(const c of panel.controls) if(c.type==='choice') apply(c.targets,c.options.find(o=>o.label===value(c))?.set||{})
  for(const c of panel.controls){
    if(c.type==='slider'&&c.prop&&typeof value(c)==='number') apply(c.targets,{[c.prop]:value(c)})
    if(c.prop==='color'&&value(c)) for(const id of c.targets) on(id).color=value(c)
    if(c.prop==='text'&&value(c)) for(const id of c.targets) on(id).text=value(c)
  }
  for(const c of panel.controls) if(c.type==='toggle'&&value(c)&&c.set) apply(c.targets,c.set)
  return {things,grid}
}

// The panel's values after choosing a named look: sliders that share its settings move too.
export function choose(panel,control,option){
  const values={...panel.values,[control.id]:option}
  const set=control.options.find(o=>o.label===option)?.set||{}
  for(const c of panel.controls) if(c.type==='slider'&&c.prop in set) values[c.id]=limit(set[c.prop],c.min,c.max)
  return values
}

// Places objects in rows of `columns` from their top left corner, each at its own size.
export function arrange(nodes,columns,gap){
  const cols=Math.max(1,Math.round(columns)), left=Math.min(...nodes.map(n=>n.x)), top=Math.min(...nodes.map(n=>n.y))
  const widths=Array.from({length:cols},(_,c)=>Math.max(0,...nodes.filter((_,i)=>i%cols===c).map(n=>n.w)))
  const out={}
  let y=top
  for(let r=0;r<nodes.length;r+=cols){
    const row=nodes.slice(r,r+cols)
    let x=left
    row.forEach((n,c)=>{out[n.id]={x,y};x+=widths[c]+gap})
    y+=Math.max(...row.map(n=>n.h))+gap
  }
  return out
}

// New places for the targets in their grid, their callouts, and whatever sat under them.
// `self`, the panel being used, stays put.
export function layOut(all,targets,columns,gap,self){
  const on=new Map(targets.map(n=>[n.id,n]))
  const notes=all.filter(n=>n.kind==='callout'&&!on.has(n.id)&&on.has(n.anchor?.id))
  const cells=targets.map(n=>{
    let right=n.x+n.w, bottom=n.y+n.h
    for(const c of notes) if(c.anchor.id===n.id&&c.x<n.x+n.w+NEAR&&c.x+c.w>n.x-NEAR&&c.y<n.y+n.h+NEAR&&c.y+c.h>n.y-NEAR){
      right=Math.max(right,c.x+c.w)
      bottom=Math.max(bottom,c.y+c.h)
    }
    return {id:n.id,x:n.x,y:n.y,w:right-n.x,h:bottom-n.y}
  })
  const out=arrange(cells,columns,gap), low=n=>n.y+n.h
  for(const c of notes){
    const host=on.get(c.anchor.id), spot=out[host.id]
    out[c.id]={x:c.x+spot.x-host.x,y:c.y+spot.y-host.y}
  }
  const was=Math.max(...targets.map(low)), by=Math.max(...targets.map(n=>out[n.id].y+n.h))-was
  if(by){
    const left=Math.min(...targets.flatMap(n=>[n.x,out[n.id].x])), right=Math.max(...targets.flatMap(n=>[n.x+n.w,out[n.id].x+n.w]))
    for(const n of all){
      if(out[n.id]||n.id===self||n.kind==='chat'||n.from?.id||n.to?.id) continue
      if(n.y>=was&&n.x<right&&n.x+n.w>left) out[n.id]={x:n.x,y:n.y+by}
    }
  }
  return out
}

// A look as CSS: filter, opacity, tint, and the picture's place in its frame (pan runs edge to edge at any zoom).
export function styleOf(look={}){
  const v=(key,normal)=>typeof look[key]==='number'?look[key]:normal
  const filter=[['brightness',1],['contrast',1]].filter(([k,n])=>v(k,n)!==n).map(([k,n])=>`${k}(${v(k,n)})`)
  if(v('saturation',1)!==1) filter.push(`saturate(${v('saturation',1)})`)
  if(v('blur',0)) filter.push(`blur(${v('blur',0)}px)`)
  const warmth=limit(v('warmth',0),-1,1), zoom=v('zoom',1)
  return {
    filter:filter.join(' ')||'none',
    opacity:v('opacity',1),
    tint:warmth?(warmth>0?'#ff8a1f':'#2478ff'):'transparent',
    tintOpacity:Math.abs(warmth)*.6,
    transform:(zoom===1?'':`translate(${-v('panx',0)*(zoom-1)*50}%,${-v('pany',0)*(zoom-1)*50}%) scale(${zoom})`)+(v('flip',0)>=.5?' scaleX(-1)':'')||'none'
  }
}

// A panel's values in words, for a message to an agent.
export function spoken(panel){
  const say=(c,v)=>c.type==='toggle'?(v?'on':'off'):typeof v==='number'?String(+v.toFixed(2))+(c.unit?' '+c.unit:''):v||'not chosen'
  return panel.controls.map(c=>'- '+c.label+': '+say(c,panel.values?.[c.id])).join('\n')
}

// -- kinds of object, their sizes and colours ------------------------------------------------------
export const editable=new Set(['note','text','rect','ellipse','callout'])
export const palette=['#bddcf6','#e8e9ed','#b5e1cf','#e8c58c','#ff9896','#cab4ed']
export const sizes={
  note:[234,182], text:[285,94], rect:[220,142], ellipse:[168,168],
  callout:[236,130], file:[340,300], chat:[520,510], panel:[320,300], study:[320,264],
  slides:[560,350], chart:[460,300], scene:[460,360], section:[1600,640]
}
export const uid=()=>'b-'+crypto.randomUUID()
export const isVector=n=>n.kind==='stroke'||n.kind==='arrow'
export const shapeable=n=>n.kind==='file'||['note','text','rect','ellipse'].includes(n.kind)
// An arrow between objects follows them.
export const tied=n=>n.kind==='arrow'&&Boolean(n.from?.id||n.to?.id)
export const paintable=group=>group.filter(o=>editable.has(o.kind)||o.kind==='stroke'||o.kind==='arrow')
export function colorFor(n){
  if(/^#[\da-f]{6}$/i.test(n.color))return n.color
  return n.kind==='callout'?palette[4]:n.kind==='text'?palette[1]:palette[0]
}
// A copy with an id, a place and a size, whatever was missing.
export function normalizeNode(raw){
  const n=clone(raw)
  const [w,h]=Object.hasOwn(sizes,n.kind)?sizes[n.kind]:[370,280]
  n.id ||= uid()
  n.x=Number.isFinite(n.x)?n.x:-w/2
  n.y=Number.isFinite(n.y)?n.y:-h/2
  n.w=Number.isFinite(n.w)&&n.w>0?n.w:w
  n.h=Number.isFinite(n.h)&&n.h>0?n.h:h
  return n
}
// What must be built again when it changes; everything else is laid out in place.
export function identity(n){
  if(editable.has(n.kind)||isVector(n)||n.kind==='section')return n.kind
  const {x,y,w,h,look,edited,color,group,...data}=n
  return JSON.stringify(data)
}

// -- places and sizes ------------------------------------------------------------------------------
export const mid=n=>({x:n.x+n.w/2,y:n.y+n.h/2})
export const rect=(a,b)=>({x:Math.min(a.x,b.x),y:Math.min(a.y,b.y),w:Math.abs(a.x-b.x),h:Math.abs(a.y-b.y)})
export function bounds(nodes){
  const minX=Math.min(...nodes.map(n=>n.x)), minY=Math.min(...nodes.map(n=>n.y))
  return {x:minX,y:minY,w:Math.max(...nodes.map(n=>n.x+n.w))-minX,h:Math.max(...nodes.map(n=>n.y+n.h))-minY}
}
export const intersects=(a,b)=>a.x<=b.x+b.w&&a.y<=b.y+b.h&&a.x+a.w>=b.x&&a.y+a.h>=b.y
export const holds=(a,b)=>a.x<=b.x&&a.y<=b.y&&a.x+a.w>=b.x+b.w&&a.y+a.h>=b.y+b.h
// A point as an anchor on an object, and an anchor as a point.
export const anchorAt=(node,point)=>({id:node.id,u:limit((point.x-node.x)/node.w,0,1),v:limit((point.y-node.y)/node.h,0,1)})
export const at=(anchor,n)=>({x:n.x+anchor.u*n.w,y:n.y+anchor.v*n.h})
// Where a line towards `p` leaves an object's boundary.
export function edge(n,p){
  const c=mid(n)
  const dx=p.x-c.x, dy=p.y-c.y
  const fx=2*dx/n.w, fy=2*dy/n.h
  const frac=n.kind==='ellipse'?Math.hypot(fx,fy):Math.max(Math.abs(fx),Math.abs(fy))
  return frac>1?{x:c.x+dx/frac,y:c.y+dy/frac}:c
}
// An SVG path through points.
export const line=points=>points.map(([x,y],i)=>(i?'L':'M')+x.toFixed(2)+','+y.toFixed(2)).join(' ')
// The nearest free place for `n` around where it is, looking outwards in rings; one step down and right when all are taken.
export function freeSpot(n,nodes){
  const test=nodes.filter(o=>!isVector(o))
  for(let radius=0;radius<=4;radius++){
    for(let i=0;i<Math.max(1,radius*8);i++){
      const phase=i*Math.PI/(4*radius||1)
      const c={x:n.x+Math.cos(phase)*(n.w+24)*radius/2,y:n.y+Math.sin(phase)*(n.h+24)*radius/2}
      if(!test.some(o=>intersects(o,{...c,w:n.w,h:n.h})))return c
    }
  }
  return {x:n.x+24,y:n.y+24}
}

// -- arrows and strokes ----------------------------------------------------------------------------
// An arrow's two ends, on the boundaries of what it joins. `find` gives an object by its id.
export function endpoints(n,find){
  const from=find(n.from?.id), to=find(n.to?.id)
  const a=from?mid(from):at(n.from||{u:0,v:0},n)
  const b=to?mid(to):at(n.to||{u:1,v:1},n)
  return [from?edge(from,b):a,to?edge(to,a):b]
}
// Fits an arrow's box around its ends, which become fractions of that box.
export function packArrow(n,a,b){
  const r=rect(a,b)
  n.x=r.x-6; n.y=r.y-6; n.w=r.w+12; n.h=r.h+12
  const local=p=>({u:(p.x-n.x)/n.w,v:(p.y-n.y)/n.h})
  n.from={...n.from,...local(a)}
  n.to={...n.to,...local(b)}
}
// A stroke through `points`: its box with three units to spare, and the points as fractions of that box.
export function strokeOf(points,color){
  const r=bounds(points.map(([x,y])=>({x,y,w:0,h:0})))
  r.x-=3; r.y-=3; r.w+=6; r.h+=6
  return {...r,kind:'stroke',points:points.map(([x,y])=>[+((x-r.x)/r.w).toFixed(4),+((y-r.y)/r.h).toFixed(4)]),color}
}

// -- groups, copies and what is left after removing -------------------------------------------------
// Adds the rest of any group: grouped objects are picked, moved and removed as one.
export function withGroup(nodes,ids){
  const groups=new Set(ids.map(id=>nodes.find(n=>n.id===id)?.group).filter(Boolean))
  return groups.size?[...new Set([...ids,...nodes.filter(n=>groups.has(n.group)).map(n=>n.id)])]:ids
}
// Turns `group` into copies of itself: new ids, a step down and right, the links inside it kept and the ones out of it dropped.
export function copies(group,next=uid){
  const mapping=new Map(group.map(n=>[n.id,next()])), bundles=new Map()
  group.forEach(n=>{
    if(n.group){
      if(!bundles.has(n.group))bundles.set(n.group,next())
      n.group=bundles.get(n.group)
    }
    n.id=mapping.get(n.id); n.x+=28; n.y+=28
    const refs=n.kind==='arrow'?['from','to']:n.kind==='callout'?['anchor']:[]
    for(const key of refs){
      if(mapping.has(n[key]?.id))n[key].id=mapping.get(n[key].id)
      else if(n.kind==='arrow'&&n[key]?.id)delete n[key].id
    }
  })
  return group
}
// What is left without the `deleted` ids, with what pointed at them set free. `loose` lists the arrows that lost an end.
export function without(nodes,deleted){
  const left=nodes.filter(n=>!deleted.has(n.id)), loose=[]
  for(const n of left){
    if(n.kind==='callout'&&deleted.has(n.anchor?.id))delete n.anchor
    if(n.kind==='arrow')for(const side of ['from','to'])if(deleted.has(n[side]?.id)){delete n[side].id;loose.push(n.id)}
  }
  return {left,loose}
}

// -- the view --------------------------------------------------------------------------------------
// A view is {x,y,scale}: the board's middle sits x,y pixels from the page's middle. `page` is {w,h} in pixels.
// A box on the board as left, top, right and bottom on the page.
export function onScreen(b,view,page){
  const left=b.x*view.scale+page.w/2+view.x, top=b.y*view.scale+page.h/2+view.y
  return {left,top,right:left+b.w*view.scale,bottom:top+b.h*view.scale}
}
// Where the bar of a selection goes: above it, or below it, inside the frame `f`. `bar` is the bar's size.
export function barSpot(box,f,bar){
  const low=f.y+f.h, hw=bar.w/2, tall=bar.h
  const y=box.top-tall-14>=f.y-6?box.top-tall-14:box.bottom+10+tall<=low?box.bottom+10:f.y-6
  return {left:limit((box.left+box.right)/2,f.x-19+hw,f.x+f.w+19-hw),top:limit(y,f.y-6,low-tall)}
}
// The view that puts `box` in the middle of the frame `f`, no larger than `preferred`.
export function centred(box,f,page,preferred=1){
  const c=mid(box), to=mid(f)
  const scale=limit(Math.min(preferred,f.w/box.w,f.h/box.h),.08,5)
  return {scale,x:to.x-page.w/2-c.x*scale,y:to.y-page.h/2-c.y*scale}
}
// The view at another scale, with the board point `center` staying where it is on the page.
export function zoomed(view,scale,center){
  const next=limit(scale,.08,5), ds=view.scale-next
  return {scale:next,x:view.x+center.x*ds,y:view.y+center.y*ds}
}
// How far one view is from another, in pixels, a change of scale counted too.
export const distance=(from,next)=>Math.hypot(next.x-from.x,next.y-from.y)+Math.abs(Math.log(next.scale/from.scale))*700
// The view a part `t` (0 to 1) of the way from one to another: slow, fast, slow, and the scale changing evenly to the eye.
export function between(from,next,t){
  const k=t<.5?4*t*t*t:1-(-2*t+2)**3/2
  const scale=from.scale*(next.scale/from.scale)**k, held=next.scale===from.scale?k:(scale-from.scale)/(next.scale-from.scale)
  return {scale,x:from.x+(next.x-from.x)*held,y:from.y+(next.y-from.y)*held}
}
// The thread from one object to the next on a traced line: `d` is its path, `b` where it ends.
export function thread(p,q){
  const across=Math.abs(mid(q).x-mid(p).x)-(p.w+q.w)/2>Math.abs(mid(q).y-mid(p).y)-(p.h+q.h)/2
  const way=across?Math.sign(mid(q).x-mid(p).x)||1:Math.sign(mid(q).y-mid(p).y)||1
  const a=across?{x:mid(p).x+way*p.w/2,y:mid(p).y}:{x:mid(p).x,y:mid(p).y+way*p.h/2}
  const b=across?{x:mid(q).x-way*q.w/2,y:mid(q).y}:{x:mid(q).x,y:mid(q).y-way*q.h/2}
  const reach=way*Math.max(30,(across?Math.abs(b.x-a.x):Math.abs(b.y-a.y))*.5)
  const c=across?[a.x+reach,a.y,b.x-reach,b.y]:[a.x,a.y+reach,b.x,b.y-reach]
  return {d:`M${a.x},${a.y}C${c[0]},${c[1]} ${c[2]},${c[3]} ${b.x},${b.y}`,b}
}
