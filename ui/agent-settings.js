// What the owner can set for one agent, in a small window: its terminal, a pause for a worker, and whether it may look things up
// online.
// How an agent sees the work opens from a project's Overview, in a window of its own.
import {api,el,btn,label,row,modal,projectName} from './surface.js'
import {viewsOf} from './views.js'
import {online} from './lookups.js'
import {terminals} from './terminals.js'
import {pauseButton,paused} from './pause.js'

const live=a=>paused(a)?'Paused':a.asleep?'Asleep':a.state==='idle'?'Ready':a.state
const find=(ctx,id)=>ctx.state.agents.find(x=>x.id===id)
// One line on who this is: what it leads or works on, its brand and model, and what it is doing.
function about(ctx,a){
  const name=projectName(ctx.state,a.world||'desk')
  return label([a.role==='main'?'':({pm:'Leads '+name,worker:'Works on '+name})[a.role]||name,
    a.provider&&a.provider[0].toUpperCase()+a.provider.slice(1),a.model,live(a)].filter(Boolean).join(' · '))
}
const short=n=>n>=1e6?(n/1e6).toFixed(1)+'M':n>=1000?Math.round(n/1000)+'k':String(n)
// How full the agent's conversation is, as one bar and one line. Nothing when its program reports no numbers.
function context(a){
  const box=el('section','agent-context')
  api.context(a.id).then(c=>{
    if(c.used==null)return box.append(label(a.session?'Its program does not say how full its conversation is.':'It has no session yet.'))
    const part=c.window?Math.min(1,c.used/c.window):null, bar=el('div','agent-context-bar'), fill=el('i','')
    fill.style.width=(part==null?0:Math.round(part*100))+'%'
    fill.classList.toggle('high',part>=.8)
    bar.append(fill)
    box.append(el('h3','','Context'),...(part==null?[]:[bar]),
      el('p','',part==null?short(c.used)+' tokens in its conversation now':Math.round(part*100)+'% full · '+short(c.used)+' of '+short(c.window)+' tokens'),
      label([part>=.8?'It will soon summarize the older part of its conversation.':'',
        c.tokens!=null?'This session used '+short(c.tokens)+' tokens so far.':''].filter(Boolean).join(' ')))
  },()=>{})
  return box
}
export function agentSettings(ctx,id){
  const a=find(ctx,id)
  if(!a)return
  const inner=modal(a.name,'agent-settings')
  inner.append(about(ctx,a),row(...[
    a.session&&!['resting','failed','retired'].includes(a.state)?btn('Terminal',()=>terminals(a.id),'panel'):null,
    a.role==='worker'?pauseButton(ctx,()=>find(ctx,id),{then:()=>agentSettings(ctx,id)}).element:null].filter(Boolean)))
  if(['pm','worker'].includes(a.role)&&a.id!=='agt_hotaru')inner.append(online(a))
  inner.append(context(a))
}
// How one agent sees the work, with the owner's corrections.
export function agentViews(ctx,id){
  const a=find(ctx,id)
  if(!a)return
  modal('How '+a.name+' sees it','agent-settings').append(about(ctx,a),viewsOf(a))
}
