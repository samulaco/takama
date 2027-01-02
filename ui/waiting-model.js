// What waits for the owner, as one line he can go through: which comes next, and which pictures belong to it.
const kindOf=path=>/\.(png|jpe?g|webp|gif|avif)$/i.test(path)?'image':/\.(mp4|mov|webm|m4v)$/i.test(path)?'video':''
export const keyOf=n=>n.entry||n.kind+':'+n.agent
// Changes when a terminal goes on to its next question.
export const markOf=n=>keyOf(n)+(n.kind==='terminal'?' '+n.at:'')
// The terminal to tell the owner about: not one he put off, or has in front of him.
export const nextAsk=(needs,later,open)=>needs.find(n=>n.kind==='terminal'&&n.agent!==open&&!later.has(markOf(n)))||null
// The project something is about, wherever it was written: TAKAMA and Main also ask about projects.
export const aboutOf=(need,entry)=>entry?.signal?.world||entry?.run_request?.world||entry?.close_world||need?.world||'desk'

// Who asks, and what for.
export const asking=(need,name)=>need.agent==='robin'?'You asked to start someone':
  name+' '+({decision:'asks',report_need:'needs something',launch:'asks to start someone',held:'is paused',failed:'needs your help',
    unanswered:'asked '+need.asked_names,away:'isn’t answering',terminal:'waits in its terminal'}[need.kind]||'is waiting')

// The line, one project at a time. The one that has waited longest comes first, and what has no time last.
export function queueOf(state,entries=new Map()){
  const launches=new Map((state.launches||[]).map(r=>[r.id,r]))
  const all=state.needs.map(need=>{
    const entry=entries.get(need.entry), launch=need.kind==='launch'?launches.get(need.entry):null
    return {key:keyOf(need),kind:need.kind,need,entry,launch,world:state.worlds.some(w=>w.id===need.world)?need.world:'desk',
      at:entry?.at||launch?.created_at||need.at||''}
  })
  const first=new Map()
  for(const x of all)if(x.at&&!(first.get(x.world)<x.at))first.set(x.world,x.at)
  const order=(a,b)=>a===b?0:!a?1:!b?-1:a<b?-1:1
  const seen=[...new Set(all.map(x=>x.world))]
  return all.map((x,i)=>[x,i]).sort(([a,i],[b,j])=>
    order(first.get(a.world),first.get(b.world))||seen.indexOf(a.world)-seen.indexOf(b.world)||order(a.at,b.at)||i-j).map(([x])=>x)
}
export function projectsIn(line){
  const out=[]
  for(const x of line){
    const last=out.find(p=>p.world===x.world)
    last?last.items.push(x):out.push({world:x.world,items:[x]})
  }
  return out
}
// After an answer: the one that took its place, or the last one left.
export const after=(line,key,was)=>line.some(x=>x.key===key)?key:line[Math.min(Math.max(was,0),line.length-1)]?.key||null

const named=text=>[...String(text||'').matchAll(/`([^`\n]+\/[^`\n/]+\.\w{2,5})`/g)].map(m=>m[1])
export function filesOf(entry){
  const listed=[...(entry?.receipts||[]).filter(r=>r.exists!==false),...(entry?.attachments||[])].map(r=>r.path)
  return [...new Set([...listed,...named(entry?.text)])].filter(kindOf)
}
// The pictures to decide on: the takes its options pick, else the files it names, else the last thing the asker handed in.
export function picturesFor(entry,around=[]){
  if(!entry)return {items:[]}
  const picked=(entry.option_picks||[]).map((take,i)=>({path:take?.path,label:entry.options?.[i]||take?.label})).filter(p=>kindOf(p.path||''))
  if(picked.length)return {items:picked}
  const own=filesOf(entry)
  if(own.length)return {items:own.slice(0,4).map(path=>({path}))}
  const before=around.filter(e=>e.from===entry.from&&e.kind==='report'&&e.at<=entry.at&&filesOf(e).length).at(-1)
  return before?{items:filesOf(before).slice(0,1).map(path=>({path})),from:before}:{items:[]}
}
export const showing=kindOf
// Why a question between two agents came to the owner.
export const unanswered=need=>need.why?need.why+', so nobody can answer for now.':'No answer yet, after a reminder.'

// In Main's conversation, what other projects asked is one quiet line. `asks` says whether an entry belongs to it.
export function elsewhere(entries,main){
  const asked=new Set(entries.filter(e=>e.kind==='decision'&&e.from!==main).map(e=>e.id))
  return e=>asked.has(e.id)||e.from==='robin'&&e.kind==='answer'&&asked.has(e.reply_to)
}
