// Hotaru's moon: him, what he made, what the owner left, and what he keeps. All of it comes from resident.py.
import {api,el,btn,action,row,icon,when,fail,toast,modal,sheet} from './surface.js'
import {playground} from './playground.js'
import {openFile,kindOf,thumbnail} from './files.js'
import {landscape} from './moon.js'
import {brands,choose,modelOf} from './seat.js'
import {chat} from './chat.js'
import {moonTalk} from './moon-talk.js'
import {rail,needBars} from './moon-rail.js'
import {thoughts} from './moon-thoughts.js'
import {notePaper,noteList,unread} from './moon-notes.js'
import {tasteGrid} from './moon-taste.js'
import {mindRows} from './moon-mind.js'
import {working} from './crew-model.js'
import {HOME,PLACE,SPOTS,saying,costs,settle,titleOf,lay,onto,became,reversible,within} from './hotaru-model.js'

const STAND=[318,232], PAPER=[262,222]   // where he stands and where his notes for the owner lie
const TABS=[['made','Made'],['mind','Mind'],['questions','Questions'],['taste','Taste'],['self','Self'],['talk','Talk']]
const at=([x,y])=>({left:x/6.4+'%',top:y/5.6+'%'})
const still=()=>matchMedia('(prefers-reduced-motion: reduce)').matches
const SYMBOL={html:'explore',image:'edit',video:'film',audio:'sound'}

// The moon, or the study archive in its place. Returns refresh and destroy.
export function playgroundSpace(wrap,{scope}){
  // -- the parts ----------------------------------------------------------------------------------
  const root=el('section','moon'), sky=el('div','moon-sky'), home=el('div','moon-home')
  const head=el('header'), foot=el('footer')
  const name=el('h1'), status=el('p'), inner=el('p','moon-inner'), side=el('div','moon-side')
  const figure=el('div','moon-pilot'), shadow=el('i','moon-shadow'), ground=el('canvas')
  const drawer=el('aside','moon-drawer glass'), tabs=el('div','moon-tabs'), heading=el('h2'), body=el('div','moon-body')
  const wake=btn('Wake',()=>turn(saying(view).wake),'explore','pill wake'), rest=btn('Rest',()=>turn('rest'),null,'pill rest')
  let view=null, pending=false, read=0, ended=false, archive=null, tab=null, drawn='', shelf=''
  let spots=new Map(), laid='', leaving=false, pos=STAND, place=null, stroll=null, later=[]
  root.setAttribute('aria-label','Hotaru’s moon')
  status.setAttribute('role','status')
  // Who thinks with the brand and model he has. Before he first wakes, the choice is kept for then.
  function thinker(){
    if(!view||view.old||!view.provider)return null
    const mine=view.agent&&!view.problem&&scope.state.agents.find(a=>a.id===view.agent)
    return mine||{id:'hotaru',name:view.name,provider:view.provider,model:view.model,effort:view.effort,role:'pm',state:'resting',
      choose:async(provider,picked,effort)=>{view=await api.explore({resident:'hotaru',provider,model:picked,...(effort?{effort}:{})});draw()}}
  }
  brands().then(()=>{if(view&&!ended)draw()}).catch(()=>{})
  const info=el('div','moon-info'), bars=needBars()
  info.append(name,status,inner)
  const tabOf={}
  for(const [id,label] of TABS){
    const t=el('button','moon-tab',label)
    t.type='button'
    t.setAttribute('role','tab')
    t.onclick=()=>open(id)
    tabOf[id]=t
  }
  tabs.setAttribute('role','tablist');tabs.setAttribute('aria-label','What Hotaru keeps')
  tabs.append(...Object.values(tabOf))
  body.setAttribute('role','tabpanel')
  const top=el('div','moon-drawer-head')
  top.append(heading,tabs,action('Close','close',()=>open(null)))
  drawer.append(top,body)
  drawer.hidden=true
  const chooser=el('input')
  chooser.type='file';chooser.multiple=true;chooser.hidden=true
  chooser.onchange=()=>{leave([...chooser.files]);chooser.value=''}
  const things=rail([['trail','Line of thought','thought',()=>open(tab==='trail'?null:'trail')],
    ['give','Leave something','upload',()=>chooser.click()],
    ['look','Look closer','search',()=>open(tabOf[tab]?null:'made')],
    ['archive','Archive','history',archiveOpen],
    ['notes','Notes','note',()=>open(tab==='notes'?null:'notes')],
    ['provider','Provider','chip',()=>{const a=thinker();if(a)choose(scope,a,draw)}]]), {give}=things.of
  give.title='Put a file on the moon, without a word. You can also drop one there.'
  const paper=notePaper(()=>open('notes'))
  Object.assign(paper.element.style,at(PAPER))
  paper.element.dataset.y=PAPER[1]
  root.append(chooser)
  head.append(info,bars.element)
  side.append(things.element,drawer)
  ground.setAttribute('aria-hidden','true')
  home.append(ground,shadow,figure,paper.element)
  sky.append(home)
  const cost=el('p','moon-quiet')
  const talk=moonTalk({scope,root,view:()=>view,started:()=>{clearTimeout(stroll);stroll=null;scope.astronaut.act?.({face:0,look:0})},readOn:()=>open('talk')})
  const speak=el('div','moon-speak')
  let panel=null   // the part of the drawer that redraws itself
  speak.append(talk.bar,rest,wake)
  home.append(talk.over)
  foot.append(talk.mine,speak,cost)
  root.append(head,side,sky,foot)

  const current=()=>!ended&&!archive&&root.isConnected

  // -- what the host says -------------------------------------------------------------------------
  // Reads his state at most every 2.5 seconds unless forced. An older host doesn't know the question.
  async function load(force){
    if(!force&&(pending||Date.now()-read<2500))return
    read=Date.now()
    let next
    try{next=await api.explore({resident:true})}
    catch(e){
      if(ended)return
      if(!(e.status>=400&&e.status<500)||view&&!view.old)return void(view||(status.textContent='Aki isn’t answering'))
      next={name:'Hotaru',old:true,made:[],interests:[],asked:[],taste:''}
    }
    if(ended)return
    view=next
    draw()
  }
  async function turn(want){
    if(!want||pending)return
    pending=true;wake.disabled=true
    try{view=await api.explore({resident:'hotaru',awake:want==='wake'})}
    catch(e){fail(e)}
    finally{pending=false;if(!ended)draw()}
  }
  // Copies the owner's files into Hotaru's folder, to lie where they were dropped. Asks nothing of him.
  async function leave(files,point){
    if(!files.length||leaving||!view||view.old)return
    leaving=true;give.disabled=true
    try{
      if(!view.world)view=await api.explore({resident:'hotaru',home:true})
      let put=0
      for(const [i,file] of files.slice(0,6).entries()){
        const {result}=await api.upload(view.world,file)
        if(!result.duplicate)put++
        if(point)await api.explore({resident:'hotaru',gift:result.id,at:onto([point[0]+i*34,point[1]+i*10])})
      }
      toast(put?'It’s on the moon. '+view.name+' is told once, at the start of the next time awake.':'That is already on the moon.')
    }catch(e){fail(e)}
    finally{leaving=false;give.disabled=false;if(!ended)load(true)}
  }
  const carries=e=>!archive&&view&&!view.old&&e.dataTransfer?.types.includes('Files')
  const over=e=>{if(carries(e))root.dataset.drop='true'}
  const gone=e=>{if(!e.relatedTarget)delete root.dataset.drop}
  document.addEventListener('dragenter',over)
  document.addEventListener('dragleave',gone)
  root.addEventListener('dragover',e=>{if(carries(e))e.preventDefault()})
  root.addEventListener('drop',e=>{
    delete root.dataset.drop
    if(!carries(e))return
    e.preventDefault()
    const r=home.getBoundingClientRect()
    leave([...e.dataTransfer.files],[(e.clientX-r.left)/r.width*640,(e.clientY-r.top)/r.height*560])
  })

  // -- drawing the moon ---------------------------------------------------------------------------
  // Says once, each time it happens, that his brand's sign-in expired, and opens the brand's own.
  let askedSignIn=false
  function signInWindow(){
    if(!view?.signin){askedSignIn=false;return}
    if(askedSignIn||sheet.open)return
    askedSignIn=true
    const label=view.label||view.signin, box=modal('Hotaru needs a sign-in','moon-signin')
    box.append(el('p','',label+'’s sign-in has expired on this Mac, so he fell asleep again as soon as he woke. Sign in, then wake him.'))
    const go=btn('Sign in to '+label,async()=>{
      try{await api.brandSignin(view.signin);toast('Terminal is open: sign in there, then wake Hotaru.');sheet.close()}
      catch(e){fail(e)}
    },'','pill primary')
    box.append(row(go,btn('Not now',()=>sheet.close(),'','pill')))
  }
  function draw(){
    signInWindow()
    if(!view||archive)return
    const him=scope.state.agents.find(a=>a.id===view.agent)
    view.talking=working(him)?him:null
    const {text,asleep,wake:offer}=saying(view), mind=thinker()
    name.textContent=view.name
    if(status.textContent!==text)status.textContent=text
    const inside=within(view,asleep)
    if(inner.textContent!==inside)inner.textContent=inside
    inner.hidden=!inside
    tabOf.mind.hidden=!view.mind
    bars.refresh(view)
    paper.refresh(view)
    things.of.notes.hidden=!view.notes
    things.count('notes',unread(view))
    things.of.provider.hidden=!mind
    if(mind)things.name('provider','Provider: '+modelOf(mind))
    wake.hidden=!offer&&!view.old
    wake.disabled=pending||!offer
    wake.dataset.offer=offer||''
    const ask=offer==='rest'?'Let '+view.name+' rest':'Wake '+view.name
    wake.lastChild.textContent=ask
    wake.setAttribute('aria-label',ask)
    rest.hidden=offer!=='wake'||!view.awake||!view.agent
    rest.disabled=pending
    rest.lastChild.textContent='Let '+view.name+' rest'
    cost.textContent=costs(view)
    cost.style.visibility=offer==='wake'?'visible':'hidden'
    root.dataset.met=!!view.agent
    give.hidden=!!view.old
    root.dataset.quiet=view.why==='busy'&&!!view.quiet
    root.dataset.asleep=asleep
    scope.astronaut.set({role:'main',asleep})
    if(asleep||root.dataset.quiet==='true'){clearTimeout(stroll);stroll=null;if(pos!==STAND)walkTo(STAND)}
    else if(!stroll)walkAbout()
    ownPlace()
    makings()
    gifts()
    if(tab)refill()
    talk.refresh()
    if(scope.options.talk&&view.agent){talk.focus(scope.options.draft);scope.options.talk=false}
  }

  // Uses his own moon.html as the ground once he has made one. A light color-scheme keeps its background clear.
  function ownPlace(){
    const mine=view.made.find(m=>m.path===PLACE), key=mine?mine.at:null
    if(place===key)return
    place=key
    root.querySelector('.moon-own')?.remove()
    ground.hidden=!!mine
    root.dataset.own=!!mine
    if(mine)live(PLACE).then(frame=>{
      if(!current()||place!==key)return
      frame.className='moon-own'
      root.prepend(frame)
    },()=>{ground.hidden=false;root.dataset.own=false})
  }
  // A page he made, sandboxed apart from TAKAMA and the network (viewer.py).
  async function live(path){
    const {result:v}=await api.view(path,true), frame=el('iframe')
    frame.title=titleOf(path)
    frame.tabIndex=-1
    frame.referrerPolicy='no-referrer'
    frame.setAttribute('sandbox','allow-scripts')
    frame.src=location.protocol+'//'+location.hostname+':'+v.port+v.url
    return frame
  }

  // A file as a small picture: itself, or a symbol for its kind.
  const sign=(path,size)=>kindOf(path)==='image'?thumbnail(path):icon(SYMBOL[kindOf(path)]||'file',size)
  // The same for what he made, with TAKAMA's last picture of a page (resident_record.py).
  const look=(path,size)=>kindOf(path)!=='image'&&view.pictures?.[path]?thumbnail(view.pictures[path]):sign(path,size)
  // A small picture for the parts of the drawer; `picture` is one taken at another time.
  const face=(path,picture)=>picture?thumbnail(picture):look(path,18)
  const took=next=>{view=next;draw()}
  // Stands what he made on the moon, the newest at the front and running.
  function makings(){
    const here=view.made.filter(m=>m.path!==PLACE).slice(0,SPOTS.length)
    const key=JSON.stringify(here.map(m=>[m.path,m.at,view.pictures?.[m.path]]))
    if(key===drawn)return
    const first=drawn===''
    drawn=key
    const known=new Set(spots.keys())
    spots=settle(spots,here.map(m=>m.path),[...lay(view.gifts||[]).values()])
    for(const old of home.querySelectorAll('.moon-thing:not(.moon-gift)'))old.remove()
    for(const [i,m] of here.entries()){
      const spot=SPOTS[spots.get(m.path)]
      const b=el('button','moon-thing'+(i===0?' newest':'')+(!first&&!known.has(m.path)?' fresh':''))
      b.type='button'
      b.setAttribute('aria-label','Open '+titleOf(m.path))
      Object.assign(b.style,at(spot))
      b.dataset.y=spot[1]
      const face=el('span','moon-face')
      face.append(look(m.path,18))
      if(i===0&&kindOf(m.path)==='html')live(m.path).then(f=>{if(b.isConnected)face.replaceChildren(f)},()=>{})
      b.append(face,el('span','moon-tip',titleOf(m.path)))
      b.onclick=()=>openFile(m.path)
      home.append(b)
    }
    stack()
  }

  // Lays out what the owner left, lit until TAKAMA has seen him open it.
  function gifts(){
    const all=view.gifts||[], places=lay(all), key=JSON.stringify([all.map(g=>[g.id,g.looked,g.used.length]),[...places]])
    if(key===laid)return
    const before=new Set([...home.querySelectorAll('.moon-gift')].map(b=>b.dataset.id)), first=laid===''
    laid=key
    for(const old of home.querySelectorAll('.moon-gift'))old.remove()
    for(const g of all.filter(g=>places.has(g.id))){
      const spot=places.get(g.id), face=el('span','moon-face')
      const b=el('button','moon-thing moon-gift'+(first||before.has(g.id)?'':' fresh'))
      b.type='button'
      b.dataset.id=g.id
      b.dataset.seen=g.looked>0||g.used.length>0
      b.dataset.y=spot[1]
      b.setAttribute('aria-label','Open '+titleOf(g.path)+', left by you')
      Object.assign(b.style,at(spot))
      face.append(sign(g.path,15))
      b.append(face,el('span','moon-tip',titleOf(g.path)+' · '+became(g).toLowerCase()))
      b.onclick=()=>openFile(g.path)
      home.append(b)
    }
    stack()
  }

  // -- his body -----------------------------------------------------------------------------------
  // Small movements while he is awake; they never say what he is doing.
  function put(p){
    for(const n of [figure,shadow,talk.over]){n.getAnimations().forEach(a=>a.cancel());Object.assign(n.style,at(p))}
    pos=p
    stack()
  }
  // Puts things below him in front of him, and the rest behind. His note for the owner stays in front, so it can be read and pressed.
  function stack(){for(const n of home.querySelectorAll('.moon-thing,.moon-paper'))n.style.zIndex=n===paper.element||Number(n.dataset.y)>pos[1]+3?3:1}
  function walkTo(to){
    const from=pos, far=Math.hypot(to[0]-from[0],(to[1]-from[1])*1.6)
    put(from)
    if(still()||far<6)return put(to)
    const duration=320+far/46*1000, opts={duration,easing:'cubic-bezier(.32,.06,.6,.96)',fill:'forwards'}
    for(const n of [figure,shadow,talk.over])n.animate([at(from),at(to)],opts)
    scope.astronaut.act?.({walking:true,pace:46/21,face:Math.max(-1,Math.min(1,(to[0]-from[0])/60)),look:0})
    pos=to
    later.push(setTimeout(()=>{stack();scope.astronaut.act?.({walking:false,face:0,look:0})},duration))
  }
  function walkAbout(){
    stroll=setTimeout(()=>{
      if(!current())return
      if(document.visibilityState==='visible'&&!talk.busy){
        const near=[...spots.values()].map(i=>[SPOTS[i][0]+(SPOTS[i][0]>320?-52:52),SPOTS[i][1]+26])
        const choices=[STAND,...near].filter(p=>p!==pos)
        if(choices.length)walkTo(choices[Math.floor(Math.random()*choices.length)])
      }
      walkAbout()
    },9000+Math.random()*9000)
  }
  figure.onclick=()=>{
    if(still()||root.dataset.asleep==='true')return
    scope.astronaut.act?.({face:0,look:0,crouch:.8})
    later.push(setTimeout(()=>{scope.astronaut.act?.({crouch:0,land:true})},260))
  }

  // -- what he keeps ------------------------------------------------------------------------------
  const PANELS={trail:()=>thoughts({view:()=>view,face,open:openFile}),
    notes:()=>noteList({view:()=>view,face,open:openFile,changed:took,answer:text=>{open(null);talk.focus(text)}}),
    taste:()=>tasteGrid({view:()=>view,face,open:openFile,pictured:path=>kindOf(path)==='image'||view.pictures?.[path]})}
  const shownIn=id=>tabOf[id]?'look':id
  function open(next){
    const from=shownIn(tab)
    tab=next
    panel?.destroy?.()
    panel=null
    drawer.hidden=!tab
    root.dataset.open=!!tab
    things.current(tab&&shownIn(tab))
    tabs.hidden=!tabOf[tab]
    heading.hidden=!tab||!!tabOf[tab]
    heading.textContent=tab==='trail'?'Line of thought':'Notes from '+view?.name
    drawer.setAttribute('aria-label',tabOf[tab]?'What Hotaru keeps':heading.textContent)
    for(const [id,t] of Object.entries(tabOf))t.setAttribute('aria-selected',String(id===tab))
    shelf=''
    if(tab)refill()
    else things.of[from]?.focus({preventScroll:true})
  }
  // Redraws the drawer and keeps the keyboard in it.
  function refill(){
    const held=body.contains(document.activeElement)
    fill()
    if(held&&!body.contains(document.activeElement))(tabOf[tab]||things.of[tab]).focus({preventScroll:true})
  }
  // The open tab, drawn again only when what it shows changed.
  function fill(){
    if(PANELS[tab]){
      if(panel)return panel.refresh()
      panel=PANELS[tab]()
      return body.replaceChildren(panel.element)
    }
    const key=JSON.stringify([tab,
      tab==='made'?[view.made,view.gifts,view.pictures,view.record]:tab==='self'?[view.lines,view.changes]:tab==='mind'?view.mind:tab==='talk'?talk.thread:
        [view.interests,view.asked]])
    if(key===shelf)return panel?.refresh()
    shelf=key
    if(tab==='talk'&&talk.thread){
      const box=el('div','moon-past')
      body.replaceChildren(box)
      panel=chat(box,talk.thread,{scope:Object.create(scope,{id:{value:view.world}}),place:path=>scope.go('canvas',view.world,{place:path}),trackRead:true,who:thinker})
      return
    }
    const nothing=text=>body.replaceChildren(el('p','moon-quiet',text))
    if(tab==='talk')return nothing('Nothing said yet.')
    if(tab==='made'){
      if(!view.made.length&&!view.gifts?.length)return nothing('Nothing yet.')
      const list=el('div','moon-made')
      for(const m of view.made){
        const b=el('button','moon-item'), face=el('span','moon-swatch'), words=el('span')
        b.type='button'
        face.append(look(m.path,18))
        words.append(el('b','',titleOf(m.path)),el('small','',when(new Date(m.at*1000).toISOString())))
        b.append(face,words)
        b.onclick=()=>openFile(m.path)
        list.append(b)
      }
      if(!view.made.length)list.append(el('p','moon-quiet','Nothing made yet.'))
      body.replaceChildren(list)
      if(view.gifts?.length)body.append(el('h3','','Left by you'),...view.gifts.map(giftRow))
      const ways=row(btn('Show in Finder',()=>api.reveal(HOME).catch(fail),'folder','pill'))
      if(view.record)ways.prepend(btn('Every version',()=>openFile(view.record),'history','pill'))
      ways.classList.add('moon-ways')
      body.append(ways)
    }else if(tab==='mind'){
      if(!view.mind)return nothing('Nothing yet.')
      body.replaceChildren(...mindRows(view.mind))
    }else if(tab==='self'){
      const lines=view.lines||[], changes=view.changes||[]
      if(!changes.length)return nothing('Nothing yet. '+view.name+' may write a line here in a quiet time.')
      body.replaceChildren(...lines.map(l=>el('p','moon-line',l.line)))
      if(!lines.length)body.append(el('p','moon-quiet','No lines now.'))
      body.append(el('h3','','How it changed'),...changes.map(c=>changeRow(c,lines)))
    }else{
      if(!view.interests.length&&!view.asked.length)return nothing('No questions yet.')
      body.replaceChildren()
      for(const i of view.interests){
        const q=el('article','moon-question')
        q.append(el('b','',i.question))
        const last=i.steps?.[i.steps.length-1]
        if(last?.note)q.append(el('p','',last.note))
        if(i.status!=='active')q.append(el('small','','Left for now'))
        body.append(q)
      }
      if(view.asked.length)body.append(el('h3','','Asked the web'))
      for(const a of view.asked){
        const d=el('details','moon-asked')
        d.append(el('summary','',a.question))
        if(a.expected)d.append(el('p','moon-expected','He expected: '+a.expected))
        d.append(el('p','',a.found||'Nothing came back.'))
        body.append(d)
      }
    }
  }

  function giftRow(g){
    const line=el('div','moon-left'), b=el('button','moon-item'), face=el('span','moon-swatch'), words=el('span')
    b.type='button'
    face.append(sign(g.path,18))
    words.append(el('b','',titleOf(g.path)),el('small','',became(g)))
    b.append(face,words)
    b.onclick=()=>openFile(g.path)
    line.append(b)
    if(!g.looked&&!g.used.length)line.append(action('Take back '+titleOf(g.path),'undo',()=>api.refUndo(g.id).then(()=>load(true),fail)))
    return line
  }
  function changeRow(c,lines){
    const a=el('article','moon-question moon-change')
    a.dataset.undone=c.undone
    a.append(el('b','',c.after??'Let go: '+c.before))
    if(c.before&&c.after)a.append(el('small','','Before: '+c.before))
    a.append(el('p','',c.because))
    const foot=row(el('small','',(c.undone?'You took this back · ':'')+when(new Date(c.at*1000).toISOString())))
    if(reversible(c,lines))foot.append(btn('Take back',async()=>{
      try{view=await api.explore({resident:'hotaru',take_back:c.id});draw()}catch(e){fail(e)}
    },'undo','pill small'))
    a.append(foot)
    return a
  }

  // -- coming and going ---------------------------------------------------------------------------
  function archiveOpen(){
    quiet()
    const host=el('div','moon-archive'), content=el('div')
    host.append(btn('Back to the moon',()=>{archive.destroy();archive=null;mount()},'back','pill moon-back'),content)
    wrap.replaceChildren(host)
    archive=playground(content,{scope})
  }
  function quiet(){clearTimeout(stroll);stroll=null;later.forEach(clearTimeout);later=[]}
  function mount(){
    wrap.replaceChildren(root)
    figure.append(scope.astronaut.element)
    put(STAND)
    load(true)
  }
  root.addEventListener('keydown',e=>{if(e.key==='Escape'&&tab)open(null)})
  landscape(ground)
  if(scope.options.bench)archiveOpen()
  else mount()
  return {refresh(){return archive?archive.refresh():load()},destroy(){
    ended=true
    talk.destroy()
    panel?.destroy?.()
    document.removeEventListener('dragenter',over)
    document.removeEventListener('dragleave',gone)
    quiet()
    archive?.destroy()
  }}
}
