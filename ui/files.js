// Project files in the studio: previews on the board, the open file, and saving an edit as a new version.
import {$,api,el,btn,row,label,grow,modal,sheet,select,toast,input,basename,when} from './surface.js'
import {redline} from './redline.js'
import {markUp,unsaved} from './marks.js'
import {editPicture,unsavedPicture} from './picture.js'
import {fileNotes} from './notes-file.js'
import {drawFlowcharts} from './diagram.js'
import {editDocument,unsavedDocument,previewDocument,formatBar} from './writer.js'

// -- kinds of file --------------------------------------------------------------------------------
const md=window.TAKAMA_MARKDOWN, model=window.TAKAMA_MODEL
const VIEW_LIFE=25*60*1000   // under the host's 30 minute viewer key
const views=new Map(), drafts=new Map()
const HIS=['Projects/Hotaru/','Projects/TAKAMA/Hotaru/']     // what Hotaru made
export const kindOf=path=>model.fileKind(path)
export const DRAG='application/x-takama-path'
const WRITING=/\.(md|markdown|txt)$/i
const EDITABLE_PICTURE=/\.(png|jpe?g|webp)$/i

// -- addresses, links and dragging ----------------------------------------------------------------
// A file's address on the viewer's own port, which can show files but never call TAKAMA.
export function address(path){
  const hit=views.get(path)
  if(hit && Date.now()-hit.at<VIEW_LIFE) return hit.url
  const url=api.view(path,false).then(({result:v})=>location.protocol+'//'+location.hostname+':'+v.port+v.url)
  views.set(path,{at:Date.now(),url})
  url.catch(()=>views.delete(path))
  return url
}
// A small copy of a picture, or a video's first look, made by the host. Without ffmpeg there, a picture comes as it is and
// a video has none.
export const hasSmall=path=>kindOf(path)==='video'||kindOf(path)==='image'&&!/\.svg$/i.test(path)
const small=path=>address(path).then(url=>hasSmall(path)?url+'?small':url)
// Draws that copy into `box`. False when there is none.
export async function still(box,path){
  const img=el('img','media')
  img.alt=basename(path)
  img.draggable=false
  img.src=await small(path)
  if(!await img.decode().then(()=>true,()=>false)) return false
  box.replaceChildren(img)
  box.classList.toggle('moving',kindOf(path)==='video')
  return true
}
export function thumbnail(path,alt=''){
  const img=el('img','thumb')
  img.alt=alt
  img.draggable=false
  small(path).then(url=>{img.src=url},()=>img.remove())
  return img
}
export function draggable(item,path){
  item.draggable=true
  item.addEventListener('dragstart',e=>{
    e.dataTransfer.setData(DRAG,path)
    e.dataTransfer.effectAllowed='copy'
  })
  return item
}
// Opens the file or Obsidian note a link in rendered Markdown names.
export function followLinks(root,folder,open){
  root.addEventListener('click',async e=>{
    const link=e.target.closest('[data-path],[data-wikilink],[data-link]')
    if(!link||!root.contains(link)) return
    e.preventDefault()
    try{
      const path=link.dataset.path||(await api.resolve(link.dataset.wikilink||link.dataset.link,folder)).path
      open(path)
    }catch(err){toast(err.message)}
  })
}
function fillImages(root,folder){
  for(const img of root.querySelectorAll('img[data-img],img[data-img-link]')){
    const found=img.dataset.img?Promise.resolve(img.dataset.img):api.resolve(img.dataset.imgLink,folder).then(r=>r.path)
    found.then(address).then(url=>{img.src=url},()=>img.replaceWith(label('Image not found')))
  }
}
// A page in a sandboxed frame. `scripts` true lets it run them; undefined leaves the frame unsandboxed, for a PDF. `notes` lets
// TAKAMA's own script say where the page is scrolled, for the owner's notes.
function framed(url,name,scripts,notes){
  const frame=el('iframe','frame')
  if(notes) frame.dataset.notes=''

  frame.title=name
  frame.referrerPolicy='no-referrer'
  if(scripts!=null) frame.setAttribute('sandbox',scripts||notes?'allow-scripts':'')
  frame.src=url
  return frame
}

// -- showing a file -------------------------------------------------------------------------------
// Draws one file into `box`, and returns its text record when it is writing. A web page waits for Run, except
// one Hotaru made that the owner opens large. `ran` hears when its frame is replaced. md.render escapes the source, so its HTML is safe to insert.
export async function preview(box,path,{open,large=false,ran}={}){
  const kind=kindOf(path), name=basename(path)
  if(kind==='markdown'||kind==='text'){
    const file=await api.file(path)
    const page=el('article',kind==='markdown'?'prose':'prose plain')
    if(kind==='markdown') page.innerHTML=md.render(file.text,{folder:file.folder||''}).html
    else page.textContent=file.text
    drawFlowcharts(page)
    if(open) followLinks(page,file.folder,open)
    fillImages(page,file.folder||'')
    box.replaceChildren(page)
    return file
  }
  if(kind==='word') return previewDocument(box,path,{large})
  const url=kind==='html'&&large?null:await address(path)
  box.classList.remove('moving')
  if(kind==='image'){
    const img=el('img','media')
    img.alt=name
    img.draggable=false
    img.src=url
    // over its small copy, once it can be drawn
    if($('img.media',box)) await img.decode().catch(()=>{})
    box.replaceChildren(img)
  }else if(kind==='video'||kind==='audio'){
    const player=el(kind,'media')
    player.controls=true
    player.preload='metadata'
    if(kind==='video') player.poster=url+'?small'
    player.src=url
    box.replaceChildren(player)
  }else if(kind==='html'){
    box.closest('.tb-item')?.classList.add('bare')
    const opened=async running=>{
      const {result:v}=await api.view(path,running,large)
      return framed(location.protocol+'//'+location.hostname+':'+v.port+v.url,name,running,large)
    }
    const play=async()=>{
      const next=await opened(true)
      frame.replaceWith(next)
      frame=next
      ran?.()
      if(HIS.some(p=>path.startsWith(p))&&/\bmoon\.html$/.test(path))frame.style.colorScheme='light'
      scripts.remove()
    }
    const scripts=btn('Run',play,'next','pill run')
    scripts.title='Run this page’s scripts, kept apart from TAKAMA and the network'
    let frame=large?await opened(false):framed(url,name,false)
    box.replaceChildren(frame,scripts)
    if(large&&HIS.some(p=>path.startsWith(p)))await play().catch(()=>{})
  }else if(kind==='pdf') box.replaceChildren(framed(url,name))
  else box.replaceChildren(el('p','empty-file','No preview for this kind of file.'))
}

// -- asking for help with media -------------------------------------------------------------------
// Drafts a request for the owner to review. It starts no agent and gives no access to Koma.
export function mediaHelper(path,kind){
  const movie=kind==='movie'
  const box=modal(movie?'Prepare a Koma edit':'Shortlist this folder')
  const goal=input(movie?'Describe the cut you want':'What should the helper look for?','textarea')
  goal.maxLength=800
  goal.rows=3
  const provider=select([['claude','Claude'],['codex','Codex']],'claude',()=>{},'Helper provider')
  const make=btn('Create review card',async()=>{
    if(!goal.value.trim())return goal.focus()
    await api.mediaHelper({kind,path,provider:provider.value,goal:goal.value.trim()})
    if(!box.isConnected)return
    sheet.close()
    toast('Ready for review under Waiting for you. No agent has started.')
  },'next','pill primary')
  box.append(el('b','',basename(path)),label(path),label(movie?
    'A video editor can make a separate Koma project. Enable Koma on its card under Waiting for you before approving.':
    'One helper reviews contact sheets and returns up to five picks to the project lead.'),
    goal,row(provider,grow(),make),label('Requires a project lead. Review access and plan use under Waiting for you before starting.'))
  goal.focus()
}

// -- the open file --------------------------------------------------------------------------------
// The notes of the file in the window. A canvas at rest keeps its window, so they end only when the window still holds them.
let shownNotes=null
function putAway(){
  if(shownNotes&&sheet.contains(shownNotes.side)){shownNotes.destroy();shownNotes=null}
}
sheet.addEventListener('close',putAway,{capture:true})
// Opens a file large, with its versions, editors and notes. `edit` goes straight to its editor, `note` to one note;
// `tell` {path,text} starts a message to whoever made that file.
export async function openFile(path,{place,tell,edit:straight,note}={}){
  putAway()
  const box=modal(basename(path),'file-sheet')
  if(document.body.dataset.page==='canvas'){
    const close=sheet.querySelector('[title="Close"]')
    for(const page of ['Main','Worlds']){
      const target=document.querySelector('#nav [title="'+page+'"]')
      if(target) close.before(btn(page,()=>target.click(),null,'pill'))
    }
  }
  const tools=el('div','line wrap'), body=el('div','file-body'), foot=el('div','stack')
  const notes=fileNotes(path,{box,body,open:next=>openFile(next,{place}),turned:mark}), talk=btn('Comment',()=>notes.turn(!notes.on),'comms')
  const count=el('small','count')
  shownNotes=notes
  talk.append(count)
  box.append(tools,body,notes.side,foot)
  const current=()=>box.isConnected
  let file, info
  function mark(on,waiting){
    talk.setAttribute('aria-pressed',String(on))
    count.textContent=waiting||''
    count.hidden=!waiting
  }
  const show=async()=>{
    body.classList.remove('writing')
    foot.replaceChildren()
    file=await preview(body,path,{open:next=>openFile(next,{place}),large:true,ran:()=>notes.attach().catch(()=>{})})
    if(!current()) return
    draw()
    await notes.attach().catch(()=>{})
  }
  // Runs an editor in the window, with the notes put away.
  const aside=fn=>(...args)=>{notes.leave();return fn(...args)}
  function draw(){
    const list=[]
    if(info.versions.length>1) list.push(select(info.versions.map(v=>[v,basename(v)]),path,next=>openFile(next,{place}),'Version'))
    list.push(label(when(info.modified)+(info.maker?' · by '+info.maker.name:'')),grow())
    const earlier=info.versions[info.versions.indexOf(path)-1]
    if(WRITING.test(path)&&file&&earlier) list.push(btn('Changes',aside(()=>changes(earlier)),'history'))
    if(WRITING.test(path)&&file) list.push(btn(drafts.has(path)?'Continue editing':'Edit',aside(edit),'edit'))
    if(kindOf(path)==='word'&&file?.blocks) list.push(btn(unsavedDocument(path)?'Continue editing':'Edit',aside(wordEdit),'edit'))
    if(kindOf(path)==='video'&&/\.(mov|mp4|m4v|mkv|webm|avi)$/i.test(path))
      list.push(btn('Prepare Koma edit',()=>mediaHelper(path,'movie'),'film'))
    if(kindOf(path)==='pdf') list.push(btn(unsaved(path)?'Continue marking up':'Mark up',
      aside(()=>markUp(path,{body,tools,done:show,saved:kept('marked up')})),'edit'))
    if(kindOf(path)==='image'&&EDITABLE_PICTURE.test(path)) list.push(btn(unsavedPicture(path)?'Continue editing':'Edit picture',aside(pictureEdit),'edit'))
    list.push(talk)
    if(place) list.push(btn('Place on canvas',()=>{sheet.close();place(path)},'canvas'))
    list.push(btn('Show in Finder',()=>api.reveal(path),'folder'))
    tools.replaceChildren(...list)
  }
  async function edit(){
    const {result}=await api.annotations(path)
    const start=drafts.get(path)||{text:file.text,hash:result.hash}
    const pad=input('Write','textarea')
    pad.className='pad'
    pad.value=start.text
    pad.oninput=()=>drafts.set(path,{text:pad.value,hash:start.hash})
    body.classList.add('writing')
    body.replaceChildren(pad)
    pad.focus()
    tools.replaceChildren(formatBar(pad),label('Saving makes a new version. The original stays as it is.'),grow(),
      btn('Discard',()=>{
        if(drafts.has(path)&&!confirm('Discard your changes?')) return
        drafts.delete(path)
        return show()
      }),
      btn('Save new version',async()=>{
        if(pad.value===file.text){drafts.delete(path);return show()}
        const saved=await api.revise(path,pad.value,start.hash)
        drafts.delete(path)
        toast('Saved as '+basename(saved.path))
        await openFile(saved.path,{place})
      },'check','pill primary'))
  }
  // Opens the version just saved, with a comment to the maker saying what the owner did.
  const kept=did=>async saved=>{
    toast('Saved as '+basename(saved.path))
    await openFile(saved.path,{place,tell:{path,text:'I '+did+' '+basename(path)+' and saved it as '+basename(saved.path)+'.\n\n'+saved.summary}})
  }
  const wordEdit=()=>editDocument(path,{body,tools,done:show,saved:kept('edited')})
  const pictureEdit=()=>editPicture(path,{body,tools,done:show,saved:kept('edited')})
  async function changes(earlier){
    const before=await api.file(earlier), page=el('article','prose plain')
    for(const [sign,text] of redline(before.text,file.text))
      page.append(sign===' '?text:el(sign==='-'?'del':'ins','',text))
    if(!page.querySelector('ins,del')) page.prepend(label('Nothing changed.'))
    body.replaceChildren(page)
    page.querySelector('ins,del')?.scrollIntoView({block:'center'})
    tools.replaceChildren(label('Changes since '+basename(earlier)),grow(),btn('Done',show,'check','pill primary'))
  }
  function tellMaker(words,about){
    const text=input('What should change?','textarea')
    text.value=words
    text.rows=Math.min(8,words.split('\n').length+1)
    foot.replaceChildren(text,row(label('Goes to whoever made this file, or the project room.'),grow(),
      btn('Send',async()=>{
        await api.note(about,text.value,{})
        foot.replaceChildren()
        toast('Comment sent')
      },'send','pill primary')))
    text.focus()
  }
  try{
    info=await api.info(path)
    await show()
    if(tell&&current()) tellMaker(tell.text,tell.path)
    else if(note&&current()){notes.turn(true);notes.show(note)}
    else if(straight&&current()&&kindOf(path)==='image'&&EDITABLE_PICTURE.test(path)) await aside(pictureEdit)()
    else if(straight&&current()&&kindOf(path)==='word'&&file?.blocks) await aside(wordEdit)()
    else if(straight&&current()&&WRITING.test(path)&&file) await aside(edit)()
    else if(straight&&current()&&kindOf(path)==='pdf') await aside(()=>markUp(path,{body,tools,done:show,saved:kept('marked up')}))()
  }catch(err){
    if(current()) body.replaceChildren(el('p','empty-file',err.message))
  }
}
