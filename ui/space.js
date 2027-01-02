// The spatial page's shell: the places, navigation, Worlds, the inbox and the menu.
import {playgroundSpace} from './hotaru.js'
import {commonsSpace} from './commons.js'
import {agentSettings,agentViews} from './agent-settings.js'
import {waiting,waitingNews} from './waiting.js'
import {keyOf} from './waiting-model.js'
import {wear} from './mood.js'
import {openAgreed} from './agreed.js'
import {worldTies} from './world-ties.js'
import {inspiration} from './inspiration.js'
import {api,$,el,btn,action,input,select,label,row,hash,fail,modal,sheet,safeColor,projectName} from './surface.js'
import {planetImage} from './planets.js'
import {createCosmos} from './cosmos.js'
import {firstToday} from './opening.js'
import {createAstronaut} from './astronaut.js'
import {workspace} from './work.js'
import {group} from './group.js'
import {library,projects} from './library.js'
import {discoveries} from './discover.js'
import {brands} from './access.js'
import {budgets} from './budgets.js'
import {terminals} from './terminals.js'
import {terminalAsks} from './terminal-ask.js'
import {chooseMain,mainSeat} from './hermes.js'
import {modelItems} from './seat.js'
import {announce} from './notes.js'
import {closeProject,closeTakama} from './closing.js'
import {editProject} from './project-edit.js'
import {hisPlace} from './hotaru-model.js'
import {unreadCount} from './chat.js'
import {earlier,readEarlier} from './earlier.js'

// -- state and navigation -------------------------------------------------------------------------
const stage=$('#stage')
const brief=!firstToday((()=>{try{return localStorage}catch{}})())   // the page has opened before today
const sky=createCosmos($('#sky'),brief)
const pages=new Set(['group','comms','worlds','world','canvas','explore'])
const tabOf=(page,id)=>({group:'main',world:'worlds',canvas:id==='desk'?'main':'worlds'}[page]||page)
const tabs=new Map()
// Opens a conversation beside its canvas: Main's with `desk`, or a project's.
const talk=(world,options={})=>go('canvas',world,{...options,talk:true})
// Opens one of the list of conversations: Main, Main Group or a project.
const open=to=>to==='group'?go('group','desk'):talk(to)
const ctx={go,talk,open,start,contact,review,answer,astronaut:createAstronaut(),sky,refresh:state,
  person:id=>agentSettings(ctx,id),views:id=>agentViews(ctx,id),
  project:projects.bind(null,()=>ctx)}
let page, id='desk', controller, generation=0, busy=false
for(const [key,name,symbol] of [['main','Main','comms'],['worlds','Worlds','worlds'],['explore','Explore','explore']]){
  const tab=btn(name,()=>key==='main'?talk('desk'):go(key),symbol,'tab')
  tabs.set(key,tab)
  $('#nav').append(tab)
}
// A project's own top line, in place of the top bar: back out, its name, and the way to its board or to what it holds.
const within=(p,w)=>(p==='canvas'||p==='world')&&w!=='desk'
const inside=el('header','world-head'), named=el('h1'), planet=el('span','world-face'), called=el('span')
const has=btn('Overview and files',()=>go('world',id),'folder','pill glass')
const talks=btn('Conversation',()=>talk(id),'comms','pill glass')
named.append(planet,called)
// Writes the project's name and draws its planet beside it. The planet is made again only when it changes.
function nameIt(data){
  const w=data.worlds.find(x=>x.id===id), look=[w?.planet,w?.color].join()
  called.textContent=projectName(data,id)
  if(planet.dataset.look!==look){planet.dataset.look=look;planet.replaceChildren(planetImage(w))}
}
inside.append(btn('Back',()=>before?go(before,id,{back:true}):go(...outside),'back','pill glass'),named,has,talks)
// The last place outside a project, where Back returns; the side of the project he came from, if any;
// and what the place on screen was opened with.
let outside=['worlds','desk',{}], before=null, given={}
$('#brand').onclick=()=>go('home').catch(fail)
const inbox=action('Waiting for you','inbox',()=>review())
const menu=action('Menu','menu',settings)
$('#actions').append(inbox,menu)
// Angles for a planet's moons: the sides and the top, clear of its name.
const orbit=n=>{const step=n>1?Math.min(64,216/(n-1)):0;return Array.from({length:n},(_,i)=>n===1?-38:-90+(i-(n-1)/2)*step)}
const title=w=>projectName(ctx.state,w)
// Takes in a fresh state: the inbox, the line on Home, and Hotaru's unread mark on Explore.
function state(data){
  const notes=JSON.stringify(data.notes)
  if(notes!==JSON.stringify(ctx.state?.notes)) setTimeout(announce)
  ctx.state=data
  window.TAKAMA_MARKDOWN.setVault(data.vault)
  const count=data.needs.length+(data.reports_unread||0)
  inbox.classList.toggle('unread',count>0)
  const n=data.needs.length
  inbox.title=n?n+(n===1?' thing waits':' things wait')+' for you':'Waiting for you'
  if(inside.isConnected)nameIt(data)
  waitingNews(data)
  terminalAsks(data)
  homeLine(data)
  const {room}=hisPlace(data), said=unreadCount(room?.id,room)>0&&(document.hidden||!$('.moon',stage))
  for(const tab of [tabs.get('explore'),$('[data-side=playground]',stage)])tab?.classList.toggle('unread',said)
}
// The line under Main on Home: what waits, with the planets it comes from.
function homeLine(data){
  const b=$('.home-waiting',stage)
  if(!b)return
  const n=data.needs.length, from=[...new Set(data.needs.map(x=>x.world))].map(id=>data.worlds.find(w=>w.id===id)).filter(Boolean)
  b.hidden=!n
  const sig=n+from.map(w=>w.id).join()
  if(b.dataset.sig===sig)return
  b.dataset.sig=sig
  const planets=el('span','home-planets')
  planets.append(...from.slice(0,5).map(w=>planetImage(w)))
  b.replaceChildren(planets,el('span','',n===1?'One thing waits for you':n+' things wait for you'))
}
// -- moving between places ------------------------------------------------------------------------
// Opens a place. A press made while one is still opening is kept, and the last one wins.
let queued=null
async function go(next,world=id,options={}){
  if(busy){queued=[next,world,options];return}
  busy=true
  try{await move(next,world,options)}
  finally{
    busy=false
    const then=queued
    queued=null
    if(then&&JSON.stringify([then[0],then[1],then[2].thread,then[2].side])!==JSON.stringify([next,world,options.thread,options.side]))await go(...then)
  }
}
async function move(next,world,options){
  try{
    await controller?.flush?.()
    const data=await api.state()
    state(data)
    if(!data.worlds.some(w=>w.id===world))world='desk'
    if(next==='world' && world==='desk')next='worlds'
    // Hotaru's conversation opens on his moon
    const his=hisPlace(data)
    if((['comms','world'].includes(next)||next==='canvas'&&options.talk)&&(world===his.world||options.thread&&options.thread===his.room?.id)){
      next='explore'
      world='desk'
      options={pop:options.pop,replace:options.replace,side:'playground',talk:true,draft:options.draft}
    }
    // an older address for a conversation
    if(next==='comms'){
      next='canvas'
      options={...options,talk:true}
    }
    if(controller?.suspend) controller.suspend()
    else controller?.destroy?.()
    controller=null
    const turn=++generation
    if(page&&!within(page,id))outside=[page,id,{side:given.side,thread:given.thread,person:given.person}]
    before=!options.back&&within(next,world)&&within(page,id)&&id===world&&page!==next?page:null
    page=next
    id=world
    given=options
    const current=()=>generation===turn
    const scope={...ctx,stage,id,current,options,page,refresh:state,redraw:data=>controller?.refresh?.(data),get state(){return ctx.state}}
    sheet.close()
    stage.replaceChildren()
    if(brief&&document.body.classList.contains('opening'))document.body.classList.add('brief')
    document.body.dataset.page=page
    document.body.classList.toggle('in-project',within(page,id))
    if(within(page,id)){
      nameIt(data)
      has.hidden=page==='world'
      talks.hidden=page!=='world'
      if(!inside.isConnected)$('#mast').append(inside)
    }else inside.remove()
    const key=tabOf(page,id)
    document.title=(tabs.get(key)?.title?tabs.get(key).title+' · ':'')+'TAKAMA Aki'
    for(const [k,b] of tabs)b.setAttribute('aria-current',k===key?'page':'false')
    sky.set(page)
    wear(['world','canvas'].includes(page)&&id!=='desk'?id:null)
    if(!options.pop){
      const url=new URL(location.href)
      url.search=''
      if(page!=='home')url.searchParams.set('view',page)
      if(id!=='desk')url.searchParams.set('world',id)
      if(page==='explore'&&options.side)url.searchParams.set('side',options.side)
      if(options.side==='playground'&&options.bench)url.searchParams.set('bench','1')
      history[options.replace?'replaceState':'pushState']({page,id},'',url)
    }
    scope.astronaut.act({float:page==='home'})
    if(page==='home'){
      const main=btn('Main',()=>talk('desk'),null,'main-astronaut')
      main.setAttribute('aria-label','Talk to Main')
      main.prepend(scope.astronaut.element)
      stage.append(main)
      scope.astronaut.set()
      // a passing pointer nudges him
      let was=null
      main.onpointermove=e=>{if(was)scope.astronaut.act({push:[(e.clientX-was[0])/260,-(e.clientY-was[1])/260]});was=[e.clientX,e.clientY]}
      main.onpointerleave=()=>{was=null}
      const wait=btn('',()=>go('group','desk'),null,'home-waiting')
      wait.hidden=true
      stage.append(wait)
      homeLine(data)
    }else if(page==='worlds'||page==='explore') controller=await gallery(scope)
    else if(page==='world') controller=await library(scope)
    // a host without Group answers 404
    else if(page==='group')try{controller=await group(scope)}catch(err){
      if(err.status!==404)throw err
      return move('canvas','desk',{...options,talk:true,replace:true})
    }
    else if(page==='canvas'){
      controller=await workspace(scope)
      if(options.thread&&current()&&earlier(data,options.thread))readEarlier(ctx,options.thread)
    }
    requestAnimationFrame(()=>requestAnimationFrame(()=>{if(current()) settle()}))
  }catch(err){
    if(stage.childElementCount===0){
      const panel=el('div','center glass pane')
      panel.append(el('h2','','TAKAMA Aki can’t open this'),label(err.message),
        btn('Retry',()=>go(next,world,options)))
      stage.append(panel)
    }
    throw err
  }
}
// Where the dust lands: the windows this place just opened.
function settle(){
  const found=[...stage.querySelectorAll('.glass,.discovery,.composer>.line:last-child,.gallery-tools .field,.tb-glass,.tb-item,.face')]
    .filter(n=>!n.hidden&&!n.matches('.stage-area .tb-glass'))
  sky.settle([...found,within(page,id)?inside:$('#nav')].filter(Boolean).map(n=>{
    const b=n.getBoundingClientRect()
    return {x:b.left,y:b.top,w:b.width,h:b.height}
  }).filter(b=>b.w<innerWidth*.8).slice(0,12))
}
// Opens the place the address names.
function route(pop=false){
  const params=new URLSearchParams(location.search)
  const v=params.get('view')
  go(pages.has(v)?v:'home',params.get('world')||'desk',{
    pop,replace:true,side:params.get('side'),bench:params.get('bench')==='1'
  }).catch(fail)
}
window.addEventListener('popstate',()=>route(true))
route()
setTimeout(()=>document.body.classList.remove('opening','brief'),brief?1500:4200)
let polling=false, over=false
setInterval(async()=>{
  if(document.hidden||busy||polling||over||!ctx.state)return
  polling=true
  const turn=generation
  try{
    const data=await api.state()
    if(turn!==generation||busy)return
    state(data)
    $('#brand').classList.remove('offline')
    await controller?.refresh?.(data)
  }catch{ $('#brand').classList.add('offline') }
  finally{polling=false}
},3400)

// The menu.
function settings(){
  const inner=modal('TAKAMA Aki','menu')
  const item=(name,fn,symbol)=>btn(name,fn,symbol,'list-item')
  inner.append(item('Open a project',()=>ctx.project(),'folder'),item('Waiting for you',()=>review(),'inbox'),
    item('Canvas history',boardHistory,'history'),item(mainSeat(ctx.state)?'Switch Main':'Start Main',()=>start('desk'),'comms'),
    item('Terminals',()=>terminals(),'panel'),item('Usage',budgets,'takes'),item('Brands',brands,'explore'),
    item('Close TAKAMA',()=>closeTakama(ctx,{before:()=>controller?.flush?.(),after:()=>{over=true}}),'close'))
}

// The history of the board that is open, of this project's board, or of the one the owner picks.
async function boardHistory(){
  if(controller?.history) return controller.history()
  if(id!=='desk'||!ctx.state.worlds.length) return go('canvas',id,{history:true})
  const box=modal('Canvas history')
  for(const w of [{id:'desk',name:'Main'},...ctx.state.worlds])
    box.append(btn(w.name,()=>go('canvas',w.id,{history:true}),'history','list-item'))
}

// -- Worlds and Explore ---------------------------------------------------------------------------
let worldsSeen=null
// Worlds as planets, or Explore with its sides.
async function gallery(scope){
  const explore=page==='explore'
  const reveal=explore?null:scope.options.reveal
  let data=explore?await api.space('desk'):null
  const wrap=el('section','gallery'), grid=el('div','spheres')
  const exploreSides=[['commons','Open Studio'],['playground','Playground'],['inspiration','Inspiration'],
    ['found','Discoveries']]
  let side=explore?(exploreSides.find(([key])=>key===scope.options.side)?.[0]||'commons'):'worlds', status='open'
  const filter=input('Find a world')
  filter.type='search'
  const statuses=select([['open','New'],['kept','Kept'],['dismissed','Set aside']],status,v=>{status=v;draw()},'Show')
  const tools=row(filter,explore?statuses:
    btn('Open project',()=>ctx.project(),'plus'))
  tools.classList.add('gallery-tools')
  wrap.append(grid)
  stage.append(wrap,tools)
  const sides=el('div','tabs line')
  if(explore){
    for(const [key,name] of exploreSides) sides.append(tabFor(key,name))
    stage.append(sides)
  }
  function tabFor(key,name){
      const tab=btn(name,()=>{
        if(side===key)return
        side=key
        const url=new URL(location.href)
        url.searchParams.set('side',side)
        url.searchParams.delete('bench')
        history.replaceState(history.state,'',url)
        given={...given,side}
        sig=signature(ctx.state)
        draw()
      },null,'tab')
      tab.dataset.side=key
      tab.setAttribute('aria-pressed',String(key===side))
      return tab
  }
  // what can be pressed, and the grid's places
  const targets=new Set(), cells=[]
  let raf, collection=null
  // Sets the planets in even rows that bend around whoever looks; a shorter last row sits in the middle.
  function layout(again=false,measureOnly=false){
    raf=0
    if(!scope.current())return
    const tile=innerWidth<640?148:cells.length<4?310:cells.length<9?250:206
    const cols=Math.max(1,Math.floor(grid.clientWidth/tile))
    grid.style.setProperty('--tile',tile+'px')
    const most=Math.min(5,cols), rows=Math.max(1,Math.ceil(cells.length/most)), width=Math.max(1,Math.ceil(cells.length/rows))
    const over=cells.length%width, last=cells.length-over
    grid.style.setProperty('--cols',width*2)
    const halves=cells.map(cell=>cell.firstChild.children[1].offsetWidth/2)
    let i=0
    for(const item of cells){
      const shift=over&&i>=last?(width-over)/2:0
      item.style.gridColumnStart=over&&i===last?String(width-over+1):''
      item.style.setProperty('--half',halves[i]+'px')
      const distance=(i++%width+shift-(width-1)/2)/Math.max(1,(width-1)/2)
      item.style.transform=`translateY(${distance**2*16}px) scale(${.92+distance**2*.16})`
    }
    if(!measureOnly)sky.set(scope.page,[],again===true)
    joined?.draw()
  }
  const joined=explore?null:worldTies(wrap,{targets,title,open:piece=>go('explore','desk',{side:'commons',piece}),sync})
  function sync(){if(!raf)raf=requestAnimationFrame(()=>layout())}
  function draw(){
    targets.clear()
    cells.length=0
    grid.replaceChildren()
    for(const tab of sides.children) tab.setAttribute('aria-pressed',String(tab.dataset.side===side))
    collection?.destroy()
    collection=null
    tools.hidden=side==='inspiration'||side==='playground'||side==='commons'
    if(tools.hidden){
      collection=side==='commons'?commonsSpace(wrap,{scope}):side==='playground'?playgroundSpace(wrap,{scope}):inspiration(wrap,{scope})
      sync()
      return
    }
    if(explore){
      discoveries(wrap,{scope,data,go,contact,status,title})
      sync()
      return
    }
    if(grid.parentElement!==wrap) wrap.replaceChildren(grid)
    const his=hisPlace(ctx.state).world, list=ctx.state.worlds.filter(w=>w.id!==his), wanted=filter.value.toLowerCase()
    const looking=filter.value.trim(), homes=new Map(), ids=new Set(list.map(e=>e.id))
    const inside=entry=>!looking&&entry.parent&&entry.parent!==entry.id&&ids.has(entry.parent)
    for(const entry of list){
      if(!entry.name.toLowerCase().includes(wanted))continue
      const item=btn(entry.name,()=>{
        worldsSeen={id:entry.id,top:wrap.scrollTop}
        return go('world',entry.id)
      },null,'planet')
      item.dataset.id=entry.id
      if(entry.id===reveal){
        item.classList.add('revealed-world')
        item.setAttribute('aria-description','Project ready. Click to enter.')
      }
      item.prepend(el('div','orb'))
      item.firstChild.append(planetImage(entry))
      item.append(el('small','',entry.state==='needs'?'Waiting for you':entry.state==='running'?'In progress':''))
      item.classList.toggle('needs',entry.state==='needs')
      const seed=hash(entry.id)
      targets.add(item)
      item.onpointerenter=item.onpointerleave=item.onfocus=item.onblur=sync
      item.style.setProperty('--wait',-(seed%70)/10+'s')
      item.classList.toggle('working',entry.state==='running')
      homes.set(entry.id,item)
    }
    // Editing and closing a project, beside its name.
    const toolsOf=(entry,cls)=>{
      const its=el('div',cls)
      its.append(action('Edit '+entry.name,'edit',()=>editProject(scope,entry.id,()=>{
        sig=signature(ctx.state)
        draw()
        grid.querySelector('[data-id="'+CSS.escape(entry.id)+'"]')?.focus({preventScroll:true})
      })),
        action('Close '+entry.name,'close',()=>closeProject(scope,entry.id)))
      return its
    }
    // A planet, with the projects inside it as its moons.
    const system=(entry,item)=>{
      const cell=el('div','system'), moons=list.filter(e=>homes.has(e.id)&&inside(e)&&top(e)===entry.id)
      cell.append(item)
      cell.classList.toggle('mooned',moons.length>0)
      const angles=orbit(moons.length)
      moons.forEach((m,i)=>{
        const moon=homes.get(m.id), at=angles[i]
        moon.classList.add('satellite')
        moon.classList.toggle('high',at<-45&&at>-135)
        const its=toolsOf(m,'system-tools of-moon')
        for(const node of [moon,its])node.style.setProperty('--at',at+'deg')
        cell.append(moon,its)
      })
      cell.append(toolsOf(entry,'system-tools'))
      grid.append(cell)
      cells.push(cell)
    }
    const byId=new Map(list.map(e=>[e.id,e]))
    const top=e=>{let at=e;for(let n=0;n<8&&inside(at);n++)at=byId.get(at.parent);return at.id}
    for(const entry of list)if(homes.has(entry.id)&&(!inside(entry)||top(entry)===entry.id))system(entry,homes.get(entry.id))
    if(!targets.size){
      const empty=el('div','empty')
      empty.append(el('h2','',list.length?'No matches':'Your worlds'))
      if(list.length)empty.append(btn('Clear search',()=>{filter.value='';draw()}))
      else empty.append(btn('Open your first project',()=>ctx.project(),'plus'))
      grid.append(empty)
    }
    sync()
  }
  filter.oninput=draw
  wrap.onscroll=sync
  const seen=explore?null:worldsSeen
  window.addEventListener('resize',sync)
  draw()
  if(reveal){
    // lay out before scrolling to a new world
    layout(false,true)
    for(const item of targets.keys()) if(item.dataset.id===reveal){
      item.scrollIntoView({block:'center',behavior:'instant'})
      item.focus({preventScroll:true})
      worldsSeen={id:reveal,top:wrap.scrollTop}
    }
    layout(true)
  }else if(seen){
    wrap.scrollTop=seen.top
    for(const item of targets.keys()) if(item.dataset.id===seen.id) item.focus({preventScroll:true})
  }
  const signature=s=>JSON.stringify(side==='playground'||side==='commons'?null:
    side==='inspiration'?s.agents.map(a=>[a.id,a.name,a.provider,a.world,a.state==='stopped']):explore?[data.experiments,data.explorers]:
      s.worlds.map(w=>[w.id,w.name,w.state,w.planet,w.color,w.parent]))
  let sig=signature(ctx.state)
  return {
    async refresh(state){
      if(explore)data=await api.space('desk')
      if(!scope.current())return
      if(side==='playground'||side==='commons')return collection?.refresh()
      collection?.refresh(data.practice_revisions||{})
      const next=signature(state)
      if(sig!==next && !wrap.contains(document.activeElement)){sig=next;grid.classList.add('settled');draw()}
    },
    destroy(){joined?.destroy();collection?.destroy();cancelAnimationFrame(raf);window.removeEventListener('resize',sync)}
  }
}

// -- people and what waits ------------------------------------------------------------------------
// Opens the conversation an agent answers in: Main's own, or its project's with the PM. Starts Main when there is none.
async function contact(a,draft=''){
  if(!a)return start('desk')
  await talk(a.role==='main'?'desk':a.world||'desk',{draft})
}
// Requests a lead for a project, or chooses Main.
async function start(world,brand){
  if(world==='desk')return chooseMain(ctx,brands,brand)
  const box=modal('Request a project lead')
  const providers=(await api.providers()).providers.filter(p=>!p.roles||p.roles.includes('pm'))
  if(!providers.length){box.append(label('Connect a brand first.'),btn('Brands',brands));return}
  const list=el('div','stack')
  const provider=select(providers.map(p=>[p.id,p.label]),null,draw,'Provider')
  box.append(provider,list)
  function draw(){
    const p=providers.find(p=>p.id===provider.value)
    const model=select([['','Default model'],...modelItems(p)],p.default_model,()=>{},'Model')
    list.replaceChildren(model,label('Review folders and permissions under Waiting for you before launch.'),
      btn('Request lead',async()=>{
        const res=await api.askLead(world,p.id,model.value);state(res.state);await review(x=>x.kind==='launch'&&x.world===world)
      },'next','pill primary'))
  }
  draw()
}

// What agents left open with each other. It waits here without lighting the inbox.
async function between(s){
  const {items}=await api.explore({waiting:true}).catch(()=>({items:[]}))
  const says={suggests:'suggests a line',doubts:'questions “',differs:'differs on “',commons:'differs on “'}
  return items.map(i=>{
    const b=btn(i.text,
      ()=>i.kind==='differs'?go('canvas',i.world,{board:i.board,focus:[i.id]}):i.kind==='commons'?go('explore','desk',{side:'commons',piece:i.id}):
        i.kind==='asked'?talk(i.world,{thread:i.thread}):i.world==='desk'?openAgreed('desk','Main'):
          go('world',i.world,{show:'agreed'}),null,'list-item between')
    const orb=el('i','orb-dot')
    orb.style.setProperty('--who',safeColor(s.agents.find(a=>a.id===i.agent)?.color,'#c8d0dc'))
    b.prepend(orb)
    b.append(label([i.name+' '+(i.kind==='suggests'?says.suggests:i.kind==='asked'?'asked '+i.about:i.about?says[i.kind]+i.about+'”':'sees it differently'),
      title(i.world)].join(' · ')))
    return b
  })
}
// Where the owner answers what waits. `focus` picks which one is shown first.
function review(focus){return waiting(ctx,{between,focus})}
function answer(n){return review(x=>x.key===keyOf(n))}
