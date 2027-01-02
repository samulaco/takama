// A canvas's kept history as scenes, with no DOM: what one person did in one go is one scene.
const GAP=90000, LONG=240000, MANY=8   // milliseconds, milliseconds, objects
// Joins the owner's saves into one scene until a pause of GAP, LONG in all, or more than MANY objects.
export function scenes({start,steps}){
  let now=start
  const out=[]
  for(const s of steps){
    const by=s.by||'robin', all=new Map(now.map(n=>[n.id,n]))
    for(const n of s.changed)all.set(n.id,n)
    const nodes=s.order?s.order.map(id=>all.get(id)):[...all.values()], last=out.at(-1)
    const ids=s.changed.filter(n=>!['arrow','stroke'].includes(n.kind)).map(n=>n.id)
    if(last&&last.by===by&&by==='robin'&&Date.parse(s.at)-Date.parse(last.at)<GAP&&Date.parse(s.at)-Date.parse(last.since)<LONG&&
      new Set([...last.ids,...ids]).size<=MANY){
      last.nodes=nodes
      last.at=s.at
      last.ids=[...new Set([...last.ids,...ids])].filter(id=>nodes.some(n=>n.id===id))
      last.said=words(last,now=nodes)
    }else{
      const scene={by,at:s.at,since:s.at,nodes,before:now,ids,undone:Boolean(s.undone),note:s.note||''}
      scene.said=words(scene,now=nodes)
      out.push(scene)
    }
  }
  return out
}
// What happened in a scene: its note, or a count.
function words(scene,nodes){
  if(scene.note)return scene.note
  const had=new Set(scene.before.map(n=>n.id)), has=new Set(nodes.map(n=>n.id))
  const added=nodes.filter(n=>!had.has(n.id)).length, gone=scene.before.filter(n=>!has.has(n.id)).length
  const things=n=>n===1?'one thing':n+' things'
  if(added&&gone)return 'Added '+things(added)+', removed '+things(gone)
  if(added)return 'Added '+things(added)
  if(gone)return 'Removed '+things(gone)
  return 'Changed '+things(scene.ids.length||1)
}
