// The panel beside Main's conversation: Main's face, and three tabs for what the projects are doing, their files and Main's canvas.
import {api,el,btn,label,row,basename,when,fail,projectName} from './surface.js'
import {activity} from './activity-model.js'
import {planetImage,mainFace} from './planets.js'
import {threadsOf} from './thread-list.js'

const TABS=[['activity','Activity'],['files','Files'],['canvas','Canvas']]
const EVERY=8000   // ms between two looks at the projects' plans
const MOST=5       // rows of a list before the rest folds

// `files` and `tools` are what the canvas screen gives it to hold: the list of files, and the line of controls above the board.
// `open(path)` opens a file; `changed()` says the canvas came into sight or left it.
export function mainPanel(stage,{scope,files,tools,board,open,changed}){
  const root=el('aside','main-side'), head=el('header','main-head'), who=btn('About Main',()=>scope.person(scope.state.main),null,'main-who')
  const list=el('section','jobs'), pick=el('div','main-tabs'), tabs=new Map(), full=new Set(), plans=new Map()
  let tab='activity', opened='', drawn='', face='', looked=0
  root.setAttribute('aria-label','Main')
  pick.setAttribute('role','tablist')
  for(const [id,name] of TABS){
    const b=btn(name,()=>show(id),null,'tab')
    b.setAttribute('role','tab')
    tabs.set(id,b)
    pick.append(b)
  }
  head.append(who,el('h1','','Main'),pick,tools)
  root.append(head,list,files)
  stage.append(root)

  // -- what the projects are doing ----------------------------------------------------------------
  const worlds=()=>threadsOf(scope.state).filter(w=>!['group','desk'].includes(w.id))
  // Reads each project's plan. One that cannot be read keeps what it showed.
  async function look(){
    if(Date.now()-looked<EVERY)return
    looked=Date.now()
    await Promise.all(worlds().map(w=>api.plan(w.id).then(({result})=>plans.set(w.id,result),()=>{})))
  }
  // One row: the project's planet, what it is about and its latest news. Pressed, it shows all its words and where to go.
  function job(x,kind){
    const on=opened===x.key, box=el('div','job '+kind+(on?' open':'')), project=projectName(scope.state,x.world)
    const b=btn(x.title,()=>{opened=on?'':x.key;draw()},null,'job-line')
    b.prepend(x.world==='desk'?mainFace(scope.state):planetImage(scope.state.worlds.find(w=>w.id===x.world)))
    b.append(el('small','',x.news))
    b.title=project+' · '+x.title
    b.dataset.job=x.key
    b.setAttribute('aria-expanded',String(on))
    box.append(b)
    if(on){
      const at=when(x.at), more=el('div','job-more')
      if(at)more.append(label(at))
      more.append(row(...[x.need&&btn('Answer',()=>scope.answer(x.need),null,'pill primary'),
        x.file&&btn(basename(x.file),()=>open(x.file),'file'),
        x.world!=='desk'&&btn('Open '+project,()=>scope.talk(x.world))].filter(Boolean)))
      box.append(more)
    }
    return box
  }
  function group(name,kind,rows){
    if(!rows.length)return []
    const shown=kind==='waits'||full.has(kind)?rows:rows.slice(0,MOST)
    return [el('h2','',name),...shown.map(x=>job(x,kind)),
      ...(shown.length<rows.length?[btn('All '+rows.length,()=>{full.add(kind);draw()},null,'jobs-more')]:[])]
  }
  function draw(){
    const {waits,going,left,done}=activity(scope.state,worlds(),plans)
    const now=JSON.stringify([waits,going,left,done,opened,[...full],scope.state.worlds.map(w=>[w.id,w.name,w.planet,w.color])])
    if(now===drawn)return
    drawn=now
    const held=list.contains(document.activeElement)?document.activeElement.dataset.job:null, at=list.scrollTop
    const rows=[...group('Waiting for you','waits',waits),...group('In progress','going',going),...group('Left open','left',left),...group('Completed','done',done)]
    list.replaceChildren(...rows.length?rows:[el('p','muted','What your projects are working on shows here.')])
    list.scrollTop=at
    if(held)list.querySelector(`[data-job="${CSS.escape(held)}"]`)?.focus({preventScroll:true})
  }
  function dress(){
    const next=mainFace(scope.state)
    who.disabled=!scope.state.main
    if(next.src===face)return
    face=next.src
    who.replaceChildren(next)
  }

  // -- the tabs -----------------------------------------------------------------------------------
  function show(next){
    tab=next
    for(const [id,b] of tabs)b.setAttribute('aria-selected',String(id===tab))
    if(tab==='canvas')tabs.get('canvas').classList.remove('unread')
    list.hidden=tab!=='activity'
    files.hidden=tab!=='files'
    tools.hidden=tab!=='canvas'
    board.inert=tab!=='canvas'
    place()
    changed()
  }
  function place(){
    stage.classList.add('with-main')
    stage.classList.toggle('on-canvas',tab==='canvas')
  }
  async function refresh(){
    dress()
    draw()
    await look()
    if(scope.current())draw()
  }
  show('activity')
  refresh().catch(fail)
  return {
    show,place,refresh,
    get canvas(){return tab==='canvas'},
    // Marks the canvas when an agent changed it out of sight.
    news(){tabs.get('canvas').classList.toggle('unread',tab!=='canvas')},
    leave(){stage.classList.remove('with-main','on-canvas')}
  }
}
