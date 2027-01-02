// Writing in a Word document or a Markdown note, with bold, size, colour and highlight.
// Every edit goes through the model below, never the browser's rich-text editing, so foreign markup can't get in.
// Saving writes a new version beside the original (documents.py).
import {api,el,grow,toast,fail,icon} from './surface.js'

// -- the model ------------------------------------------------------------------------------------
// A paragraph is {id, style, align, level, table, locked, why, runs}; a run is {text} with a look.
// A place is {i: paragraph, o: characters in}; a selection is {a, b}.

export const PLAIN={b:false,i:false,u:false,s:false,size:null,color:null,mark:null}
const KEYS=Object.keys(PLAIN)
const norm=r=>{const o={...PLAIN}; for(const k of KEYS) if(r[k]!=null&&r[k]!==false) o[k]=r[k]; return o}
const sameLook=(a,b)=>KEYS.every(k=>norm(a)[k]===norm(b)[k])
export const textOf=runs=>runs.map(r=>r.text).join('')
const lengthOf=p=>textOf(p.runs).length

// Neighbouring runs that look the same become one; empty ones go.
export function mergeRuns(runs){
  const out=[]
  for(const r of runs){
    if(!r.text) continue
    const last=out[out.length-1]
    if(last&&sameLook(last,r)) out[out.length-1]={...last,text:last.text+r.text}
    else out.push({...norm(r),text:r.text})
  }
  return out
}
// The characters from a to b, as runs.
function sliceRuns(runs,a,b){
  const out=[]
  let at=0
  for(const r of runs){
    const from=Math.max(a,at), to=Math.min(b,at+r.text.length)
    if(from<to) out.push({...r,text:r.text.slice(from-at,to-at)})
    at+=r.text.length
  }
  return out
}
// What typing at a place looks like: the character before it, else the one after.
export function lookAt(runs,at,forward=false){
  let seen=0
  for(const r of runs){
    const end=seen+r.text.length
    if(forward?(at>=seen&&at<end):(at>seen&&at<=end)) return norm(r)
    seen=end
  }
  const first=runs.find(r=>r.text)
  if(at<=0&&first) return norm(first)
  const last=[...runs].reverse().find(r=>r.text)
  return last?norm(last):{...PLAIN}
}
// Give the characters from a to b these looks (for example {b:true}).
export function paintRuns(runs,a,b,patch){
  return mergeRuns([...sliceRuns(runs,0,a),...sliceRuns(runs,a,b).map(r=>({...r,...patch})),...sliceRuns(runs,b,Infinity)])
}
const tkey=p=>p.table?p.table.id+':'+p.table.row+':'+p.table.cell:''
const cmp=(x,y)=>x.i-y.i||x.o-y.o
export const ordered=sel=>cmp(sel.a,sel.b)<=0?{a:sel.a,b:sel.b}:{a:sel.b,b:sel.a}
const isCaret=sel=>cmp(sel.a,sel.b)===0

// The look an empty paragraph keeps for its next words.
const carried=p=>lengthOf(p)?null:(p.carry||null)
// A paragraph that Enter makes: a list goes on, anything else becomes plain text.
function fresh(like,runs,carry=null){
  return {id:null,style:like.style==='list'?'list':'text',align:like.align||'left',level:like.level,table:like.table||null,
    locked:false,why:'',runs:mergeRuns(runs),carry}
}
// Replaces the selection with `lines`, one paragraph each. Null if it touches a locked one or crosses table cells.
export function replaceRange(paras,sel,lines,look){
  const {a,b}=ordered(sel)
  const first=paras[a.i], last=paras[b.i]
  if(!first||!last) return null
  for(let i=a.i;i<=b.i;i++) if(paras[i].locked) return null
  if(tkey(first)!==tkey(last)) return null
  const how=look||carried(first)||lookAt(first.runs,a.o,a.o!==b.o||a.i!==b.i)
  const head=sliceRuns(first.runs,0,a.o), tail=sliceRuns(last.runs,b.o,Infinity)
  const piece=t=>t?[{...how,text:t}]:[]
  const made=[]
  if(lines.length===1) made.push({...first,runs:mergeRuns([...head,...piece(lines[0]),...tail]),carry:null})
  else{
    made.push({...first,runs:mergeRuns([...head,...piece(lines[0])]),carry:null})
    for(let k=1;k<lines.length-1;k++) made.push(fresh(first,piece(lines[k])))
    const end=lines.length-1, text=piece(lines[end])
    made.push(fresh(first,[...text,...tail],text.length||tail.length?null:how))
  }
  const n=lines.length
  const caret={i:a.i+n-1,o:n===1?a.o+lines[0].length:lines[n-1].length}
  return {paras:[...paras.slice(0,a.i),...made,...paras.slice(b.i+1)],caret}
}
// One character back or on, keeping surrogate pairs whole.
const stepBack=(t,o)=>o>1&&/[\udc00-\udfff]/.test(t[o-1])&&/[\ud800-\udbff]/.test(t[o-2])?o-2:o-1
const stepOn=(t,o)=>o<t.length-1&&/[\ud800-\udbff]/.test(t[o])&&/[\udc00-\udfff]/.test(t[o+1])?o+2:o+1
function wordBack(t,o){
  let k=o
  while(k>0&&/\s/.test(t[k-1])) k--
  while(k>0&&!/\s/.test(t[k-1])) k--
  return k
}
function wordOn(t,o){
  let k=o
  while(k<t.length&&/\s/.test(t[k])) k++
  while(k<t.length&&!/\s/.test(t[k])) k++
  return k
}
// The range a Backspace or Delete key press removes: one character, a word, or the break between paragraphs.
export function deletion(paras,sel,forward,word=false){
  if(!isCaret(sel)) return ordered(sel)
  const {i,o}=sel.a, text=textOf(paras[i].runs)
  if(!forward){
    if(o>0) return {a:{i,o:word?wordBack(text,o):stepBack(text,o)},b:{i,o}}
    return i>0?{a:{i:i-1,o:lengthOf(paras[i-1])},b:{i,o:0}}:null
  }
  if(o<text.length) return {a:{i,o},b:{i,o:word?wordOn(text,o):stepOn(text,o)}}
  return i<paras.length-1?{a:{i,o},b:{i:i+1,o:0}}:null
}
// Give the selection a look. A caret changes nothing yet; it only decides how the next words look.
export function paint(paras,sel,patch){
  const {a,b}=ordered(sel)
  const out=paras.slice()
  for(let i=a.i;i<=b.i;i++){
    const p=paras[i]
    if(p.locked) continue
    const from=i===a.i?a.o:0, to=i===b.i?b.o:lengthOf(p)
    if(from<to) out[i]={...p,runs:paintRuns(p.runs,from,to,patch)}
  }
  return out
}
// What the selection looks like all over: a value where every character agrees, null where they differ.
export function looksOf(paras,sel){
  const {a,b}=ordered(sel)
  if(isCaret(sel)) return lookAt(paras[a.i].runs,a.o)
  const seen=[]
  for(let i=a.i;i<=b.i;i++){
    const p=paras[i]
    if(p.locked) continue
    seen.push(...sliceRuns(p.runs,i===a.i?a.o:0,i===b.i?b.o:lengthOf(p)))
  }
  if(!seen.length) return lookAt(paras[a.i].runs,a.o)
  const out=norm(seen[0])
  for(const r of seen) for(const k of KEYS) if(norm(r)[k]!==out[k]) out[k]=k==='size'||k==='color'||k==='mark'?undefined:false
  return out
}
// Gives the selected paragraphs a style. List items, titles and locked ones keep theirs.
export function restyle(paras,sel,style){
  const {a,b}=ordered(sel)
  const out=paras.slice()
  for(let i=a.i;i<=b.i;i++){
    const p=paras[i]
    if(!p.locked&&p.style!=='list'&&p.style!=='title'&&p.style!==style) out[i]={...p,style}
  }
  return out
}
const sameRuns=(a,b)=>JSON.stringify(mergeRuns(a))===JSON.stringify(mergeRuns(b))
// What to tell the host: only the paragraphs that differ from the document.
export function diffChanges(before,after){
  const kept=new Set(after.filter(p=>p.id!=null).map(p=>p.id))
  const was=new Map(before.map(b=>[b.id,b]))
  const changes=[]
  for(const b of before) if(!b.locked&&!kept.has(b.id)) changes.push({id:b.id,remove:true})
  let prior=null
  for(const p of after){
    if(p.locked){prior=p.id; continue}
    if(p.id==null){
      if(prior==null) throw new Error('New words need a paragraph before them.')
      changes.push({after:prior,runs:mergeRuns(p.runs),...(p.style==='list'?{}:{style:p.style==='title'?'text':p.style})})
      continue
    }
    const old=was.get(p.id), c={id:p.id}
    if(!sameRuns(old.runs,p.runs)) c.runs=mergeRuns(p.runs)
    if(p.style!==old.style&&old.style!=='list'&&old.style!=='title') c.style=p.style
    if(c.runs||c.style) changes.push(c)
    prior=p.id
  }
  return changes
}
// Pasted text as plain lines, without control characters the host refuses.
export function pastedLines(text){
  return String(text).replace(/\r\n?/g,'\n').replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f￾￿]/g,'').slice(0,400000).split('\n')
}

// -- how a look is shown --------------------------------------------------------------------------

const PT=16/11                // one point of the document, in pixels
const MARKS={yellow:'#ffe45c',green:'#7fe0a0',cyan:'#6fe3ee',magenta:'#f08bf0',red:'#ff8a80',blue:'#8ab4ff',lightGray:'#c9ced6',
  darkGray:'#8b929d',white:'#ffffff',black:'#5a606b',darkBlue:'#5b7be0',darkCyan:'#4fb3bf',darkGreen:'#58b275',darkMagenta:'#b06ab0',
  darkRed:'#d4665e',darkYellow:'#c9b04a'}
// A colour light enough for the dark page. For the screen only: the document keeps its own.
export function displayColor(hex){
  const m=/^#([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i.exec(hex||'')
  if(!m) return null
  const [r,g,b]=[m[1],m[2],m[3]].map(h=>parseInt(h,16))
  const lum=(.2126*r+.7152*g+.0722*b)/255
  if(lum>=.45) return hex.toLowerCase()
  const lift=(.45-lum)/(1-lum)+.12
  return '#'+[r,g,b].map(c=>Math.round(c+(255-c)*lift).toString(16).padStart(2,'0')).join('')
}

// -- the page -------------------------------------------------------------------------------------

const WHY='Pictures, links and fields stay as they are.'
function runNode(r){
  const out=el('span','w-r',r.text), st=out.style
  if(r.b) st.fontWeight='700'
  if(r.i) st.fontStyle='italic'
  const lines=[r.u&&'underline',r.s&&'line-through'].filter(Boolean)
  if(lines.length) st.textDecoration=lines.join(' ')
  if(typeof r.size==='number'&&r.size>0) st.fontSize=(r.size*PT).toFixed(2)+'px'
  const shade=MARKS[r.mark], ink=displayColor(r.color)
  if(shade){
    st.background=shade
    st.borderRadius='3px'
    st.color=ink&&ink===r.color.toLowerCase()?r.color:'#14161b'
  }else if(ink) st.color=ink
  out.dataset.look=JSON.stringify(norm(r))
  return out
}
// One paragraph as an element; `i` is its place in the model.
function blockNode(p,i,editable=true){
  const node=el('p','w-p')
  node.dataset.i=i
  node.dataset.style=p.style||'text'
  node.dataset.align=p.align||'left'
  if(p.style==='list') node.dataset.level=Math.min(5,p.level||0)
  if(p.locked){
    node.classList.add('locked')
    node.title=p.why||WHY
    if(editable) node.contentEditable='false'
  }
  for(const r of p.runs) node.append(runNode(r))
  if(!textOf(p.runs)) node.append(p.locked?el('span','w-note',p.why||WHY):el('br'))
  return node
}
// Puts paragraphs on the page in order, those of a table in its rows and cells.
function lay(root,paras,editable){
  const nodes=[]
  let table=null, row=null, cell=null
  paras.forEach((p,i)=>{
    const node=blockNode(p,i,editable)
    if(!p.table){table=row=cell=null; nodes.push(node); return}
    const t=p.table
    if(!table||table.dataset.t!==String(t.id)){table=el('div','w-table'); table.dataset.t=t.id; nodes.push(table); row=cell=null}
    if(!row||row.dataset.r!==String(t.row)){row=el('div','w-row'); row.dataset.r=t.row; table.append(row); cell=null}
    if(!cell||cell.dataset.c!==String(t.cell)){cell=el('div','w-cell'); cell.dataset.c=t.cell; row.append(cell)}
    cell.append(node)
  })
  root.replaceChildren(...nodes)
}

// A Word file read-only, on the canvas and in the sheet.
export async function previewDocument(box,path,{large=false}={}){
  let info
  try{info=await api.document(path)}
  catch(err){box.replaceChildren(el('p','empty-file',err.message)); return null}
  const page=el('article','prose doc')
  const shown=info.blocks.slice(0,large?600:40)
  lay(page,shown,false)
  if(shown.length<info.blocks.length) page.append(el('p','w-more','…and '+(info.blocks.length-shown.length)+' more paragraphs'))
  if(!info.blocks.length) page.append(el('p','w-more','This document has no words yet.'))
  box.replaceChildren(page)
  return info
}

// -- tools and choices ----------------------------------------------------------------------------

const drafts=new Map()
const SIZES=[8,9,10,10.5,11,12,14,16,18,20,24,28,32,36,48,72]
const INKS=[[null,'Automatic'],['#000000','Black'],['#d93025','Red'],['#e8710a','Orange'],['#188038','Green'],['#1a73e8','Blue'],['#8e24aa','Purple']]
const SHADES=[['yellow','Yellow'],['green','Green'],['cyan','Cyan'],['magenta','Pink'],['lightGray','Grey'],[null,'No highlight']]
const HEADINGS=[['text','Text'],['h1','Heading 1'],['h2','Heading 2'],['h3','Heading 3'],['h4','Heading 4'],['h5','Heading 5'],['h6','Heading 6'],
  ['title','Title'],['list','List item']]
const copy=paras=>paras.map(b=>({...b,runs:b.runs.map(r=>({...r})),carry:null}))
const changesOf=d=>diffChanges(d.before,d.paras)
export const unsavedDocument=path=>{
  const d=drafts.get(path)
  if(!d) return false
  try{return changesOf(d).length>0}catch{return true}
}

// A button that leaves the selection on the page.
function tool(text,title,fn,cls=''){
  const b=el('button','tab w-tool '+cls,text)
  b.type='button'
  b.title=title
  b.setAttribute('aria-label',title)
  b.addEventListener('mousedown',e=>e.preventDefault())
  b.onclick=async()=>{try{await fn()}catch(err){fail(err)}}
  return b
}
function dot(name,tone,fn){
  const b=tool('',name,fn,'w-dot')
  b.style.setProperty('--tone',tone||'transparent')
  if(!tone) b.classList.add('none')
  return b
}
function picker(items,title,fn){
  const s=el('select','field w-pick')
  s.setAttribute('aria-label',title)
  s.title=title
  for(const [value,text] of items){const o=new Option(text,value); if(value==='title'||value==='list') o.disabled=true; s.add(o)}
  s.onchange=()=>fn(s.value)
  return s
}

// -- editing a Word document ----------------------------------------------------------------------
// Edits a Word document inside the open file sheet. Words stay as a draft until saved or discarded; the host
// refuses to save a draft of an older version.
export async function editDocument(path,{body,tools,done,saved}){
  body.replaceChildren(el('p','empty-file','Opening…'))
  const info=await api.document(path)
  let draft=drafts.get(path)
  if(draft&&draft.hash!==info.hash) toast('This document changed since you edited it, so your words may not fit. Save is refused until you open it again.')
  if(!draft) draft={before:info.blocks,paras:copy(info.blocks),hash:info.hash}
  drafts.set(path,draft)
  const state={paras:draft.paras}
  const past=[], future=[]
  let lastSel=null, pending=null, typedAt=0, composing=false, tick=0
  const stop=new AbortController()

  const root=el('div','w-page')
  root.contentEditable='true'
  root.spellcheck=true
  root.setAttribute('role','textbox')
  root.setAttribute('aria-multiline','true')
  root.setAttribute('aria-label',path.split('/').pop())
  const desk=el('div','w-desk')
  desk.append(root)
  body.replaceChildren(desk)
  const para=i=>root.querySelector('p[data-i="'+i+'"]')

  // -- places on the page -------------------------------------------------------------------------
  // A DOM position as a place in the model, and back.
  function toModel(node,off){
    if(!node) return null
    let p=(node.nodeType===1?node:node.parentElement)?.closest('p[data-i]')
    if(!p){
      const holder=node.nodeType===1?node:node.parentElement
      if(!holder||!root.contains(holder)) return null
      const all=[...holder.querySelectorAll('p[data-i]')]
      const kid=node.nodeType===1?node.childNodes[off]:null
      const at=kid?(kid.nodeType===1?(kid.matches('p[data-i]')?kid:kid.querySelector('p[data-i]')):null):null
      if(at) return {i:+at.dataset.i,o:0}
      const lastOne=all[all.length-1]
      return lastOne?{i:+lastOne.dataset.i,o:lengthOf(state.paras[+lastOne.dataset.i])}:null
    }
    if(!root.contains(p)) return null
    const r=document.createRange()
    r.selectNodeContents(p)
    try{r.setEnd(node,off)}catch{return null}
    return {i:+p.dataset.i,o:Math.min(r.toString().length,lengthOf(state.paras[+p.dataset.i]))}
  }
  function toDom({i,o}){
    const p=para(i)
    if(!p) return null
    const walk=document.createTreeWalker(p,NodeFilter.SHOW_TEXT)
    let rest=o, node
    while((node=walk.nextNode())){
      if(node.parentElement.classList.contains('w-note')) continue
      if(rest<=node.length) return [node,rest]
      rest-=node.length
    }
    return [p,0]
  }
  function readSel(){
    const s=getSelection()
    if(!s||!s.rangeCount||!root.contains(s.anchorNode)) return null
    const a=toModel(s.anchorNode,s.anchorOffset), b=toModel(s.focusNode,s.focusOffset)
    return a&&b?{a,b}:null
  }
  function writeSel(a,b=a){
    const x=toDom(a), y=toDom(b)
    if(!x||!y) return
    root.focus({preventScroll:true})
    getSelection().setBaseAndExtent(x[0],x[1],y[0],y[1])
    lastSel={a,b}
  }

  // -- changes and undo ---------------------------------------------------------------------------
  // Redraws the touched paragraphs, or all of them.
  function show(touched){
    if(touched&&touched.length){
      for(const i of touched) para(i)?.replaceWith(blockNode(state.paras[i],i))
    }else lay(root,state.paras,true)
    draft.paras=state.paras
  }
  // Adds an undo step; typing without a pause is one step.
  function remember(kind){
    const now=Date.now()
    if(kind==='typing'&&past.length&&past[past.length-1].kind==='typing'&&now-typedAt<900){typedAt=now; return}
    typedAt=kind==='typing'?now:0
    past.push({paras:state.paras,sel:lastSel,kind})
    if(past.length>300) past.shift()
    future.length=0
  }
  function commit(paras,sel,{kind='edit',touched=null}={}){
    remember(kind)
    const same=paras.length===state.paras.length
    state.paras=paras
    show(same?touched:null)
    writeSel(sel.a,sel.b)
    bar()
  }
  function go(from,to){
    const step=from.pop()
    if(!step) return
    to.push({paras:state.paras,sel:lastSel,kind:'undo'})
    state.paras=step.paras
    show(null)
    pending=null
    const at=step.sel&&state.paras[step.sel.a.i]?step.sel:{a:{i:0,o:0},b:{i:0,o:0}}
    writeSel(at.a,at.b)
    bar()
  }
  const undo=()=>go(past,future)
  const redo=()=>go(future,past)

  // -- looks --------------------------------------------------------------------------------------
  const take=()=>readSel()||lastSel
  // Gives the selection a look, or the next words when nothing is selected.
  function format(patch){
    const sel=take()
    if(!sel) return
    if(isCaret(sel)){
      const base=pending?.look||looksOf(state.paras,sel)
      pending={look:{...base,...patch},at:sel.a}
      writeSel(sel.a)
      return bar()
    }
    const {a,b}=ordered(sel)
    const touched=[]
    for(let i=a.i;i<=b.i;i++) touched.push(i)
    commit(paint(state.paras,sel,patch),sel,{kind:'look',touched})
  }
  function flip(key){
    const sel=take()
    if(!sel) return
    const now=isCaret(sel)&&pending?pending.look:looksOf(state.paras,sel)
    format({[key]:!now[key]})
  }
  function heading(style){
    const sel=take()
    if(!sel) return
    const next=restyle(state.paras,sel,style)
    if(next.every((p,i)=>p===state.paras[i])) return toast(state.paras[ordered(sel).a.i].style==='list'?'A list item keeps its style.':WHY)
    commit(next,sel,{kind:'style'})
  }

  // -- typing -------------------------------------------------------------------------------------
  // Every input event is stopped and done through the model, undo included.
  function insert(lines,sel,kind='typing'){
    const pend=pending&&isCaret(sel)&&pending.at.i===sel.a.i&&pending.at.o===sel.a.o?pending.look:null
    const done=replaceRange(state.paras,sel,lines,pend)
    if(!done) return toast(WHY)
    pending=pend?{look:pend,at:done.caret}:null
    commit(done.paras,{a:done.caret},{kind:lines.length>1?'edit':kind,touched:[ordered(sel).a.i]})
  }
  root.addEventListener('beforeinput',e=>{
    if(e.isComposing||composing) return
    const t=e.inputType
    const sel=take()
    e.preventDefault()
    if(!sel) return
    if(t==='insertText'||t==='insertReplacementText'){
      const text=e.data??e.dataTransfer?.getData('text/plain')??''
      const ranges=t==='insertReplacementText'&&e.getTargetRanges?.()[0]
      const place=ranges?{a:toModel(ranges.startContainer,ranges.startOffset),b:toModel(ranges.endContainer,ranges.endOffset)}:sel
      if(place.a&&place.b) insert([text.replace(/\n/g,' ')],place)
    }else if(t==='insertParagraph') insert(['',''],sel,'edit')
    else if(t==='insertLineBreak') insert(['\n'],sel,'edit')
    else if(t==='insertFromPaste'||t==='insertFromYank'||
      t==='insertFromPasteAsQuotation') insert(pastedLines(e.dataTransfer?.getData('text/plain')||''),sel,'edit')
    else if(/^delete/.test(t)){
      const range=/Backward|Forward/.test(t)?deletion(state.paras,sel,/Forward/.test(t),/Word/.test(t)):ordered(sel)
      if(!range) return
      const out=replaceRange(state.paras,range,[''])
      if(!out) return state.paras.slice(range.a.i,range.b.i+1).some(p=>p.locked)?toast(WHY):undefined
      commit(out.paras,{a:out.caret},{kind:isCaret(sel)?'typing':'edit',touched:[range.a.i]})
    }else if(t==='historyUndo') undo()
    else if(t==='historyRedo') redo()
  })
  // IME words, read back from the page
  root.addEventListener('compositionstart',()=>{composing=true})
  root.addEventListener('compositionend',()=>{
    composing=false
    const sel=readSel()
    const p=sel&&para(sel.a.i)
    if(!p) return
    const runs=[...p.childNodes].map(n=>{
      const look=n.nodeType===1&&n.dataset?.look?JSON.parse(n.dataset.look):lookAt(state.paras[sel.a.i].runs,sel.a.o)
      return {...look,text:n.textContent}
    })
    remember('typing')
    state.paras=state.paras.map((q,i)=>i===sel.a.i?{...q,runs:mergeRuns(runs)}:q)
    show([sel.a.i])
    writeSel(sel.a)
    bar()
  })
  root.addEventListener('keydown',e=>{
    const mod=e.metaKey||e.ctrlKey, k=e.key.toLowerCase()
    if(!mod||e.altKey) return
    if(k==='b'||k==='i'||k==='u'){e.preventDefault(); flip(k)}
    else if(k==='z'){e.preventDefault(); e.shiftKey?redo():undo()}
    else if(k==='y'){e.preventDefault(); redo()}
  })
  for(const type of ['drop','dragstart']) root.addEventListener(type,e=>e.preventDefault())
  document.addEventListener('selectionchange',()=>{
    if(!root.isConnected) return stop.abort()
    const sel=readSel()
    if(sel) lastSel=sel
    if(pending&&(!sel||!isCaret(sel)||sel.a.i!==pending.at.i||sel.a.o!==pending.at.o)) pending=null
    bar()
  },{signal:stop.signal})

  // -- the bar ------------------------------------------------------------------------------------
  const heads=picker(HEADINGS,'Paragraph style',v=>heading(v))
  const sizes=picker([['','Size'],...SIZES.map(n=>[String(n),String(n)])],'Text size',v=>format({size:v?Number(v):null}))
  const marks={b:tool('B','Bold (cmd+B)',()=>flip('b'),'w-b'),i:tool('I','Italic (cmd+I)',()=>flip('i'),'w-i'),
    u:tool('U','Underline (cmd+U)',()=>flip('u'),'w-u'),s:tool('S','Strikethrough',()=>flip('s'),'w-s')}
  const inks=INKS.map(([c,name])=>[c,dot(name+' text',c||'#f3f6fb',()=>format({color:c}))])
  const shades=SHADES.map(([m,name])=>[m,dot(name,m?MARKS[m]:null,()=>format({mark:m}))])
  const back=tool('','Undo (cmd+Z)',undo,'w-undo'), forth=tool('','Redo (shift+cmd+Z)',redo,'w-undo w-flip')
  back.append(icon('undo'))
  forth.append(icon('undo'))
  const save=el('button','pill primary','Save new version')
  save.type='button'
  save.title='Save new version'
  save.disabled=!unsavedDocument(path)
  save.onclick=async()=>{
    if(save.dataset.busy) return
    save.dataset.busy='1'
    try{
      const changes=changesOf(draft)
      if(!changes.length) return toast('Nothing has changed yet.')
      const result=await api.saveDocument(path,draft.hash,changes)
      drafts.delete(path)
      stop.abort()
      await saved(result)
    }catch(err){fail(err)}
    finally{delete save.dataset.busy}
  }
  const discard=el('button','pill','Discard')
  discard.type='button'
  discard.title='Discard'
  discard.onclick=()=>{
    if(unsavedDocument(path)&&!confirm('Discard your changes?')) return
    drafts.delete(path)
    stop.abort()
    return done()
  }
  function bar(){
    const sel=lastSel&&state.paras[lastSel.a.i]&&state.paras[lastSel.b.i]?lastSel:null
    const look=sel?(isCaret(sel)&&pending?pending.look:looksOf(state.paras,sel)):{...PLAIN}
    for(const [k,b] of Object.entries(marks)) b.setAttribute('aria-pressed',String(Boolean(look[k])))
    for(const [c,b] of inks) b.setAttribute('aria-pressed',String((look.color||null)===c))
    for(const [m,b] of shades) b.setAttribute('aria-pressed',String((look.mark||null)===m))
    const size=look.size==null?'':String(look.size)
    if(size&&![...sizes.options].some(o=>o.value===size)) sizes.add(new Option(size,size))
    sizes.value=look.size===undefined?'':size
    const first=sel?state.paras[ordered(sel).a.i]:null
    heads.value=first?first.style:'text'
    back.disabled=!past.length
    forth.disabled=!future.length
    clearTimeout(tick)
    tick=setTimeout(()=>{
      let dirty=true
      try{dirty=changesOf(draft).length>0}catch{}
      save.disabled=!dirty
    },250)
  }
  const group=(...items)=>{const g=el('div','line w-group'); g.append(...items); return g}
  tools.replaceChildren(group(heads,sizes),group(...Object.values(marks)),group(...inks.map(x=>x[1])),group(...shades.map(x=>x[1])),
    group(back,forth),grow(),discard,save)
  lay(root,state.paras,true)
  const start=state.paras.findIndex(p=>!p.locked)
  if(start>=0) writeSel({i:start,o:0})
  bar()
}

// -- the Markdown editor's bar --------------------------------------------------------------------
// Each of these returns {from, to, insert, start, end}: what to replace, and what to select after.
// Wraps the selection in marks, or takes them off.

export function wrapChange(value,start,end,left,right=left){
  const L=left.length, R=right.length, chosen=value.slice(start,end)
  const lone=left==='*'   // * is not half of **
  if(value.slice(start-L,start)===left&&value.slice(end,end+R)===right&&!(lone&&(value[start-L-1]==='*'||value[end+R]==='*')))
    return {from:start-L,to:end+R,insert:chosen,start:start-L,end:end-L}
  if(chosen.length>=L+R&&chosen.startsWith(left)&&chosen.endsWith(right)&&!(lone&&(chosen[1]==='*'||chosen[chosen.length-2]==='*')))
    return {from:start,to:end,insert:chosen.slice(L,chosen.length-R),start,end:end-L-R}
  return {from:start,to:end,insert:left+chosen+right,start:start+L,end:end+L}
}
// Whole lines: a heading goes one level deeper, and off after the third; a list marks every line or clears them all.
export function lineChange(value,start,end,kind){
  const from=start===0?0:value.lastIndexOf('\n',start-1)+1
  const stop=value.indexOf('\n',end>start&&value[end-1]==='\n'?end-1:end)
  const to=stop<0?value.length:stop
  const lines=value.slice(from,to).split('\n')
  let next
  if(kind==='heading'){
    const level=(/^(#{1,6}) /.exec(lines[0])||['',''])[1].length
    const deeper=level>=3?0:level+1
    next=lines.map(l=>(deeper?'#'.repeat(deeper)+' ':'')+l.replace(/^#{1,6} /,''))
  }else{
    const marked=lines.filter(l=>l.trim()).every(l=>/^[-*] /.test(l))
    next=lines.map(l=>!l.trim()?l:marked?l.replace(/^[-*] /,''):/^[-*] /.test(l)?l:'- '+l)
  }
  const insert=next.join('\n')
  const first=next[0].length-lines[0].length
  return {from,to,insert,start:Math.max(from,start+first),end:Math.max(from,end+insert.length-(to-from))}
}
// Makes a Markdown link of the selection, or takes it apart.
export function linkChange(value,start,end){
  const chosen=value.slice(start,end), whole=/^\[([^\]]*)\]\(([^)]*)\)$/.exec(chosen)
  if(whole) return {from:start,to:end,insert:whole[1],start,end:start+whole[1].length}
  if(/^https?:\/\/\S+$/.test(chosen)) return {from:start,to:end,insert:'[link]('+chosen+')',start:start+1,end:start+5}
  const text=chosen||'text'
  return {from:start,to:end,insert:'['+text+'](url)',start:start+text.length+3,end:start+text.length+6}
}
// Types a change in, which keeps the browser's own undo working.
function applyEdit(box,change){
  box.focus()
  box.setSelectionRange(change.from,change.to)
  if(!(change.insert!==''&&document.execCommand('insertText',false,change.insert))){
    box.setRangeText(change.insert,change.from,change.to,'end')
    box.dispatchEvent(new Event('input',{bubbles:true}))
  }
  box.setSelectionRange(change.start,change.end)
}
export function formatBar(box){
  const act=make=>()=>applyEdit(box,make(box.value,box.selectionStart,box.selectionEnd))
  const bold=act((v,a,b)=>wrapChange(v,a,b,'**')), italic=act((v,a,b)=>wrapChange(v,a,b,'*'))
  const bar=el('div','line w-group w-md')
  bar.setAttribute('role','toolbar')
  bar.setAttribute('aria-label','Formatting')
  bar.append(tool('Bold','Bold (cmd+B)',bold,'w-b'),tool('Italic','Italic (cmd+I)',italic,'w-i'),
    tool('Highlight','Highlight',act((v,a,b)=>wrapChange(v,a,b,'==')),'w-hi'),
    tool('Heading','Heading, one level deeper each time',act((v,a,b)=>lineChange(v,a,b,'heading'))),
    tool('List','Bullet list',act((v,a,b)=>lineChange(v,a,b,'list'))),
    tool('Link','Link',act(linkChange)))
  box.addEventListener('keydown',e=>{
    if(!(e.metaKey||e.ctrlKey)||e.altKey||e.shiftKey) return
    const k=e.key.toLowerCase()
    if(k==='b'){e.preventDefault(); bold()}
    else if(k==='i'){e.preventDefault(); italic()}
  })
  return bar
}
