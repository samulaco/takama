// The Playground: the two explorers, the studies from their turns, and their settings.
import {api,el,btn,input,when} from './surface.js'
import {studyScene} from './playground-scene.js'

// -- explorers and limits -------------------------------------------------------------------------
const seats=[['hermes','Hermes'],['codex','Codex']]
// Shown to the owner; keep in step with playground_cli.py. The host names the service behind Hermes.
const paidBy=on=>on?'your '+on.service+' API key':'an API key you pay for'
const madeOf={hermes:on=>'Hermes on '+paidBy(on)+' ('+(on?on.model+', ':'')+'pay per token) · a to-do tool only, no files or web · 2 turns a day',
  codex:()=>'Codex on your ChatGPT login · sandboxed away from the vault, no shell or web · 2 turns a day'}
const turns=2
const seedLimit=300
const limit=25000
const numbers=new Intl.NumberFormat()

// -- the page -------------------------------------------------------------------------------------
export function playground(wrap,{scope}){
  const root=el('section','playground')
  root.setAttribute('aria-label','Playground')
  wrap.replaceChildren(root)
  const head=el('header','playground-head')
  const heading=el('div')
  const question=el('h1','','Playground')
  const attribution=el('p','playground-quiet')
  const status=el('p','playground-status playground-quiet')
  status.setAttribute('role','status')
  heading.append(attribution,question,status)

  const options=el('details','playground-settings')
  options.append(el('summary','','Studio settings'))
  const controls=el('div','playground-controls')
  options.append(controls)
  head.append(heading,options)

  const canvas=el('canvas','playground-cloud')
  canvas.setAttribute('aria-label','Study point cloud. Drag or use the arrow keys to orbit.')
  canvas.tabIndex=0
  const scene=studyScene(canvas)
  const empty=el('p','playground-quiet playground-empty')
  const labels=el('div','playground-scene-labels')
  const view=el('div','playground-stage')
  view.append(canvas,empty,labels)

  const timeline=el('div','playground-timeline')
  const scrub=el('input','playground-scrub')
  scrub.type='range'
  scrub.min=0
  scrub.step=1
  scrub.setAttribute('aria-label','Study revision')
  const previous=btn('Previous revision',()=>choose(index-1),'back','icon-only')
  const next=btn('Next revision',()=>choose(index+1),'next','icon-only')
  const position=el('span','playground-quiet')
  const compare=btn('Compare previous',()=>{comparing=!comparing;drawStudy()})
  const keep=btn('Bring to Canvas',keepStudy,'canvas')
  timeline.append(previous,scrub,next,position,compare,keep)
  scrub.oninput=()=>choose(Number(scrub.value))
  const caption=el('section','playground-caption')
  caption.setAttribute('aria-label','Study notes')

  const switches=el('div','playground-switches')
  const schedules=new Map()
  for(const [key,label] of [['at_start','Explore on launch'],['on','Explore while idle']]){
    const toggle=el('button','switch')
    toggle.type='button'
    toggle.setAttribute('role','switch')
    toggle.append(el('span','',label),el('i'))
    toggle.onclick=()=>{if(state&&!pending)return change({[key]:!state[key]})}
    switches.append(toggle)
    schedules.set(key,toggle)
  }
  const usage=el('p','playground-usage')
  const meter=el('meter','playground-meter')
  meter.setAttribute('aria-label','Shared daily tokens used')
  const budget=el('div','playground-budget')
  budget.append(usage,meter)
  controls.append(switches,budget)
  const timing=el('p','playground-quiet playground-timing',
    'Launch starts one turn when the studio is free. Idle exploration waits 10 minutes. Both wait at least 3 hours after the last turn. Limits reset at midnight UTC.')
  const goes=el('p','playground-quiet playground-timing')
  controls.append(timing,goes)

  const grid=el('div','playground-seats')
  const panels=new Map(seats.map(([id,name])=>[id,seatPanel(id,name)]))
  for(const panel of panels.values()) grid.append(panel.card)

  const inspiration=el('details','playground-inspiration')
  inspiration.append(el('summary','','Shared inspiration'))
  const seed=input('Optional starting point for both explorers','textarea')
  seed.maxLength=seedLimit
  seed.rows=3
  const save=btn('Save inspiration',()=>{if(editedSeed) return change({seed:seed.value.trim()})})
  const count=el('small','playground-quiet')
  const seedActions=el('div','playground-seed-actions')
  seedActions.append(count,save)
  inspiration.append(seed,seedActions)
  controls.append(inspiration)
  root.append(head,view,timeline,caption,grid)

  let state=null, ended=false, read=false, pending=null, revision=0, lastRead=-Infinity
  let readError='', actionError='', editedSeed=false
  let entries=[], signature='', shown='', index=0, follows=true, comparing=false, saving=false
  const current=()=>!ended&&scope.current()&&root.isConnected
  seed.oninput=()=>{
    editedSeed=seed.value!==(state?.seed||'')
    drawSeed()
  }
  seed.onblur=draw

  function seatPanel(id,name){
    const card=el('div','playground-seat')
    card.dataset.explorer=id
    const label=el('strong','',name)
    const availability=el('span','playground-quiet playground-availability')
    const wallet=el('p','playground-quiet playground-wallet')
    const run=btn('Explore now',()=>{if(canRun(id)) return change({run:id})},'explore')
    run.setAttribute('aria-label','Explore now with '+name)
    const signIn=el('p','playground-quiet playground-sign-in')
    const made=el('small','playground-quiet playground-made')
    card.append(label,made,availability)
    if(id==='hermes') card.append(wallet)
    card.append(run,signIn)
    return {card,label,made,run,availability,signIn,wallet}
  }

  // -- studies ------------------------------------------------------------------------------------
  function choose(value){
    if(!entries.length)return
    index=Math.min(entries.length-1,Math.max(0,value))
    follows=index===entries.length-1
    drawStudy()
  }

  function drawStudy(animate=false){
    const entry=entries[index]
    const before=entry&&entries.slice(0,index).reverse().find(other=>other.id===entry.id)
    const paired=Boolean(comparing&&before?.step.visual&&entry?.step.visual)
    const visual=entry?.step.visual
    const key=[entry?.key,paired&&before.key].join('|')
    if(key!==shown){
      shown=key
      scene.show(paired?[before.step.visual,visual]:[visual],{animate})
      labels.replaceChildren(...(paired?[el('span','','Earlier'),el('span','','Selected')]:[]))
    }
    canvas.hidden=!visual
    empty.hidden=Boolean(visual)
    empty.textContent=visual?'':entry?.step.note||'A study will appear here after an explorer’s first turn.'
    timeline.hidden=!entry
    scrub.max=Math.max(0,entries.length-1)
    scrub.value=index
    scrub.setAttribute('aria-valuetext',entry?entry.name+' · '+when(entry.step.at):'No studies')
    previous.disabled=index===0
    next.disabled=index>=entries.length-1
    position.textContent=(index+1)+' / '+entries.length
    compare.hidden=!(before?.step.visual&&visual)
    compare.setAttribute('aria-pressed',String(paired))
    keep.disabled=saving
    keep.title='Bring to Canvas · '+(scope.state?.worlds?.find(w=>w.id===scope.id)?.name||'Main')
    question.textContent=entry?.step.question||entry?.question||'Playground'
    attribution.textContent=entry?[entry.name,when(entry.step.at),entry.step.skill].filter(Boolean).join(' · '):''
    caption.replaceChildren()
    if(!entry)return
    const {step,id}=entry
    if(visual){
      const palette=el('div','playground-palette')
      for(const color of visual.palette){
        const swatch=el('span','playground-quiet',color)
        swatch.style.setProperty('--swatch',color)
        palette.append(swatch)
      }
      caption.append(palette,el('p','',step.note))
    }
    if(step.next)caption.append(el('p','playground-quiet','Next · '+step.next))
    if(step.reply){
      const reply=el('blockquote')
      reply.append(el('small','playground-quiet','Reply to '+seats.find(([peer])=>peer!==id)[1]),el('p','',step.reply))
      caption.append(reply)
    }
  }

  // Every explorer's turns in one timeline. Stays on the chosen study, or follows the newest.
  function drawHistory(){
    const incoming=(state?.agents||[]).flatMap(agent=>agent.steps.map((step,i)=>({
      id:agent.id,name:agent.name,step,question:i===agent.steps.length-1?agent.question:'',
      key:agent.id+':'+step.at
    }))).sort((a,b)=>Date.parse(a.step.at)-Date.parse(b.step.at))
    const nextSignature=JSON.stringify(incoming)
    if(nextSignature===signature)return
    signature=nextSignature
    const selected=entries[index]?.key
    const old=entries.at(-1)?.key
    entries=incoming
    const retained=entries.findIndex(entry=>entry.key===selected)
    index=follows||retained<0?Math.max(0,entries.length-1):retained
    drawStudy(follows&&entries.at(-1)?.key!==old)
  }

  // Copies a study to the canvas as a note and shapes, once.
  async function keepStudy(){
    const entry=entries[index]
    if(!entry||saving)return
    saving=true
    keep.disabled=true
    try{
      const world=scope.id||'desk'
      const board=await api.space(world)
      if(!current())return
      const {step}=entry
      const id='playground-'+entry.key.replace(/[^a-z0-9-]/gi,'-')
      if(!board.nodes.some(node=>node.id===id)){
        const x=board.nodes.reduce((right,node)=>Math.max(right,node.x+node.w),0)+60
        const text=[entry.name+' · '+when(step.at),step.question||entry.question,step.note,
          step.reply&&'Reply · '+step.reply,step.next&&'Next · '+step.next].filter(Boolean).join('\n\n')
        const nodes=[{id,kind:'note',x,y:0,w:360,h:340,text}]
        if(step.visual){
          const {palette,shapes}=step.visual
          if(shapes.length){
            for(const [i,[left,top,width,height,color]] of [[0,0,100,100,0],...shapes].entries()){
              nodes.push({id:id+'-shape-'+i,kind:'rect',x:x+384+left*4,y:top*2.5,w:width*4,h:height*2.5,color:palette[color]})
            }
          }else{
            nodes.push({id:id+'-palette',kind:'palette',title:'Study palette',x:x+384,y:0,w:300,h:150,items:palette})
          }
        }
        await api.saveSpace({world,revision:board.revision,nodes:[...board.nodes,...nodes]})
      }
      if(current()) await scope.go('canvas',world,{focus:id})
    }finally{
      saving=false
      keep.disabled=false
    }
  }

  // -- explorers and settings ---------------------------------------------------------------------
  function canRun(id){
    const agent=state?.agents?.find(item=>item.id===id)
    return !!agent?.ready&&!pending&&!state.busy&&agent.today<turns&&state.used<state.limit
  }

  function drawSeat(id,name){
    const panel=panels.get(id)
    const agent=state?.agents?.find(item=>item.id===id)
    const active=state?.busy===id||pending?.run===id
    const on=state?.hermes
    panel.label.textContent=agent?.name||name
    panel.made.textContent=madeOf[id](on)
    if(id==='hermes'){
      goes.textContent='Your saved inspiration and previous studies go to Codex through your ChatGPT subscription and to Hermes through '+paidBy(on)+'.'
      panel.signIn.textContent=on?'Add '+on.key_name+' to ~/.hermes/profiles/'+on.profile+'/.env for the '+on.service+' API':''
    }
    panel.run.setAttribute('aria-disabled',String(!canRun(id)))
    panel.availability.textContent=active?'Exploring…':
      agent?.why&&agent.why!==state?.why?agent.why:agent?(agent.today||0)+' / '+turns+' turns today':'Checking connection…'
    panel.signIn.hidden=id!=='hermes'||!/sign[ -]?in/i.test(agent?.why||'')
    if(id==='hermes'){
      const money=state?.balance
      panel.wallet.hidden=!money
      if(money){
        const {format}=new Intl.NumberFormat(undefined,{style:'currency',currency:money.currency})
        panel.wallet.textContent=(on?on.service+' ':'')+'API balance: '+format(money.total)+' left'
        panel.wallet.title='Granted '+format(money.granted)+' · topped up '+format(money.topped_up)+(money.available?'':' · marked unavailable')
      }
    }
  }

  function drawSeed(){
    count.textContent=seed.value.length+' / '+seedLimit
    save.setAttribute('aria-disabled',String(!state||!!pending||!editedSeed))
  }

  function draw(){
    const {used=0,limit:daily=limit}=state||{}
    const active=state?.busy||pending?.run
    for(const [key,toggle] of schedules){
      toggle.setAttribute('aria-disabled',String(!state||!!pending))
      toggle.setAttribute('aria-checked',String(!!state?.[key]))
    }
    usage.textContent=numbers.format(used)+' shared tokens today · pauses at '+numbers.format(daily)
    meter.max=daily
    meter.value=Math.min(used,daily)
    if(state?.day) meter.title='Usage day '+state.day
    const activeName=seats.find(([id])=>id===active)?.[1]
    const message=actionError||readError||(activeName?activeName+' is exploring…':'')||state?.why||
      (state?.startup_pending?'A launch turn is waiting.':state?.at_start?'Launch exploration is enabled.':
        state?.on?'Idle exploration is on.':state?'':'Loading Playground…')
    if(status.textContent!==message) status.textContent=message
    if(!editedSeed&&!pending&&document.activeElement!==seed) seed.value=state?.seed||''
    drawSeed()
    drawHistory()
    for(const [id,name] of seats) drawSeat(id,name)
  }

  // -- the host -----------------------------------------------------------------------------------
  // Asks every 14 seconds, or every 3 while someone explores.
  async function refresh(){
    const interval=state?.busy?3000:14000
    if(!current()||read||pending||performance.now()-lastRead<interval) return
    read=true
    lastRead=performance.now()
    const seen=revision
    try{
      const result=await api.explore({playground:true})
      if(!current()||revision!==seen) return
      state=result
      readError=''
    }catch(error){
      if(current()&&revision===seen) readError='Could not load Playground. '+error.message
    }finally{
      read=false
      if(current()&&revision===seen) draw()
    }
  }

  // Sends one change; an answer to an earlier refresh is then dropped.
  async function change(payload){
    if(!current()||!state||pending) return
    revision++
    pending=payload
    actionError=readError=''
    draw()
    try{
      const result=await api.explore({playground:true,...payload})
      if(!current()) return
      state=result
      if('seed' in payload&&seed.value.trim()===payload.seed){
        seed.value=state.seed||''
        editedSeed=false
      }
    }catch(error){
      if(current()) actionError='Could not update Playground. '+error.message
    }finally{
      pending=null
      lastRead=performance.now()
      if(current()) draw()
    }
  }

  drawStudy()
  draw()
  refresh()
  return {refresh,destroy(){ended=true;scene.destroy()}}
}
