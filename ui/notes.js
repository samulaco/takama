// The owner's notes on a file or a board: small numbered pins, and a card with what was said on each.
import {api,el,btn,action,row,grow,label,toast,fail,when,basename} from './surface.js'
import {stateOf,says,on} from './notes-model.js'

// -- shared by every place that shows notes -------------------------------------------------------
const CHANGED='takama-notes'
export const announce=()=>dispatchEvent(new Event(CHANGED))
// Runs `fn` when any note changed. Returns what stops it.
export function whenNotesChange(fn){
  const run=()=>Promise.resolve(fn()).catch(()=>{})
  addEventListener(CHANGED,run)
  return ()=>removeEventListener(CHANGED,run)
}
export async function sendNotes(paths){
  const {result}=await api.sendNotes(paths)
  toast('Sent to '+result.to_names.join(' and '))
  announce()
}
export async function markDone(note,done=true){
  await api.resolveNote(note.id,done)
  announce()
}
// Calls `done` with the field's words on Enter. Shift and Enter starts a new line.
function onEnter(field,done,leave){
  field.addEventListener('keydown',e=>{
    if(e.isComposing) return
    if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();done()}
    if(e.key==='Escape'){e.preventDefault();e.stopPropagation();leave()}
  })
}
function writing(hint){
  const field=el('textarea','field note-field')
  field.rows=1
  field.maxLength=2000
  field.placeholder=hint
  field.setAttribute('aria-label',hint)
  return field
}

// -- pins and rows --------------------------------------------------------------------------------
export function pin(note,open){
  const b=el('button','note-pin',String(note.n))
  b.type='button'
  b.dataset.state=stateOf(note)
  b.title=note.text.length>140?note.text.slice(0,140)+'…':note.text
  b.setAttribute('aria-label','Note '+note.n+', '+says(note)+': '+b.title)
  b.onpointerdown=e=>e.stopPropagation()
  b.onclick=e=>{e.stopPropagation();open(note)}
  return b
}
// A note in a list. `place` says what it is on.
export function noteRow(note,open,place=on(note)){
  const b=el('button','note-row'), words=el('span','note-row-words'), state=stateOf(note), last=note.replies?.at(-1)
  b.type='button'
  b.dataset.state=state
  words.append(el('b','',note.text),...(state==='answered'?[el('span','note-last',last.text)]:[]),
    el('small','',[['draft','done'].includes(state)?'':says(note),place].filter(Boolean).join(' · ')))
  b.append(el('i','note-pin',String(note.n)),words)
  b.onclick=()=>open(note)
  return b
}

// -- the card -------------------------------------------------------------------------------------
// What was said on one note. A draft can still be rewritten or deleted; only the owner marks a note done.
export function noteCard(note,{close,open}){
  const box=el('article','glass note-card'), state=stateOf(note), place=on(note)
  const change=async fn=>{await fn();close();announce()}
  box.setAttribute('aria-label','Note '+note.n)
  box.append(row(el('b','','Note '+note.n),label(says(note)),grow(),
    state==='draft'?action('Delete this note','trash',()=>change(()=>api.deleteNote(note.id))):
    state==='done'?action('Open it again','undo',()=>change(()=>api.resolveNote(note.id,false))):
      action('Mark done','check',()=>change(()=>api.resolveNote(note.id,true))),
    action('Close','close',close)))
  if(place) box.append(el('p','note-on',place))
  if(note.lost&&state!=='done') box.append(label('That passage has changed since.'))
  const field=writing(state==='draft'?'What should change?':'Answer')
  if(state==='draft'){
    field.value=note.text
    const save=()=>field.value.trim()&&field.value.trim()!==note.text?change(()=>api.editNote(note.id,field.value)):close()
    onEnter(field,()=>Promise.resolve(save()).catch(fail),close)
    box.append(field,row(grow(),btn('Save',save,null,'pill primary')))
    return box
  }
  const said=(name,at,text,file)=>{
    const one=el('div','note-said')
    one.append(row(el('b','',name),label(when(at))),el('p','',text))
    if(file) one.append(btn(basename(file),()=>open(file),'file'))
    return one
  }
  const talk=el('div','note-talk')
  talk.append(said('You',note.sent,note.text),...(note.replies||[]).map(r=>said(r.name,r.at,r.text,r.file)))
  box.append(talk)
  if(state!=='done'){
    const answer=()=>field.value.trim()?change(()=>api.answerNote(note.id,field.value)):field.focus()
    onEnter(field,()=>Promise.resolve(answer()).catch(fail),close)
    const send=action('Send','send',answer)
    box.append(row(field,send))
  }
  return box
}

// -- pins over something --------------------------------------------------------------------------
// The notes of one file or board, as pins in `layer`. `spot(note)` is a note's place there in pixels, or null while it is out of
// sight. Cards open in `host`. `drawn(notes)` runs after each load.
export function pinned(layer,path,{spot,open,plain,drawn,host=layer}){
  const pins=el('div','note-pins')
  let notes=[], marks=[], card=null, at=null, shown=null, ended=false
  layer.append(pins)
  const close=()=>{card?.remove();card=at=shown=null;place()}
  const stop=whenNotesChange(load)

  async function load(){
    if(!layer.isConnected) return notes
    const {result}=await api.annotations(path,plain?.())
    if(ended) return notes
    notes=result.comments
    marks=notes.filter(n=>stateOf(n)!=='done').map(note=>({note,pin:pin(note,()=>show(note.id)),box:note.anchor.w?el('span','note-box'):null}))
    pins.replaceChildren(...marks.flatMap(m=>m.box?[m.box,m.pin]:[m.pin]))
    place()
    drawn?.(notes)
    return notes
  }
  function place(){
    for(const {note,pin,box} of marks){
      const p=spot(note)
      pin.hidden=!p
      pin.setAttribute('aria-expanded',String(shown===note.id))
      if(p) pin.style.translate=p.x+'px '+p.y+'px'
      if(!box) continue
      box.hidden=!p
      if(p) Object.assign(box.style,{translate:p.x+'px '+p.y+'px',width:p.w+'px',height:p.h+'px'})
    }
    if(card) put(shown&&spot(notes.find(n=>n.id===shown))||at)
  }
  // The card stands beside its pin, inside the host.
  function put(p){
    const w=host.clientWidth, h=host.clientHeight, wide=card.offsetWidth, high=card.offsetHeight
    const spotted=p||{x:w-wide-60,y:40}, left=spotted.x+26+wide<=w-10?spotted.x+26:spotted.x-wide-26
    card.style.left=Math.max(10,Math.min(left,w-wide-10))+'px'
    card.style.top=Math.max(10,Math.min(spotted.y-14,h-high-10))+'px'
  }
  function hold(next,p){
    card?.remove()
    card=next
    at=p
    card.onpointerdown=e=>e.stopPropagation()
    card.addEventListener('keydown',e=>{if(e.key==='Escape'){e.preventDefault();e.stopPropagation();close()}})
    host.append(card)
    place()
    card.querySelector('textarea')?.focus({preventScroll:true})
  }
  function show(id){
    const note=notes.find(n=>n.id===id)
    if(!note) return
    shown=id
    hold(noteCard(note,{close,open}),null)
  }
  // Writes a new note on `anchor`, at pixel `p` of the layer.
  function write(anchor,p){
    const box=el('article','glass note-card new'), field=writing('What should change?'), dot=el('i','note-pin new','+')
    const add=async()=>{
      if(!field.value.trim()) return field.focus()
      await api.addNote(path,anchor,field.value)
      leave()
      announce()
    }
    const leave=()=>{dot.remove();frame?.remove();close()}
    const frame=p.w?el('span','note-box'):null
    if(frame) Object.assign(frame.style,{translate:p.x+'px '+p.y+'px',width:p.w+'px',height:p.h+'px'})
    pins.querySelectorAll('.new').forEach(n=>n.remove())
    frame?.classList.add('new')
    dot.style.translate=p.x+'px '+p.y+'px'
    onEnter(field,()=>add().catch(fail),leave)
    box.append(field,row(label('Waits here until you send your notes'),grow(),action('Cancel','close',leave),btn('Add',add,null,'pill primary')))
    shown=null
    hold(box,p)
    pins.append(...[frame,dot].filter(Boolean))
  }
  return {load,place,show,write,close,get notes(){return notes},get open(){return Boolean(card)},
    destroy(){ended=true;stop();card?.remove();pins.remove()}}
}
