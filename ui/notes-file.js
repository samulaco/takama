// Notes on the open file: press a picture or a page, or select a passage, with this file's notes beside it.
import {api,el,btn,row,grow,label,fail} from './surface.js'
import {pinned,noteRow,sendNotes,announce} from './notes.js'
import {contained,drafts,find,onFrame,onPicture,passage,sections,sendWords,stateOf} from './notes-model.js'

const BLOCK='p,li,h1,h2,h3,h4,h5,h6,td,th,pre,blockquote'
const HINT={image:'Press a place, or drag a box.',page:'Press a place on the page.',text:'Select words, or press a paragraph.'}

// `box` is the window's content and `body` the part that shows the file. `turned(on)` hears when commenting starts or stops.
export function fileNotes(path,{box,body,open,turned}){
  const layer=el('div','note-layer'), side=el('aside','note-side'), abort=new AbortController(), {signal}=abort
  let on=false, surface=null, frame=null, page=null, text=null, asked=0, wanted=null
  const notes=pinned(layer,path,{spot,open,plain:()=>text?.textContent,drawn:list})
  side.hidden=true

  // -- where a note is ----------------------------------------------------------------------------
  function spot(note){
    const a=note.anchor
    if(surface==='image'&&'x' in a) return onFrame(picture(),a)
    if(surface==='page'&&page&&'x' in a){
      const p={x:a.x*page.w-page.x,y:a.y*page.h-page.y}
      return p.y>-6&&p.y<layer.clientHeight+6?p:null
    }
    if(surface==='text'&&a.quote){
      const range=rangeOf(note), box=range&&[...range.getClientRects()].at(-1), base=layer.getBoundingClientRect()
      if(!box) return null
      const p={x:Math.min(box.right-base.left+6,layer.clientWidth-20),y:box.top-base.top}
      return p.y>-6&&p.y<layer.clientHeight+6?p:null
    }
    return null
  }
  const picture=()=>{const img=body.querySelector('img.media');return contained(layer.clientWidth,layer.clientHeight,img?.naturalWidth,img?.naturalHeight)}
  const here=e=>{const b=layer.getBoundingClientRect();return {x:e.clientX-b.left,y:e.clientY-b.top}}

  // -- passages -----------------------------------------------------------------------------------
  function rangeOf(note){
    const at=find(text.textContent,note.anchor,note.range)
    if(!at) return null
    const walk=document.createTreeWalker(text,NodeFilter.SHOW_TEXT), range=document.createRange()
    let seen=0, begun=false
    for(let node;node=walk.nextNode();seen+=node.length){
      if(!begun&&seen+node.length>at[0]){range.setStart(node,at[0]-seen);begun=true}
      if(begun&&seen+node.length>=at[1]){range.setEnd(node,at[1]-seen);return range}
    }
    return null
  }
  // Lights the passages that have a note, where the browser can.
  function light(all){
    if(!globalThis.Highlight||!CSS.highlights) return
    const ranges=surface==='text'?all.filter(n=>n.anchor.quote&&stateOf(n)!=='done').map(rangeOf).filter(Boolean):[]
    if(ranges.length) CSS.highlights.set('note',new Highlight(...ranges))
    else CSS.highlights.delete('note')
  }
  function picked(e){
    const chosen=getSelection()
    let range=chosen.rangeCount&&!chosen.isCollapsed?chosen.getRangeAt(0):null
    if(range&&!text.contains(range.commonAncestorContainer)) return
    if(!range){
      const block=e.target.closest?.(BLOCK)
      if(!block||!text.contains(block)||e.target.closest('a')) return
      range=document.createRange()
      range.selectNodeContents(block)
    }
    if(!range.toString().trim()) return
    const before=document.createRange()
    before.selectNodeContents(text)
    before.setEnd(range.startContainer,range.startOffset)
    const start=before.toString().length, last=[...range.getClientRects()].at(-1), base=layer.getBoundingClientRect()
    notes.write(passage(text.textContent,start,start+range.toString().length),{x:last.right-base.left+6,y:last.top-base.top})
  }

  // -- pictures and pages -------------------------------------------------------------------------
  let from=null, sketch=null
  layer.addEventListener('pointerdown',e=>{
    if(!on||surface!=='image'||e.target!==layer||e.button) return
    from=here(e)
    layer.setPointerCapture(e.pointerId)
  })
  layer.addEventListener('pointermove',e=>{
    if(!from) return
    const to=here(e)
    if(!sketch&&Math.hypot(to.x-from.x,to.y-from.y)<8) return
    if(!sketch) layer.append(sketch=el('span','note-box'))
    Object.assign(sketch.style,
      {translate:Math.min(from.x,to.x)+'px '+Math.min(from.y,to.y)+'px',width:Math.abs(to.x-from.x)+'px',height:Math.abs(to.y-from.y)+'px'})
  })
  const lift=e=>{
    if(!from) return
    const r=picture(), anchor=e.type==='pointerup'?onPicture(r,from,here(e)):null
    from=null
    sketch?.remove()
    sketch=null
    if(anchor) notes.write(anchor,onFrame(r,anchor))
  }
  layer.addEventListener('pointerup',lift)
  layer.addEventListener('pointercancel',lift)
  // The words under a place come from TAKAMA's script in the page (work/page_notes.py), when it answers in time.
  layer.addEventListener('click',async e=>{
    if(!on||surface!=='page'||!page||e.target!==layer) return
    const p=here(e), id=++asked, seen=page
    const words=await new Promise(done=>{
      const hear=m=>{if(m.source===frame.contentWindow&&m.data?.takama==='words'&&m.data.id===id) finish(String(m.data.words||''))}
      const finish=said=>{removeEventListener('message',hear);clearTimeout(late);done(said)}
      const late=setTimeout(()=>finish(''),400)
      addEventListener('message',hear)
      tell({takama:'words',id,...p})
    })
    notes.write({kind:'page',x:Math.max(0,Math.min(1,(p.x+seen.x)/seen.w)),y:Math.max(0,Math.min(1,(p.y+seen.y)/seen.h)),words},p)
  })
  layer.addEventListener('wheel',e=>{
    if(surface!=='page'||e.target!==layer) return
    e.preventDefault()
    tell({takama:'wheel',x:e.deltaX,y:e.deltaY})
  },{passive:false})
  const tell=message=>frame?.contentWindow?.postMessage(message,'*')
  addEventListener('message',e=>{
    if(!frame||e.source!==frame.contentWindow||e.data?.takama!=='place') return
    const {x,y,w,h}=e.data
    if(![x,y,w,h].every(Number.isFinite)||w<=0||h<=0) return
    page={x,y,w,h}
    notes.place()
    if(wanted){const id=wanted;wanted=null;show(id)}
  },{signal})

  // -- the notes beside it ------------------------------------------------------------------------
  function list(all){
    light(all)
    const waiting=drafts(all), field=el('textarea','field note-field')
    field.rows=2
    field.placeholder='A note on the whole file'
    field.setAttribute('aria-label',field.placeholder)
    field.value=side.querySelector('textarea')?.value||''
    const add=async()=>{
      if(!field.value.trim()) return field.focus()
      await api.addNote(path,{kind:'file'},field.value)
      field.value=''
      announce()
    }
    field.onkeydown=e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();add().catch(fail)}}
    const rows=el('div','note-side-list'), foot=el('div','note-side-foot')
    rows.append(...sections(all).flatMap(([title,group])=>[el('h3','',title),...group.map(n=>noteRow(n,()=>show(n.id)))]))
    if(!all.length) rows.append(label(HINT[surface]||'Write what should change below.'))
    foot.append(field,row(btn('Add',add,'plus'),grow(),waiting.length?btn(sendWords(waiting.length),()=>sendNotes([path]),'send','pill primary'):null))
    side.replaceChildren(rows,foot)
    turned?.(on,all.filter(n=>stateOf(n)!=='done').length)
  }
  function show(id){
    const note=notes.notes.find(n=>n.id===id)
    if(!note) return
    if(surface==='text') rangeOf(note)?.startContainer.parentElement?.scrollIntoView({block:'center'})
    if(surface==='page'&&!page){wanted=id;return}
    if(surface==='page'&&'y' in note.anchor) tell({takama:'show',y:note.anchor.y})
    notes.show(id)
  }
  function turn(next){
    on=next
    side.hidden=!on
    box.classList.toggle('with-notes',on)
    layer.classList.toggle('open',on&&surface!=='text')
    text?.classList.toggle('commenting',on)
    if(!on) notes.close()
    notes.place()
    turned?.(on,notes.notes.filter(n=>stateOf(n)!=='done').length)
  }
  const seen=new ResizeObserver(()=>notes.place())

  return {
    side,turn,show,
    get on(){return on},
    // Puts the pins over what `body` shows now.
    async attach(){
      frame=body.querySelector('iframe[data-notes]')
      text=body.querySelector('article.prose')
      surface=frame?'page':text?'text':body.querySelector('img.media')?'image':null
      page=null
      body.append(layer)
      seen.observe(layer)
      body.querySelector('img.media')?.addEventListener('load',()=>notes.place(),{once:true})
      text?.addEventListener('scroll',()=>notes.place(),{passive:true})
      text?.addEventListener('pointerup',e=>{if(on) setTimeout(()=>picked(e))})
      turn(on)
      if(frame) tell({takama:'where'})
      await notes.load()
    },
    // Steps aside while an editor has the window.
    leave(){turn(false);layer.remove()},
    destroy(){abort.abort();seen.disconnect();notes.destroy();globalThis.CSS?.highlights?.delete('note')}
  }
}
