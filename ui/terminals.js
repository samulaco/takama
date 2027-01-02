// Terminals: each agent's real session in a wide window, shown by term.html (term.js).
// This window only picks the agent and says how it is. Closing it never stops a session.
import {api,el,btn,label,grow,modal,sheet,projectName} from './surface.js'
import {paused} from './pause.js'

const asleep=a=>['resting','failed','retired'].includes(a.state)
const canOpen=a=>!!a.session&&!asleep(a)
const stateText=a=>a.state==='failed'?'Failed':a.state==='retired'?'Closed':a.asks?'Waits for your choice':paused(a)?'Paused':asleep(a)||a.asleep?'Asleep':
  a.state==='idle'?'Ready':a.state==='attached'?'Terminal open':a.state==='held'?'On hold':a.state==='running'?'Working':a.state
const why=a=>a.state==='failed'?a.name+' has failed. Start it again first.':
  a.state==='retired'?'Its project was closed.':asleep(a)?a.name+' is asleep. Send it a message to wake it.':
  !a.session?a.name+' has no session yet.':''

let inFront=null
// The agent whose terminal is open on this page, or null.
export const terminalOpen=()=>inFront?.()||null

export async function terminals(agentId){
  const box=modal('Terminals','file-sheet term-sheet')
  let state=await api.state()
  if(!box.isConnected)return
  let chosen=null, frame=null, ready=false, ended=false
  const title=w=>projectName(state,w)
  const list=el('nav','term-list')
  list.setAttribute('aria-label','Agents')
  const stage=el('div','term-stage')
  const note=el('div','term-note')
  const holder=el('div','term-holder')
  stage.append(note,holder)
  box.append(list,stage)
  const agent=()=>state.agents.find(a=>a.id===chosen)
  inFront=()=>box.isConnected&&frame&&!ended?chosen:null
  const look=()=>JSON.stringify(state.agents.map(a=>[a.id,a.name,a.state,a.asleep,a.session,a.asks]))

  function drawList(){
    list.replaceChildren()
    const seats=state.agents.filter(a=>a.state!=='retired'||a.id===chosen)
    if(!seats.length)list.append(label('No agents yet. Start Main first.'))
    for(const a of seats){
      const item=btn(a.name,()=>pick(a.id),null,'list-item term-pick')
      item.replaceChildren(el('span','',a.name),
        el('small','muted',[a.role==='main'?'Main':title(a.world||'desk'),a.provider,stateText(a)].filter(Boolean).join(' · ')))
      item.disabled=!canOpen(a)
      item.title=why(a)||'Open '+a.name+'’s terminal'
      if(a.id===chosen)item.setAttribute('aria-current','true')
      list.append(item)
    }
  }

  function drawNote(){
    note.replaceChildren()
    const a=agent()
    note.hidden=!a
    if(!a)return
    if(asleep(a)||ended){
      const head=el('div','line wrap')
      head.append(el('span','warning',a.name+'’s terminal has ended.'),grow())
      if(canOpen(a))head.append(btn('Open again',()=>send({type:'takama-open',agent:a.id},true)))
      else head.append(label(why(a)))
      note.append(head)
    }
    note.append(label('Closing this window leaves '+a.name+' running.'))
  }

  function send(msg,reopen){
    if(reopen){ended=false;drawNote()}
    frame?.contentWindow?.postMessage(msg,location.origin)
  }

  // Opens an agent's terminal. One page serves them all: it leaves the old agent before it opens the next.
  function pick(id){
    chosen=id
    ended=false
    const a=agent()
    if(!a||!canOpen(a))return
    if(frame&&ready)send({type:'takama-open',agent:id})
    else{
      if(!frame){
        frame=el('iframe','term-frame')
        frame.title='Terminal'
        holder.append(frame)
      }
      ready=false
      frame.src='term.html?embed=1&solo=1&agent='+encodeURIComponent(id)
    }
    empty.hidden=true
    holder.hidden=false
    drawList()
    drawNote()
    frame?.focus()
  }

  const empty=el('p','term-empty muted','Choose an agent to open its terminal.')
  stage.append(empty)
  const heard=ev=>{
    if(ev.origin!==location.origin||ev.source!==frame?.contentWindow||ev.data?.type!=='takama-term')return
    ready=true
    const now=!!ev.data.ended
    if(now!==ended){ended=now;drawNote()}
  }
  window.addEventListener('message',heard)

  // While the terminal has focus, Escape belongs to the program inside it.
  const keep=ev=>{if(frame&&document.activeElement===frame)ev.preventDefault()}
  sheet.addEventListener('cancel',keep)

  const timer=setInterval(async()=>{
    if(!box.isConnected||document.hidden)return
    try{
      const next=await api.state()
      if(!box.isConnected)return
      const before=look()
      state=next
      if(before!==look()){drawList();drawNote()}
    }catch{}
  },3000)
  sheet.addEventListener('close',()=>{
    clearInterval(timer)
    window.removeEventListener('message',heard)
    sheet.removeEventListener('cancel',keep)
  },{once:true})

  holder.hidden=true
  drawList()
  drawNote()
  const a=state.agents.find(x=>x.id===agentId)
  if(a){
    if(canOpen(a))pick(agentId)
    else{chosen=agentId;drawList();drawNote();note.append(label(why(a)))}
  }
}
