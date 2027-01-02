// Inside a world: the project's own files, as Artifacts, References and the whole folder.
import {api,el,btn,row,label,grow,input,modal,select,toast,fail,basename,when,icon,sheet} from './surface.js'
import {kindOf,thumbnail,openFile,address,draggable,mediaHelper} from './files.js'
import {room as curved} from './room.js'
import {ORDERS,arrange,groups,folderOf} from './wall-order.js'
import {overview} from './overview.js'
import {closeProject} from './closing.js'
import {goToNote,notesList} from './notes-list.js'

const TABS=[['overview','Overview'],['artifacts','Artifacts'],['references','References'],['files','Files'],['notes','Notes']]

const WALL=1200, ORDER='aki-wall-order'
const kept=()=>{try{const o=localStorage.getItem(ORDER);return ORDERS.some(([key])=>key===o)?o:'newest'}catch{return 'newest'}}

// Where the owner was in each world: the tab, the film, the floor and how far each floor is turned.
const visited=new Map()

export async function library(scope){
  const {stage,id:world}=scope
  const [project,wall]=await Promise.all([api.project(world),api.wall(world,WALL)])
  if(!scope.current()) return
  const place=path=>scope.go('canvas',world,{place:path})
  const tabs=el('div','line tabs'), wrap=el('div','walls'), note=el('p','muted wall-note')
  const picker=el('input')
  picker.type='file'
  picker.multiple=true
  picker.hidden=true
  picker.onchange=()=>add([...picker.files]).catch(fail)
  const tools=row(btn('Add files',()=>picker.click(),'upload'),picker)
  const scout=btn('Shortlist folder',()=>mediaHelper(at,'folder'),'search')
  scout.hidden=true
  tools.append(scout,btn('Close project',()=>closeProject(scope,world,()=>scope.go('worlds')),'close'))
  tools.classList.add('gallery-tools')
  // what to show, and in which order
  const films=el('div','line wall-groups'), orders=el('div','wall-orders')
  films.setAttribute('role','group');films.setAttribute('aria-label','Part of the project')
  orders.setAttribute('role','group');orders.setAttribute('aria-label','Order')
  stage.append(tabs,wrap,tools,note,films,orders)
  const before=visited.get(world)||{}
  let shown=scope.options?.show||null, front=null, tab=scope.options?.show?'overview':before.tab||'overview', at=project.folder, items=wall.items,
    total=wall.total, partial=wall.partial, turn=0, hall, film=before.film||'', order=kept()

  async function add(files){
    for(const file of files){
      await api.upload(world,file)
      toast('Added '+file.name+' to References')
    }
    take(await api.wall(world,WALL))
    if(scope.current()) await choose('references')
  }
  wrap.addEventListener('dragover',e=>{if(e.dataTransfer.types.includes('Files')) e.preventDefault()})
  wrap.addEventListener('drop',e=>{
    if(!e.dataTransfer.files.length) return
    e.preventDefault()
    add([...e.dataTransfer.files]).catch(fail)
  })

  // How many notes an agent answered.
  const answered=el('small','count')
  function count(){
    const n=scope.state.notes?.[world]?.answered||0
    answered.textContent=n||''
    answered.hidden=!n
  }
  const many=n=>n.toLocaleString()
  // Says when the wall holds less than the project has.
  function say(){
    const more=total>items.length
    note.textContent=['files','overview','notes'].includes(tab)?'':more?`Showing ${many(items.length)} of ${many(total)}`:
      partial?`Showing ${many(items.length)} · this project is too big to list in full`:''
    note.hidden=!note.textContent
  }
  function take(wall){items=wall.items;total=wall.total??items.length;partial=Boolean(wall.partial)}
  // Whether two walls would show the same tiles.
  const same=(a,b)=>a.length===b.length&&a.every((f,i)=>{
    const g=b[i]
    return f.path===g.path&&f.modified===g.modified&&f.versions===g.versions&&f.source===g.source&&f.by===g.by&&f.name===g.name&&
      f.take?.status===g.take?.status&&f.take?.label===g.take?.label
  })

  const isMedia=f=>!f.dir&&['image','video'].includes(kindOf(f.path))
  function fileRow(f){
    const item=btn(f.name||basename(f.path),()=>f.dir?enter(f.path):openFile(f.path,{place}),f.dir?'folder':'file','world-file')
    item.title=f.path
    item.dataset.path=f.path
    if(!f.dir) draggable(item,f.path)
    return item
  }
  function tile(f){
    const item=btn(f.name||basename(f.path),()=>f.dir?enter(f.path):openFile(f.path,{place}),null,'hung')
    item.title=basename(f.path)
    item.dataset.path=f.path
    const orb=el('div','face'), kind=f.dir?'folder':kindOf(f.path)
    item.show=()=>{
      if(kind==='image') orb.append(thumbnail(f.path))
      else if(kind==='video'){
        const still=el('video','thumb')
        still.muted=true
        still.preload='metadata'
        address(f.path).then(url=>{still.src=url+'#t=0.5'},()=>still.remove())
        orb.append(still)
      }else orb.append(icon(f.dir?'folder':'file',30))
    }
    item.prepend(orb)
    item.append(el('small','',f.dir?'Folder':[f.versions>1?f.versions+' versions':'',when(f.modified)].filter(Boolean).join(' · ')))
    return item
  }
  function fill(list,none,from){
    const focused=wrap.contains(document.activeElement)?document.activeElement.dataset.path:null
    hall?.destroy()
    const every=[], files=[]
    for(const f of list)(isMedia(f)?every:files).push(f)
    const choices=tab==='artifacts'?groups(every,project.folder):[]
    if(!choices.some(g=>g.key===film)) film=''
    const media=film?every.filter(f=>folderOf(f.path,project.folder)===film):every
    const pick=(b,on)=>{b.setAttribute('aria-pressed',String(on));return b}
    films.hidden=!choices.length
    films.replaceChildren(...(choices.length?[{key:'',label:'All',count:every.length},...choices]:[]).map(g=>{
      const b=pick(btn(g.label,()=>{film=g.key;fill(list,none)},null,'wall-group'),g.key===film)
      b.append(el('small','',String(g.count)))
      if(g.folder&&g.folder!==g.label)b.title=g.folder
      return b
    }))
    orders.hidden=media.length<4||tab==='files'
    orders.replaceChildren(...ORDERS.map(([key,name])=>pick(btn(name,()=>{
      order=key
      try{localStorage.setItem(ORDER,key)}catch{}
      fill(list,none)
    },null,'wall-order'),key===order)))
    stage.classList.toggle('with-groups',choices.length>0)
    const tiles=new Map(media.map(f=>[f,tile(f)]))
    hall=media.length?curved([...tiles.values()],{label:project.name+' pictures and video',at:from,
      floors:()=>arrange(media,tab==='files'?'newest':order,Date.now(),{root:project.folder,kind:kindOf})
        .map(g=>({label:g.label,items:g.items.map(f=>tiles.get(f))}))}):null
    const contents=el('div','world-contents')
    if(hall) contents.append(hall.box)
    if(files.length){
      const group=el('section','world-files glass'), heading=el('h2','','Files and folders'), rows=el('div','world-file-list')
      group.setAttribute('aria-label','Files and folders')
      rows.append(...files.map(fileRow))
      rows.onkeydown=e=>{
        const entries=[...rows.children], i=entries.indexOf(document.activeElement)
        if(i<0) return
        const next=e.key==='Home'?0:e.key==='End'?entries.length-1:e.key==='ArrowDown'?i+1:e.key==='ArrowUp'?i-1:null
        if(next===null) return
        e.preventDefault()
        entries[Math.max(0,Math.min(entries.length-1,next))].focus()
      }
      group.append(heading,rows)
      contents.append(group)
    }
    contents.classList.toggle('has-files',files.length>0)
    contents.classList.toggle('has-media',media.length>0)
    wrap.replaceChildren(list.length?contents:el('p','empty',none))
    if(focused) [...wrap.querySelectorAll('[data-path]')].find(item=>item.dataset.path===focused)?.focus({preventScroll:true})
  }
  async function enter(path){
    const mine=++turn
    const {entries}=await api.files(path)
    if(mine!==turn||!scope.current()) return
    const hadFocus=wrap.contains(document.activeElement)
    at=path
    scout.hidden=entries.filter(f=>!f.dir&&/\.(png|jpe?g|webp|tiff?|bmp)$/i.test(f.path)).length<=12
    const up=at===project.folder?[]:[{name:'Up one folder',path:at.slice(0,at.lastIndexOf('/')),dir:true}]
    fill([...up,...entries.filter(f=>!(f.dir&&f.name==='TAKAMA'))],'This folder is empty')
    if(hadFocus) wrap.querySelector('button')?.focus({preventScroll:true})
  }
  async function choose(next,from){
    tab=next
    scout.hidden=true
    turn++
    front?.destroy()
    front=null
    stage.classList.toggle('on-overview',tab==='overview'||tab==='notes')
    say()
    for(const b of tabs.children) b.setAttribute('aria-pressed',String(b.dataset.tab===tab))
    if(tab==='overview'||tab==='notes'){
      films.hidden=orders.hidden=true
      stage.classList.remove('with-groups')
      hall?.destroy()
      hall=null
    }
    if(tab==='notes'){
      const page=el('div','world-notes')
      wrap.replaceChildren(page)
      front=notesList(page,world,note=>goToNote(scope,world,note,place))
      return
    }
    if(tab==='overview'){
      front=overview(wrap,{scope,project,files:()=>items.filter(f=>f.source!=='reference'),place,show:shown})
      shown=null
      return
    }
    if(tab==='files') return enter(project.folder)
    const refs=tab==='references'
    fill(items.filter(f=>(f.source==='reference')===refs),refs?'Drop references here to add them':'Nothing made yet',from)
  }
  for(const [key,title] of TABS){
    const b=btn(title,()=>choose(key),null,'tab')
    b.dataset.tab=key
    if(key==='notes') b.append(answered)
    tabs.append(b)
  }
  count()
  await choose(tab,before.at)
  return {
    async refresh(){
      count()
      if(tab==='files'||tab==='notes') return
      const next=await api.wall(world,WALL)
      if(tab==='overview'){if(scope.current()){take(next);front?.refresh()}return}
      if(!scope.current()||wrap.contains(document.activeElement)) return
      if(same(items,next.items)&&(next.total??next.items.length)===total&&Boolean(next.partial)===partial) return
      take(next)
      await choose(tab,hall?.at)
    },
    destroy(){
      front?.destroy()
      stage.classList.remove('on-overview')
      stage.classList.remove('with-groups')
      visited.set(world,{tab,film,at:hall?.at})
      hall?.destroy()
    }
  }
}

// Open a project: one that already has a folder, or a new one.
export async function projects(context){
  const box=modal('Open a project')
  const [{projects:found},{templates}]=await Promise.all([api.projects(),api.templates()])
  const list=el('div','stack choices'), filter=input('Find a project')
  filter.type='search'
  const enter=world=>{sheet.close();return context().go('worlds',world,{reveal:world})}
  const landed=res=>enter(res.result.id||res.result.world)
  function draw(){
    const words=filter.value.toLowerCase()
    list.replaceChildren(...found.filter(p=>p.name.toLowerCase().includes(words)).map(p=>{
      const item=btn(p.name,async()=>p.world?enter(p.world):landed(await api.addWorld(p.folder)),'folder','list-item')
      item.append(label(p.world?'Open':p.folder))
      return item
    }))
    if(!list.childElementCount) list.append(label('No project with that name.'))
  }
  filter.oninput=draw
  draw()
  const name=input('New project name'), kind=select([['','Any kind'],...templates.map(t=>[t.id,t.label])],'',()=>{},'Kind of project')
  box.append(filter,list,el('h3','','New project'),row(name,kind),row(grow(),btn('Create',async()=>{
    if(!name.value.trim()){name.focus();return}
    return landed(await api.createProject(name.value.trim(),null,kind.value||null))
  },'plus','pill primary')))
  filter.focus()
}
