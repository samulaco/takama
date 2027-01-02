// What Main's side panel lists: what waits for the owner, what the projects are working on, what they left open, and what they finished.
import {doing,working} from './crew-model.js'
import {asking,keyOf} from './waiting-model.js'

const NEWS={doing:'Started, nobody is on it now',ready:'Ready for its lead to look at',open:'Not started yet',done:'Finished'}
const ORDER=['doing','ready','open']
const newest=(a,b)=>a.at<b.at?1:a.at>b.at?-1:0

// Someone at work in a project, its lead first.
function atWork(state,world){
  const busy=state.agents.filter(a=>a.world===world&&working(a))
  return busy.find(a=>a.role==='pm')||busy[0]||null
}
const LATELY=24*36e5   // ms after its last change that a piece of work still counts as under way while its agents rest
// The four lists. `worlds` are the projects to show; `plans` holds each one's plan by its id, as the host keeps it.
// Work is in progress while someone in its project works, or when it moved lately. The rest of a plan is left open.
// A row is {key,world,title,news,at}, with `need` when it waits for the owner and `file` when a file shows the result.
export function activity(state,worlds,plans,now=Date.now()){
  const known=new Set(state.worlds.map(w=>w.id)), name=id=>state.agents.find(a=>a.id===id)?.name||'TAKAMA'
  const waits=state.needs.map(need=>({key:'need '+keyOf(need),world:known.has(need.world)?need.world:'desk',title:need.title,
    news:asking(need,name(need.agent)),at:need.at||'',need}))
  const going=[], left=[], done=[]
  for(const {id:world,name:project} of worlds){
    const plan=plans.get(world), who=atWork(state,world), step=who&&doing(who).text
    const moving=i=>i.status==='doing'?who||now-Date.parse(i.updated_at)<LATELY:i.status==='ready'&&who
    const row=(item,news)=>({key:world+' '+item.id,world,title:item.text,news:item.note||news||NEWS[item.status],at:item.updated_at||'',
      status:item.status,file:fileOf(item.evidence)})
    const open=plan?.open||[], first=open.find(i=>i.status==='doing')
    for(const i of open)moving(i)?going.push(row(i,i===first&&step||i.status==='doing'&&'Under way')):left.push(row(i))
    if(who&&!first)going.push({key:world+' at work',world,title:project,news:step,at:'~',status:'doing'})
    done.push(...(plan?.recent_done||[]).filter(i=>i.status==='done').map(i=>row(i)))
  }
  const inOrder=(a,b)=>ORDER.indexOf(a.status)-ORDER.indexOf(b.status)||newest(a,b)
  return {waits,going:going.sort(inOrder),left:left.sort(inOrder),done:done.sort(newest)}
}
// The file a result names, when it names nothing else.
export const fileOf=evidence=>/^[^\n:]+\/[^\n/]+\.\w{2,5}$/.test(evidence||'')?evidence:null
