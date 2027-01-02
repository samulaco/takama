// The files beside a canvas, grouped by kind. A click shows one; any can be dragged or placed on the canvas.
import {api,$,el,btn,action,row,grow,label,input,basename,when,fail} from './surface.js'
import {preview,thumbnail,draggable,kindOf} from './files.js'

const KINDS=[['image','Images','image'],['video','Videos','film'],['pdf','PDFs','file'],['markdown','Writing','edit'],['html','Web pages','worlds'],
  ['audio','Sound','sound'],['model','3D','cube'],['other','Other','folder']]
const groupOf=path=>{const k=kindOf(path);return /\.docx$/i.test(path)||k==='text'?'markdown':KINDS.some(([id])=>id===k)?k:'other'}
const OPEN='takama.space.shelf'
const FIRST=24

export function shelf(world,{scope,place,open}){
  const box=el('div','shelf'), find=input('Find a file'), list=el('div','rail-list shelf-list')
  find.type='search'
  box.append(find,list)
  let items=[], peeked, loaded=false
  const closed=new Set((()=>{try{return JSON.parse(localStorage.getItem(OPEN))||[]}catch{return []}})())
  const full=new Set()

  // A floating look at one file, beside the list.
  function peek(f){
    peeked?.remove()
    const win=el('section','glass peek'), body=el('div','peek-body')
    win.setAttribute('aria-label',basename(f.path))
    const name=draggable(el('b','',basename(f.path)),f.path)
    const close=()=>{win.remove();document.removeEventListener('keydown',away,true);if(peeked===win) peeked=null}
    const away=e=>{
      if(!win.isConnected) document.removeEventListener('keydown',away,true)
      else if(e.key==='Escape'&&!document.querySelector('dialog[open]')){e.stopPropagation();close()}
    }
    const put=btn('Place on canvas',()=>{place(f.path);close()},'plus','pill primary')
    win.append(row(name,grow(),action('Close','close',close)),body,
      row(label([f.world||'',f.by?'By '+f.by:'',when(f.modified)].filter(Boolean).join(' · ')),grow(),btn('Open',()=>{close();open(f.path)},'expand'),put))
    document.addEventListener('keydown',away,true)
    scope.stage.append(win)
    peeked=win
    const kind=kindOf(f.path)
    if(kind==='image'||kind==='video') body.classList.add('picture')
    preview(body,f.path,{open}).then(()=>{
      const pic=$('img',body)
      if(pic) draggable(pic,f.path)
    },err=>body.replaceChildren(el('p','empty-file',err.message)))
    put.focus({preventScroll:true})
  }
  function tile(f,kind){
    const b=btn(basename(f.path),()=>peek(f),null,kind==='image'?'shelf-pic':'leaf')
    b.title=(f.world?f.world+' · ':'')+basename(f.path)
    if(f.world&&kind!=='image') b.append(el('small','shelf-world',f.world))
    if(kind==='image') b.prepend(thumbnail(f.path))
    return draggable(b,f.path)
  }
  function draw(){
    const words=find.value.trim().toLowerCase(), by=new Map(KINDS.map(([id])=>[id,[]]))
    for(const f of items) if(!words||f.path.toLowerCase().includes(words)) by.get(groupOf(f.path)).push(f)
    const parts=[]
    for(const [id,name,symbol] of KINDS){
      const found=by.get(id)
      if(!found.length) continue
      const on=words||!closed.has(id), part=el('section','shelf-kind')
      const head=btn(name,()=>{
        closed.has(id)?closed.delete(id):closed.add(id)
        try{localStorage.setItem(OPEN,JSON.stringify([...closed]))}catch{}
        draw()
      },symbol,'shelf-head')
      head.append(el('small','',found.length))
      head.setAttribute('aria-expanded',String(Boolean(on)))
      part.append(head)
      if(on){
        const shown=full.has(id)||words?found:found.slice(0,id==='image'?12:FIRST), inside=el('div',id==='image'?'shelf-pics':'shelf-rows')
        inside.append(...shown.map(f=>tile(f,id)))
        part.append(inside)
        if(shown.length<found.length) part.append(btn('All '+found.length,()=>{full.add(id);draw()},null,'shelf-more'))
      }
      parts.push(part)
    }
    if(!parts.length) parts.push(el('p','empty-file',
      items.length?'No file with that name.':world==='desk'?'No project files yet. Open a project in Worlds.':'No files yet. Drop some on the canvas.'))
    list.replaceChildren(...parts)
  }
  find.oninput=draw
  // For Main: the files of every open project, newest first, each marked with its project.
  async function everyWorld(){
    const worlds=(scope.state?.worlds||[]).filter(w=>w.id!=='desk'&&!w.closed)
    const walls=await Promise.all(worlds.map(w=>api.wall(w.id,120).then(r=>r.items.map(f=>({...f,world:w.name})),()=>[])))
    return walls.flat().sort((a,b)=>String(b.modified||'').localeCompare(String(a.modified||'')))
  }
  async function load(){
    const next=world==='desk'?await everyWorld():(await api.wall(world,400)).items
    if(!scope.current()||loaded&&JSON.stringify(next)===JSON.stringify(items)) return
    loaded=true
    items=next
    draw()
  }
  list.append(label('Looking…'))
  load().catch(err=>{
    if(scope.current()&&!loaded) list.replaceChildren(label('Couldn’t load files.'),btn('Retry',load))
    fail(err)
  })
  box.refresh=load
  return box
}
