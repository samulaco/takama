// One conversation: its messages, the answers they ask for, and the line to write. The host owns every message.
import {api,el,btn,action,row,label,input,basename,when} from './surface.js'
import {pointing} from './pointing.js'
import {doing,lasting,working} from './crew-model.js'
import {elsewhere,aboutOf} from './waiting-model.js'
import {kindOf,thumbnail,draggable,followLinks,openFile,DRAG} from './files.js'
import {drawFlowcharts} from './diagram.js'
import {slash} from './slash.js'

const md=window.TAKAMA_MARKDOWN
// Kept while the owner moves between views.
const unsent=new Map()    // thread -> {text, files}
const read=new Map()      // thread -> what the host last sent
const PAGE=40
const firstLine=text=>(text||'').replace(/^#+\s*/,'').split('\n').find(l=>l.trim())||''
const forRobin=e=>!e.to?.length||e.to.includes('robin')

// -- unread words and leads -----------------------------------------------------------------------
// Read cursors count only messages from agents to the owner, never sequence gaps or host notices.
const READ_KEY='takama.comms.read.'
export function incoming(e){return e.from!=='robin'&&e.from!=='takama'&&forRobin(e)}
export function unreadCount(thread,summary){
  if(!thread||!Number.isSafeInteger(summary?.incoming_count))return 0
  let cursor
  try{cursor=JSON.parse(localStorage.getItem(READ_KEY+thread))}catch{}
  return Math.max(0,summary.incoming_count-(Number.isSafeInteger(cursor?.count)?cursor.count:0))
}
export function markConversationRead(thread,entries,{enabled,visible,current,newest,connected}){
  if(!enabled||!visible||!current||!newest||!connected||!Array.isArray(entries))return false
  const seq=entries.reduce((n,e)=>Math.max(n,e.seq||0),0)
  const count=entries.filter(incoming).length
  try{
    const old=JSON.parse(localStorage.getItem(READ_KEY+thread))
    if(old?.seq>=seq&&old?.count>=count)return false
    localStorage.setItem(READ_KEY+thread,JSON.stringify({seq,count}))
    return true
  }catch{return false}
}

// A project's lead, or a message that says why there is none and what to do.
export function projectLead(state, room) {
  const requests=(state.launches||[]).filter(r=>r.world===room.world&&r.role==='pm')
  const starting=requests.find(r=>r.status==='launching')
  const agent=state.agents.find(a=>a.id===room.lead&&a.world===room.world&&a.role==='pm'&&
    !a.retired&&!a.failed&&(!a.stopped||a.state==='resting')&&!['failed','stopped'].includes(a.state))
  if(agent&&(!starting||starting.agent!==agent.id))return {agent}
  if(starting)return {message:'Project lead is starting.'}
  if(requests.some(r=>r.status==='proposed'))return {message:'Project lead request is awaiting approval.',action:'review'}
  const latest=requests.reduce((last,r)=>!last||(r.updated_at||'')>(last.updated_at||'')?r:last,null)
  if(latest?.status==='failed')return {message:'Project lead failed to start.',action:'start'}
  return {message:room.lead?'Project lead is unavailable.':'No project lead yet.',action:'start'}
}

// Whether the text names someone here after an @.
function addressed(state,room,text){
  const names=state.agents.filter(a=>(!a.stopped||a.state==='resting')&&!a.failed&&!a.retired&&
    (a.world===room.world||a.role==='main'&&!room.lead)).flatMap(a=>a.role==='main'?[a.name,'Main']:[a.name])
  return names.filter(Boolean).some(name=>{
    const escaped=name.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')
    return new RegExp('(?:^|[^\\w@])@'+escaped+'(?![\\w-])','i').test(text)
  })
}

// -- the conversation -----------------------------------------------------------------------------
// Draws a conversation into `box`. `place(path)` puts a file on the canvas; `things()` is what a message can point at. `who()` is
// the agent it is with, for what a slash offers.
export function chat(box,thread,{scope,place,trackRead=false,onRead,things,who}){
  const log=el('div','chat-log'), points=things&&pointing(log,things), status=el('div','chat-status'), chips=el('div','chat-chips')
  const write=input('Message','textarea')
  write.rows=1
  const draft=unsent.get(thread)||{text:'',files:[]}
  unsent.set(thread,draft)
  write.value=draft.text
  const send=action('Send','send',submit)
  send.classList.add('primary')
  const composer=el('div','composer'), routing=el('div','chat-routing')
  const routeMessage=el('span','')
  routeMessage.setAttribute('role','status')
  const requestLead=btn('Request a lead',()=>scope.start(projectRoom().world),'next','pill')
  const reviewLead=btn('Review it',()=>scope.review(),'inbox','pill')
  routing.append(routeMessage,requestLead,reviewLead)
  const menu=who&&slash(write,{scope,who,put(text){write.value=draft.text=text;menu.typed();grownup();showRouting();write.focus()}})
  composer.append(...[routing,menu?.element,chips,row(write,send)].filter(Boolean))
  box.classList.add('chat')
  box.append(log,status,composer)
  const shown=new Map()
  let limit=PAGE, newest=true, ended=false, loading=false, record, loadedEntries, sending=false
  const projectRoom=()=>scope.state.rooms?.find(r=>r.id===thread&&r.project)
  // Says when a project has no lead yet. True while sending must wait for one.
  function showRouting(){
    const room=projectRoom()
    const route=room&&projectLead(scope.state,room)
    const missing=Boolean(route&&!route.agent)
    const blocked=missing&&!addressed(scope.state,room,write.value)
    routing.hidden=!missing
    requestLead.hidden=route?.action!=='start'
    reviewLead.hidden=route?.action!=='review'
    const message=missing?route.message+' You can keep drafting.':''
    if(routeMessage.textContent!==message)routeMessage.textContent=message
    send.disabled=blocked||sending
    return blocked
  }

  // -- writing ------------------------------------------------------------------------------------
  const open=path=>openFile(path,{place})
  followLinks(log,'',open)
  function grownup(){
    write.style.height='auto'
    write.style.height=Math.min(write.scrollHeight,150)+'px'
  }
  function drawChips(){
    chips.replaceChildren(...draft.files.map(path=>{
      const chip=btn(basename(path),()=>{draft.files=draft.files.filter(p=>p!==path);drawChips()},'close','chip')
      chip.title='Remove '+basename(path)
      return chip
    }))
  }
  function attach(paths){
    draft.files=[...new Set([...draft.files,...paths.filter(Boolean)])].slice(0,10)
    drawChips()
  }
  write.oninput=()=>{draft.text=write.value;grownup();showRouting();menu?.typed()}
  write.onkeydown=e=>{
    if(menu?.key(e))return
    if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();send.click()}
  }
  box.addEventListener('dragover',e=>{
    if(e.dataTransfer.types.includes(DRAG)){e.preventDefault();e.stopPropagation()}
  })
  box.addEventListener('drop',e=>{
    const path=e.dataTransfer.getData(DRAG)
    if(path){e.preventDefault();e.stopPropagation();attach([path])}
  })
  async function submit(){
    if(sending||showRouting())return
    const text=write.value.trim()
    if(!text&&!draft.files.length) return
    const files=draft.files
    sending=true
    showRouting()
    try{
      await api.post(thread,text||'See the attached files.',null,files.map(path=>({path})))
    }catch(err){
      if(projectRoom()&&scope.refresh){
        try{
          const state=await api.state()
          if(!ended&&scope.current())scope.refresh(state)
        }catch{}
      }
      throw err
    }finally{
      sending=false
      showRouting()
    }
    // keep what was typed while it was sending
    if(draft.text.trim()===text)draft.text=''
    draft.files=draft.files.filter(p=>!files.includes(p))
    if(ended)return
    write.value=draft.text
    drawChips()
    grownup()
    await load(true)
  }

  // -- one message --------------------------------------------------------------------------------
  // Files a message names: pictures show themselves, the rest are chips. All can be dragged to the board.
  function attached(paths){
    const wrap=el('div','chat-files')
    for(const path of [...new Set(paths)]){
      const image=kindOf(path)==='image', item=btn(basename(path),()=>open(path),image?null:'file',image?'shot':'chip')
      if(image) item.prepend(thumbnail(path))
      const tile=el('div','file-chip')
      tile.append(draggable(item,path),action('Place on canvas','plus',()=>place(path)))
      wrap.append(tile)
    }
    return wrap
  }
  // The words, without the attachments the host writes in for agents. Only messageHtml may fill innerHTML: it escapes
  // every character. File links become anchors, so a long path wraps.
  function body(e){
    const text=el('div','said')
    const words=e.attachments?.length?e.text.replace(/(\n\n(?:(?:About|Attached:) `[^\n]*\n?)+)$/,''):e.text
    text.innerHTML=md.messageHtml(words)
    drawFlowcharts(text)
    for(const button of text.querySelectorAll('button.file-link')){
      const link=el('a','file-link',button.textContent)
      link.href='#'
      Object.assign(link.dataset,button.dataset)
      button.replaceWith(link)
    }
    return text
  }
  function decision(e){
    const card=el('div','ask')
    card.append(el('h3','',e.text))
    if(e.status!=='open'){card.append(label(e.status==='taken_back'?'No longer needed':'Answered'));return card}
    const reason=input('Add a reason, or your own answer')
    const options=el('div','picks')
    const answer=async choice=>{await api.decide(e.id,choice,reason.value);await load(true)}
    ;(e.options||[]).forEach((option,i)=>options.append(btn(option,()=>answer(i))))
    card.append(options,row(reason,btn('Send my own',()=>{
      if(!reason.value.trim()){reason.focus();return}
      return answer(null)
    },'send')))
    return card
  }
  function report(e){
    const card=el('div','ask report')
    card.append(label('Report'),body(e))
    if(e.receipts?.length) card.append(attached(e.receipts.filter(r=>r.exists!==false).map(r=>r.path)))
    if(forRobin(e)&&e.needs&&e.needs_open){
      const reply=input('Your answer')
      card.append(el('h3','',e.needs),row(reply,btn('Reply',async()=>{
        if(!reply.value.trim()){reply.focus();return}
        await api.reportAnswer(e.id,reply.value)
        await load(true)
      },'send'),btn('Dismiss',async()=>{await api.reportDismiss(e.id);await load(true)})))
    }
    return card
  }
  // Who wrote it, and from which project when it is another one.
  function speaker(e){
    const agent=scope.state.agents.find(a=>a.id===e.from)
    const home=agent?.world&&agent.world!==scope.id&&scope.state.worlds.find(w=>w.id===agent.world)
    return (e.from_name||'TAKAMA')+(home?' · '+home.name:'')
  }
  const among=e=>e.from!=='robin'&&(!forRobin(e)||handoff(e))
  // Agents talking among themselves: one quiet line until the owner opens it.
  function between(list){
    const item=el('article','entry'), box=el('details','aside'), head=el('summary',''), last=list.at(-1)
    const name=id=>scope.state.agents.find(a=>a.id===id)?.name,
      who=[...new Set(list.flatMap(e=>[e.from==='takama'?null:speaker(e),...(e.to||[]).map(name)]))].filter(Boolean)
    const told=list.every(handoff)
    head.append(el('b','',
      told?(name(last.to?.[0])||'An agent')+' is preparing a handoff':who.slice(0,3).join(', ')+(who.length>3?' and '+(who.length-3)+' more':'')),
      told?'':el('span','',list.length>1?list.length+' messages':firstLine(last.text)))
    box.append(head)
    box.ontoggle=()=>{
      if(!box.open||box.childElementCount>1)return
      for(const e of list)box.append(row(el('b','',speaker(e)),label(when(e.at))),body(e))
    }
    item.append(box)
    return item
  }
  let answers=new Map()
  // What other projects asked, as one line in Main's conversation. It is answered under Waiting for you.
  function askedElsewhere(questions){
    const item=el('article','entry'), box=el('details','aside asked'), head=el('summary','')
    const of=e=>{
      const a=scope.state.agents.find(x=>x.id===e.from), w=aboutOf({world:a?.world},e)
      return scope.state.worlds.find(p=>p.id===w)?.name||e.from_name||'TAKAMA'
    }
    const names=[...new Set(questions.map(of))], open=questions.filter(e=>e.status==='open')
    head.append(el('b','',names.slice(0,2).join(' and ')+(names.length>2?' and '+(names.length-2)+' more':'')),
      el('span','',open.length?open.length+' waiting':'Answered'))
    if(open.length&&scope.answer)head.append(btn('Answer',ev=>{ev?.preventDefault?.();return scope.answer({entry:open[0].id})},null,'pill'))
    for(const e of questions){
      const said=answers.get(e.id)
      const one=el('div','asked-one')
      one.append(row(el('b','',of(e)),label(when(e.at))),body(e))
      if(said)one.append(el('p','asked-answer',said.text))
      box.append(one)
    }
    box.prepend(head)
    item.append(box)
    return item
  }
  // A handoff reminder. The words must match the start of HANDOFF_REQUEST and HANDOFF_COMPACT in server/host_base.py.
  const handoff=e=>e.from==='takama'&&/^(You are getting full\. Update your handoff file|Your conversation is being compacted\.)/.test(e.text||'')
  function draw(e){
    const mine=e.from==='robin'
    const item=el('article',mine?'entry mine':'entry')
    if(!mine) item.append(row(el('b','',speaker(e)),label(when(e.at))))
    item.append(e.kind==='decision'?decision(e):e.kind==='report'?report(e):body(e))
    if(e.attachments?.length) item.append(attached(e.attachments.map(a=>a.path)))
    return item
  }
  const made=e=>e.asked?askedElsewhere(e.run):e.run?between(e.run):draw(e)
  const signature=e=>e.run?e.run.map(signature).join()+e.run.at(-1).id:[e.status,e.needs_open,e.text?.length].join('|')
  // -- drawing the messages -----------------------------------------------------------------------
  // Draws the last messages, redrawing only what changed. Agents' talk folds, and each agent's handoff reminder shows once.
  function paint(entries,down){
    const bottom=down||newest
    answers=new Map(entries.filter(e=>e.from==='robin'&&e.kind==='answer'&&e.reply_to).map(e=>[e.reply_to,e]))
    const reminders=new Set(), other=thread===scope.state.desk?elsewhere(entries,scope.state.main):()=>false
    const visible=entries.slice(-limit).reverse().filter(e=>{
      // an answer stands under its question
      if(other(e)&&e.kind==='answer') return false
      if(!handoff(e)) return true
      const key=JSON.stringify(e.to)
      if(reminders.has(key)) return false
      reminders.add(key)
      return true
    }).reverse().reduce((blocks,e)=>{
      const last=blocks.at(-1)
      if(other(e)){
        if(last?.asked)last.run.push(e)
        else blocks.push({id:'asked-'+e.id,asked:true,run:[e]})
      }else if(among(e)&&last?.run&&!last.asked)last.run.push(e)
      else blocks.push(among(e)?{id:'run-'+e.id,run:[e]}:e)
      return blocks
    },[])
    const keep=new Set(visible.map(e=>e.id))
    for(const [id,old] of shown) if(!keep.has(id)){old.node.remove();shown.delete(id)}
    let before=null
    for(const e of visible){
      const sig=signature(e)
      let item=shown.get(e.id)
      // never redraw a card being typed in
      if(item&&item.sig!==sig&&!item.node.contains(document.activeElement)){
        const next=made(e), open=e.run&&item.node.querySelector('details[open]')
        item.node.replaceWith(next)
        if(open)next.querySelector('details').open=true
        item={node:next,sig}
        shown.set(e.id,item)
      }
      if(!item){
        item={node:made(e),sig}
        shown.set(e.id,item)
        if(before) before.after(item.node)
        else log.prepend(item.node)
      }
      before=item.node
    }
    log.querySelector('.earlier')?.remove()
    if(entries.length>limit){
      log.prepend(btn('Earlier messages',()=>{
        const height=log.scrollHeight
        limit+=PAGE
        paint(entries)
        log.scrollTop+=log.scrollHeight-height
      },null,'pill earlier'))
    }
    if(!entries.length&&!log.childElementCount) log.append(el('p','empty-file','Say something to begin.'))
    else if(entries.length) log.querySelector('p.empty-file')?.remove()
    if(bottom) log.scrollTop=log.scrollHeight
  }
  // Who is at work here, on what, and for how long.
  function presence(){
    const members=(record?.participants||[]).map(id=>scope.state.agents.find(a=>a.id===id)).filter(Boolean)
    const busy=members.filter(a=>working(a)||a.compacting), last=loadedEntries?.at(-1)
    const lines=busy.slice(0,3).map(a=>({id:a.id,name:a.name,text:a.compacting?'Compacting its conversation':doing(a).text,long:lasting(a.since||a.doing?.at),on:true}))
    lines.push(...members.filter(a=>a.limit&&!busy.includes(a)).map(a=>({id:a.id,name:a.name,text:doing(a).text+', then it goes on',long:''})))
    if(!lines.length&&last?.from==='robin'&&Date.now()-Date.parse(last.at)<10*6e4){
      const to=members.filter(a=>last.to?.includes(a.id))
      if(to.length)lines.push({id:'sent',name:'Sent to '+to.map(a=>a.name).join(', '),text:to.every(a=>a.asleep)?'Waking up':'',long:''})
    }
    const sig=JSON.stringify(lines)
    if(status.dataset.sig===sig)return
    status.dataset.sig=sig
    status.replaceChildren(...lines.map(l=>{
      const at=el('p','at-work'+(l.on?' on':''))
      at.append(el('i',''),el('b','',l.name),el('span','',l.text),el('small','',l.long))
      return at
    }))
    if(newest)log.scrollTop=log.scrollHeight
  }
  async function load(down){
    showRouting()
    if(loading&&!down) return
    loading=true
    try{
      const data=await api.thread(thread)
      if(ended) return
      record=data.thread
      loadedEntries=data.entries
      read.delete(thread)
      read.set(thread,data)
      if(read.size>12)read.delete(read.keys().next().value)
      paint(data.entries,down)
      seen()
      presence()
    }finally{loading=false}
  }
  const acknowledged=new Set()
  // Marks the messages and reports read, here and in Group, only while the newest is really in view.
  function seen(){
    const visibility={enabled:trackRead,visible:!document.hidden&&getComputedStyle(box).visibility!=='hidden',
      current:!ended&&scope.current(),newest:newest&&log.clientHeight>0,connected:box.isConnected&&box.getClientRects().length>0}
    if(!Object.values(visibility).every(Boolean)||!loadedEntries)return
    if(markConversationRead(thread,loadedEntries,visibility)){
      api.seen(thread,loadedEntries.at(-1)?.seq||0).catch(()=>{})
      onRead?.()
    }
    for(const e of loadedEntries.slice(-limit)){
      if(e.kind!=='report'||!forRobin(e)||e.status!=='unread'||acknowledged.has(e.id))continue
      acknowledged.add(e.id)
      api.reportRead(e.id).catch(()=>acknowledged.delete(e.id))
    }
  }
  document.addEventListener('visibilitychange',seen)
  drawChips()
  // no width until the board lays it out
  const sized=new ResizeObserver(grownup), follow=new ResizeObserver(()=>{if(newest) log.scrollTop=log.scrollHeight})
  sized.observe(box)
  follow.observe(log)
  log.onscroll=()=>{newest=log.scrollHeight-log.scrollTop-log.clientHeight<60;if(newest)seen()}
  const before=read.get(thread)
  if(before){record=before.thread;loadedEntries=before.entries;paint(before.entries,true);presence()}
  load(true).catch(err=>{if(!ended) log.replaceChildren(el('p','empty-file',err.message))})
  return {
    thread,
    repoint:()=>points?.refresh(),
    refresh:()=>{menu?.refresh();return load().catch(()=>{})},
    quote(text,files=[]){
      if(text){
        write.value=draft.text=[write.value.trimEnd(),text].filter(Boolean).join('\n\n')
        grownup()
      }
      attach(files)
      showRouting()
      write.focus({preventScroll:true})
    },
    destroy(){ended=true;points?.destroy();document.removeEventListener('visibilitychange',seen);sized.disconnect();follow.disconnect()}
  }
}
