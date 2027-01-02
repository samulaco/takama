// Everything that waits for the owner, one at a time: the question, the work it is about, and the answers.
import {api,el,btn,row,label,grow,input,modal,toast,fail,when,projectName} from './surface.js'
import {face} from './group-message.js'
import {thumbnail,preview,followLinks,openFile} from './files.js'
import {landscape} from './moon.js'
import {createAstronaut} from './astronaut.js'
import {launchCard,heldCard} from './access.js'
import {terminals} from './terminals.js'
import {drawFlowcharts} from './diagram.js'
import {asking,queueOf,projectsIn,after,picturesFor,showing,markOf,unanswered} from './waiting-model.js'

const md=window.TAKAMA_MARKDOWN
let news=null, sleeper=null
// Keeps an open queue current from the page's regular look at the host.
export const waitingNews=state=>news?.(state)

// Opens the queue. `focus` picks the one to show first; `between` lists what agents settle between themselves.
export async function waiting(ctx,{focus,between}={}){
  const box=modal('Waiting for you','waiting'), card=el('div','waiting-card'), foot=el('div','waiting-foot line'), strip=el('div','waiting-strip'),
    more=el('div','waiting-more')
  box.append(card,foot,strip,more)
  card.append(label('Looking…'))
  strip.setAttribute('role','group')
  strip.setAttribute('aria-label','Projects with something waiting')
  const entries=new Map(), threads=new Map()
  let line=[], at=null, turn=0
  const alive=()=>box.isConnected
  const world=id=>ctx.state.worlds.find(w=>w.id===id), title=id=>projectName(ctx.state,id)
  async function load(){
    const s=await api.state()
    if(!alive())return
    ctx.refresh(s)
    await Promise.all([...new Set(s.needs.filter(n=>n.entry&&n.thread).map(n=>n.thread))].map(async id=>{
      try{
        const d=await api.thread(id)
        threads.set(id,d.entries)
        for(const e of d.entries)entries.set(e.id,e)
      }catch{}
    }))
    line=queueOf(s,entries)
  }
  // What was answered leaves the line and the next takes its place. If a change took over the sheet, the queue opens again.
  async function next(){
    if(!alive())return waiting(ctx,{focus:x=>x.key===at,between})
    const was=line.findIndex(x=>x.key===at)
    await load()
    if(!alive())return
    at=after(line,at,was)
    draw()
  }
  const sent=async(x,fn,to=who(x),done='Sent to '+to)=>{
    card.inert=true
    try{
      await fn()
      toast(done)
    }catch(err){fail(err)}
    finally{card.inert=false}
    await next()
  }
  const who=x=>x.need.agent==='takama'||x.entry?.from==='takama'?'TAKAMA':ctx.state.agents.find(a=>a.id===(x.entry?.from||x.need.agent))?.name||'An agent'

  // An agent's words. Only messageHtml may fill innerHTML: it escapes every character.
  function said(text,cls){
    const box=el('div','said '+cls)
    box.innerHTML=md.messageHtml(text)
    drawFlowcharts(box)
    followLinks(box,'',path=>openFile(path))
    return box
  }
  // The pictures to decide on, from this thread or else the project's own.
  async function pictures(x,place,now){
    const asker=x.entry?.from, room=ctx.state.rooms.find(r=>r.world===x.need.world&&r.project)?.id
    let around=threads.get(x.need.thread)||[]
    try{
      if(room&&room!==x.need.thread&&!picturesFor(x.entry,around).items.length){
        if(!threads.has(room))threads.set(room,(await api.thread(room)).entries)
        around=threads.get(room)
      }
    }catch{}
    if(now!==turn||!alive())return
    const {items,from}=picturesFor(x.entry,around)
    if(!items.length)return place.remove()
    place.classList.add(items.length>1?'several':'one')
    for(const p of items){
      const fig=el('figure','')
      if(showing(p.path)==='video')preview(fig,p.path).catch(()=>fig.remove())
      else{
        const open=btn('Look closer',()=>{
          const on=!fig.classList.contains('big')
          for(const f of place.children)f.classList.remove('big')
          fig.classList.toggle('big',on)
          open.title=on?'Back':'Look closer'
        },null,'cover')
        open.prepend(thumbnail(p.path,p.label||''))
        open.setAttribute('aria-label','Look closer'+(p.label?' at '+p.label:''))
        open.lastChild.remove()
        fig.append(open)
      }
      if(p.label)fig.append(el('figcaption','',p.label))
      place.append(fig)
    }
    if(from&&asker)place.after(el('small','waiting-from','The last thing '+who(x)+' handed in, '+when(from.at)))
  }
  // One agent asked and another never answered: answer it, have it asked again, or let the asker go on.
  function open(x){
    const n=x.need, reply=input('Answer it yourself','textarea'), options=el('div','waiting-options picks'),
      act=(what,to,text)=>sent(x,()=>api.question(n.entry,what,text),to)
    reply.rows=1
    options.append(btn('Ask '+n.asked_names+' again',()=>act('again',n.asked_names)),btn('Go on without it',()=>act('drop')))
    card.append(said(n.text,n.text.length>170?'waiting-question long':'waiting-question'),label(unanswered(n)),options,row(reply,btn('Reply',()=>{
      if(!reply.value.trim()){reply.focus();return}
      return act('answer',undefined,reply.value)
    },'send')))
  }
  // Hotaru is meant to be awake and can't be reached. His moon says why, and has what helps.
  function away(x){
    const moon=el('div','waiting-moon'), ground=el('canvas')
    landscape(ground)
    sleeper??=createAstronaut()
    sleeper.set({role:'main',asleep:true})
    moon.setAttribute('aria-hidden','true')
    moon.append(ground,sleeper.element)
    card.append(moon,el('p','waiting-question',asking(x.need,who(x))),
      btn('Check on '+who(x),()=>ctx.go('explore','desk',{side:'playground'}),null,'pill primary'))
  }
  // Main or a project's lead stopped after an error. A lead goes on from its handoff, or another takes its place.
  function stopped(x){
    const options=el('div','waiting-options picks'), main=x.need.agent===ctx.state.main
    options.append(...main?[btn('Start Main',()=>ctx.start('desk'))]
      :[btn('Start it again',()=>sent(x,()=>api.startAgain(x.need.agent),'',who(x)+' is starting again.')),
        btn('Choose another lead',()=>ctx.start(x.need.world))])
    card.append(el('p','waiting-question','It stopped and can’t go on by itself.'),el('p','',x.need.why||x.need.title),
      label('It goes on from its handoff. Messages wait for it.'),options)
  }
  // A program in an agent's terminal wants a choice. It is made there, where all of it can be read.
  function inTerminal(x){
    const choices=el('ul','waiting-choices')
    choices.append(...x.need.options.map(o=>el('li','',o)))
    card.append(el('p','waiting-question',x.need.asked),choices,btn('Open terminal',()=>terminals(x.need.agent),'panel','pill primary'))
  }
  function question(x,now){
    const e=x.entry, place=el('div','waiting-pictures')
    card.append(place,
      said(x.kind==='report_need'?x.need.title:e?.text||x.need.title||'',
        (e?.text||x.need.title||'').length>170&&x.kind!=='report_need'?'waiting-question long':'waiting-question'))
    pictures(x,place,now)
    if(x.kind==='report_need'){
      if(e?.text){
        const full=el('details','waiting-report')
        full.append(el('summary','','Read the report'),said(e.text,''))
        card.append(full)
      }
      const reply=input('Your answer','textarea')
      reply.rows=1
      card.append(row(reply,btn('Reply',()=>{
        if(!reply.value.trim()){reply.focus();return}
        return sent(x,()=>api.reportAnswer(e.id,reply.value))
      },'send','pill primary')))
      foot.prepend(btn('Dismiss',()=>sent(x,()=>api.reportDismiss(e.id))))
      return
    }
    if(!e)return
    const reason=input('Add a reason, or your own answer'), options=el('div','waiting-options picks')
    ;(e.options||[]).forEach((o,i)=>options.append(btn(o,()=>sent(x,()=>api.decide(e.id,i,reason.value)))))
    card.append(options,row(reason,btn('Send my own',()=>{
      if(!reason.value.trim()){reason.focus();return}
      return sent(x,()=>api.decide(e.id,null,reason.value))
    },'send')))
  }
  function draw(){
    const now=++turn, x=line.find(i=>i.key===at)
    card.replaceChildren()
    card.classList.toggle('away',x?.kind==='away')
    foot.replaceChildren()
    paintStrip()
    if(!x){
      const calm=el('div','waiting-none')
      calm.append(el('h3','','Nothing waits for you'))
      card.append(calm)
      return
    }
    if(x.kind==='away')return away(x)
    const head=el('header','waiting-head'), words=el('div','')
    words.append(el('h3','',title(x.world)),label([asking(x.need,who(x)),when(x.at)].filter(Boolean).join(' · ')))
    head.append(face(x.world,ctx.state),words)
    card.append(head)
    if(line.length>1)foot.append(btn('Later',()=>{const i=line.indexOf(x);at=line[(i+1)%line.length].key;draw()},'next'))
    foot.append(grow())
    if(x.need.thread)foot.append(btn('Open the conversation',
      ()=>ctx.talk(x.need.thread===ctx.state.desk?'desk':x.need.world||'desk',{thread:x.need.thread}),'comms','pill plain'))
    if(x.kind==='launch'&&x.launch)card.append(launchCard(x.launch,ctx.state,next))
    else if(x.kind==='held')card.append(heldCard(x.need,ctx.state,title,next)||el('p','',x.need.title))
    else if(x.kind==='failed')stopped(x)
    else if(x.kind==='unanswered')open(x)
    else if(x.kind==='terminal')inTerminal(x)
    else question(x,now)
    card.animate?.([{opacity:0,transform:'translateY(8px)'},{opacity:1,transform:'none'}],
      {duration:matchMedia('(prefers-reduced-motion:reduce)').matches?1:320,easing:'cubic-bezier(.22,.8,.24,1)'})
  }
  function paintStrip(){
    const groups=projectsIn(line)
    strip.hidden=groups.length<2
    strip.replaceChildren(...groups.map(g=>{
      const on=g.items.some(x=>x.key===at), b=btn(title(g.world),()=>{at=g.items[0].key;draw()},null,'waiting-planet')
      b.prepend(face(g.world,ctx.state))
      b.setAttribute('aria-label',title(g.world)+', '+g.items.length+' waiting')
      if(g.items.length>1)b.append(el('small','',String(g.items.length)))
      if(on)b.setAttribute('aria-current','true')
      return b
    }))
  }
  // What only needs reading, or that agents settle between themselves, stays folded under the line.
  async function drawMore(){
    const s=ctx.state, open=await between?.(s).catch(()=>[])||[]
    if(!alive())return
    more.replaceChildren()
    const fold=(name,list,wide)=>{
      const d=el('details','')
      d.append(el('summary','',name),...list)
      d.open=wide
      more.append(d)
    }
    if(s.reports.length)fold((s.reports_unread?s.reports_unread+' new ':'')+(s.reports_unread?s.reports_unread===1?'report':'reports':'Reports'),
      s.reports.map(r=>{
      const b=btn(r.title||'Report',async()=>{
        await api.reportRead(r.entry)
        await ctx.talk(r.world||'desk',{thread:r.thread})
      },'file','list-item')
      b.append(label([title(r.world||'desk'),r.agent_name,when(r.at),r.status==='unread'?'New':''].filter(Boolean).join(' · ')))
      return b
    }),!line.length)
    if(open.length)fold('Between agents',open,!line.length&&!s.reports.length)
  }
  let looking=false
  // Takes a fresh state, and never moves the question the owner is reading.
  const watch=async s=>{
    if(!alive()){if(news===watch)news=null;return}
    const now=s.needs.map(markOf).sort().join(), had=line.map(x=>markOf(x.need)).sort().join()
    if(now===had||looking||card.inert)return
    looking=true
    try{
      const was=line.findIndex(x=>x.key===at)
      await load()
      if(!alive())return
      const stays=line.some(x=>x.key===at)
      at=after(line,at,was)
      stays?paintStrip():draw()
    }catch{}
    finally{looking=false}
  }
  looking=true
  try{await load()}
  catch(err){if(alive())card.replaceChildren(label(err.message));throw err}
  finally{looking=false}
  if(!alive())return
  at=(focus&&line.find(focus)||line[0])?.key||null
  news=watch
  draw()
  await drawMore()
}
