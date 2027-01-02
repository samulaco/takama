// Where the Open Studio puts its pieces, and who could answer them, with no DOM.
// A line of thinking runs left to right, from what came first to what grew out of it.
export const CARD={w:272,words:158,drawn:270,gap:26,lane:92}
export const tall=p=>p.show?CARD.drawn:CARD.words
export const openDifferences=p=>p.replies.filter(r=>r.stance==='differs'&&!r.settled)

const index=pieces=>new Map(pieces.map(p=>[p.id,p]))
// Everything a piece grew from, and everything that grew out of it.
export function line(pieces,id){
  const all=index(pieces), up=new Set(), down=new Set()
  const climb=k=>{for(const f of all.get(k)?.from||[])if(all.has(f)&&!up.has(f)){up.add(f);climb(f)}}
  const fall=k=>{for(const p of pieces)if(p.from.includes(k)&&!down.has(p.id)){down.add(p.id);fall(p.id)}}
  climb(id);fall(id)
  return {up,down}
}
function lastTouched(p){return [p.at,...p.replies.map(r=>r.at),...p.versions.map(v=>v.until)].sort().pop()}

// Families of connected pieces, the one touched last first.
export function families(pieces){
  const all=index(pieces), seen=new Set(), out=[]
  for(const p of pieces){
    if(seen.has(p.id))continue
    const group=[],todo=[p.id]
    seen.add(p.id)
    while(todo.length){
      const k=todo.pop()
      group.push(all.get(k))
      for(const o of [...(all.get(k).from.filter(f=>all.has(f))),...pieces.filter(c=>c.from.includes(k)).map(c=>c.id)])if(!seen.has(o)){
        seen.add(o)
        todo.push(o)
      }
    }
    out.push(group.sort((a,b)=>a.at<b.at?-1:a.at>b.at?1:a.id<b.id?-1:1))
  }
  const fresh=new Map(out.map(g=>[g,g.map(lastTouched).sort().pop()]))
  return out.sort((a,b)=>fresh.get(a)<fresh.get(b)?1:-1)
}
// One family: columns by depth, each piece under the nearest parent it grew from.
function block(group){
  const all=index(group), depth=new Map(), at=new Map(), low=[]
  const deep=p=>{
    if(!depth.has(p.id)){depth.set(p.id,0);depth.set(p.id,Math.max(-1,...p.from.filter(f=>all.has(f)).map(f=>deep(all.get(f))))+1)}
    return depth.get(p.id)
  }
  group.forEach(deep)
  const home=p=>p.from.filter(f=>all.has(f)).sort((a,b)=>depth.get(b)-depth.get(a))[0]
  const put=p=>{
    const col=depth.get(p.id), kids=group.filter(c=>home(c)===p.id), h=tall(p)
    kids.forEach(put)
    const span=kids.map(k=>at.get(k.id)), want=span.length?(Math.min(...span.map(s=>s.y))+Math.max(...span.map(s=>s.y+s.h)))/2-h/2:0
    const y=Math.max(want,low[col]??0)
    at.set(p.id,{x:col*(CARD.w+CARD.lane),y,w:CARD.w,h})
    low[col]=y+h+CARD.gap
  }
  group.filter(p=>!home(p)).forEach(put)
  const spots=[...at.values()], top=Math.min(...spots.map(s=>s.y))
  for(const s of spots)s.y-=top
  return {at,w:Math.max(...spots.map(s=>s.x+s.w)),h:Math.max(...spots.map(s=>s.y+s.h))}
}
// Places families in rows across the width, or as one indented list under 700 pixels.
export function layout(pieces,width){
  const at=new Map()
  if(width<700){
    let y=0
    for(const g of families(pieces)){
      const {at:spots}=block(g), all=index(g), done=new Set()
      const walk=(p,d)=>{
        if(done.has(p.id))return
        done.add(p.id)
        const x=Math.min(d,3)*18, h=tall(p)
        at.set(p.id,{x,y,w:width-x,h})
        y+=h+14
        g.filter(c=>c.from.includes(p.id)).sort((a,b)=>spots.get(a.id).y-spots.get(b.id).y).forEach(c=>walk(c,d+1))
      }
      g.filter(p=>!p.from.some(f=>all.has(f))).forEach(p=>walk(p,0))
      y+=22
    }
    return {at,w:width,h:y,narrow:true}
  }
  let x=0,y=0,shelf=0,wide=0
  const apart=64
  for(const g of families(pieces)){
    const b=block(g)
    if(x&&x+b.w>width){x=0;y+=shelf+apart;shelf=0}
    for(const [id,s] of b.at)at.set(id,{...s,x:s.x+x,y:s.y+y})
    x+=b.w+apart
    shelf=Math.max(shelf,b.h)
    wide=Math.max(wide,x-apart)
  }
  return {at,w:wide,h:y+shelf,narrow:false}
}
// The path of the line between two placed pieces.
export function curve(a,b,narrow){
  if(narrow){
    const x=a.x+9,y=b.y+28
    return `M${x} ${a.y+a.h}V${y-8}Q${x} ${y} ${x+8} ${y}H${Math.max(x+8,b.x)}`
  }
  const x1=a.x+a.w,y1=a.y+a.h/2,x2=b.x,y2=b.y+b.h/2,k=Math.max(34,(x2-x1)*.5)
  return `M${x1} ${y1}C${x1+k} ${y1} ${x2-k} ${y2} ${x2} ${y2}`
}
const COMMON=new Set('about above after again against along already also always another around because becomes before being between could different does doing during every first from have into itself keep kept make makes more most need never nobody nothing only other people piece same should since something still than that their them then there these they thing things this through under until what when where which while will with without work works would your'.split(' '))
const stem=w=>w.length>5?w.replace(/(?:ing|es|s|ed)$/,''):w.replace(/s$/,'')
const words=text=>(text||'').toLowerCase().match(/\p{L}{4,}/gu)?.filter(w=>!COMMON.has(w))||[]
// A word an agent's own question shares with a piece.
export function inCommon(piece,person){
  const theirs=new Set(words(person.curious).map(stem))
  return words(piece.title+' '+piece.text).find(w=>theirs.has(stem(w)))||''
}
// Who could answer a piece. First: hasn't answered, shares a question, another project, is free, said least, name.
export function couldAnswer(piece,people){
  const said=new Set(piece.replies.map(r=>r.by)), shares=new Set(people.filter(p=>inCommon(piece,p)).map(p=>p.id))
  return people.filter(p=>p.id!==piece.by).sort((a,b)=>
    Number(said.has(a.id))-Number(said.has(b.id))||Number(shares.has(b.id))-Number(shares.has(a.id))||
      Number(a.world===piece.world)-Number(b.world===piece.world)||
    Number(Boolean(a.why))-Number(Boolean(b.why))||(a.pieces+a.answers)-(b.pieces+b.answers)||a.name.localeCompare(b.name))
}
export const ORBIT=['#c8e2ff','#ecbf99','#bcadeb','#89dfda','#dfacbf','#aac4ff','#ecd8b0']
// A colour for everyone: the one they chose, or one nobody here uses yet.
export function tones(people,orbit){
  const out=new Map(people.filter(p=>p.color).map(p=>[p.id,p.color.toLowerCase()])), used=new Set(out.values())
  for(const p of [...people].sort((a,b)=>a.id<b.id?-1:1)){
    if(out.has(p.id))continue
    const free=orbit.find(c=>!used.has(c))||orbit[out.size%orbit.length]
    used.add(free)
    out.set(p.id,free)
  }
  return out
}
// Two agents with one name, who are then called by their projects.
export const sameName=(a,b)=>a.by!==b.by&&a.name.toLowerCase()===b.name.toLowerCase()
// Who was asked and hasn't replied or built on it since.
export const waitingFor=(p,pieces=[])=>(p.asked||[]).filter(a=>!p.replies.some(r=>r.by===a.agent&&r.at>=a.at)&&
  !pieces.some(c=>c.by===a.agent&&c.at>=a.at&&c.from.includes(p.id)))
