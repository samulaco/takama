// Where a piece on the canvas came from and where it went, with no DOM; line.js shows it.
const THINGS=n=>n&&!['arrow','stroke','chat'].includes(n.kind)
// [from, to] pairs of ids: arrows, what a piece's maker says it grew from, and callouts.
export function edgesOf(nodes){
  const by=new Map(nodes.map(n=>[n.id,n])), seen=new Set(), out=[]
  const join=(a,b)=>{
    const key=a+' '+b
    if(a===b||seen.has(key)||!THINGS(by.get(a))||!THINGS(by.get(b)))return
    seen.add(key)
    out.push([a,b])
  }
  for(const n of nodes){
    if(n.kind==='arrow')join(n.from?.id,n.to?.id)
    for(const g of Array.isArray(n.grew)?n.grew:[])join(g,n.id)
    if(n.kind==='callout')join(n.anchor?.id,n.id)
  }
  return out
}
export const hasLine=(nodes,id)=>Boolean(nodes.find(n=>n.id===id)?.piece)||edgesOf(nodes).some(e=>e.includes(id))
// Everything before and after one piece; `steps` puts each piece after what it grew from. Arrows may go in a circle.
export function lineOf(nodes,id){
  const all=edgesOf(nodes), ids=new Set([id])
  for(const [here,next] of [[1,0],[0,1]]){      // backwards, then forwards
    const todo=[id], done=new Set(todo)
    while(todo.length){
      const at=todo.pop()
      for(const e of all)if(e[here]===at&&!done.has(e[next])){done.add(e[next]);ids.add(e[next]);todo.push(e[next])}
    }
  }
  const edges=all.filter(([a,b])=>ids.has(a)&&ids.has(b)), depth=new Map([...ids].map(i=>[i,0]))
  for(let round=0;round<ids.size;round++){
    let moved=false
    for(const [a,b] of edges)if(depth.get(b)<depth.get(a)+1&&depth.get(a)+1<ids.size){depth.set(b,depth.get(a)+1);moved=true}
    if(!moved)break
  }
  const place=new Map(nodes.map((n,i)=>[n.id,i]))
  const steps=[...ids].sort((a,b)=>depth.get(a)-depth.get(b)||place.get(a)-place.get(b)).map(i=>nodes[place.get(i)])
  return {ids,edges,steps}
}
export const named=n=>{
  const words=String(n.title||n.text||n.path?.split('/').pop()||n.kind).trim().split('\n')[0]
  return words.length>38?words.slice(0,37).trim()+'…':words
}
