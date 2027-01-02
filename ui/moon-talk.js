// Talking with Hotaru on the moon: a bar to write in, and bubbles that stay for a while.
// His show over his head, the owner's over the bar. The whole conversation is in the drawer (hotaru.js).
import {api,el,action,icon,basename,fail} from './surface.js'
import {incoming,unreadCount,markConversationRead} from './chat.js'
import {followLinks,kindOf,openFile,thumbnail} from './files.js'
import {working} from './crew-model.js'
import {heard,lingers} from './hotaru-model.js'

const WAITING=1300, GIVE_UP=20*6e4   // milliseconds
let draft=''

// Returns the bar, the bubbles over him and the owner's own bubble, for hotaru.js to place.
export function moonTalk({scope,root,view,started,readOn}){
  const bar=el('form','moon-say glass'), write=el('textarea'), send=action('Send','send',()=>say())
  const over=el('div','moon-word'), his=el('div','moon-bubble his'), mine=el('div','moon-bubble mine')
  write.rows=1
  write.maxLength=4000
  write.value=draft
  send.classList.add('primary')
  bar.append(write,send)
  bar.hidden=true
  his.hidden=mine.hidden=true
  his.setAttribute('role','status')
  over.append(his)
  const shown=[], later=new Set()
  let thread=null, seen=null, sent=null, loading=false, ended=false, timer=null, fading=null, speaking=null
  const agent=()=>scope.state.agents.find(a=>a.id===view()?.agent)
  const wait=(fn,ms)=>{const t=setTimeout(()=>{later.delete(t);if(!ended)fn()},ms);later.add(t);return t}

  write.oninput=()=>{draft=write.value;grow()}
  write.onkeydown=e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();say()}}
  bar.onsubmit=e=>{e.preventDefault();say()}
  function grow(){write.style.height='auto';write.style.height=Math.min(write.scrollHeight,120)+'px'}

  async function say(){
    const text=write.value.trim()
    if(!text||send.disabled||!view()?.agent)return
    send.disabled=true
    const a=agent(), was={busy:working(a),asleep:Boolean(a?.asleep)}
    try{
      thread??=view().thread||(await api.direct(view().agent)).result.thread
      await api.post(thread,text)
      if(draft.trim()===text){draft=write.value='';grow()}
      sent={at:Date.now(),text,...was}
      shown.length=0
      hush()
      mineSays()
      started()
      await read(true)
    }catch(e){fail(e)}
    finally{send.disabled=false;write.focus({preventScroll:true})}
  }

  // -- the bubbles --------------------------------------------------------------------------------
  function mineSays(){
    const note=heard(view().name,sent)
    mine.replaceChildren(el('p','',sent.text),...(note?[el('small','',note)]:[]))
    rise(mine)
  }
  function rise(bubble){
    bubble.hidden=false
    bubble.classList.remove('leaving')
    bubble.style.animation='none'
    void bubble.offsetWidth
    bubble.style.animation=''
  }
  function leave(bubble){
    if(bubble.hidden)return
    bubble.classList.add('leaving')
    wait(()=>{if(bubble.classList.contains('leaving'))bubble.hidden=true},360)
  }
  function hush(){clearTimeout(fading);speaking=null;leave(his)}
  function thinking(){
    if(speaking==='…')return
    speaking='…'
    const dots=el('span','moon-dots')
    dots.setAttribute('aria-label',view().name+' is answering')
    dots.append(el('i'),el('i'),el('i'))
    his.className='moon-bubble his thinking'
    his.replaceChildren(dots)
    rise(his)
    keepIn()
  }
  // Shows the next thing he said. messageHtml escapes the text, so its HTML is safe to insert.
  function next(){
    const e=shown.shift()
    if(!e)return hush()
    speaking=e.id
    const words=el('div','said'), text=e.attachments?.length?e.text.replace(/(\n\n(?:(?:About|Attached:) `[^\n]*\n?)+)$/,''):e.text
    words.innerHTML=window.TAKAMA_MARKDOWN.messageHtml(text)
    followLinks(words,'',openFile)
    his.className='moon-bubble his'
    his.replaceChildren(words)
    if(e.attachments?.length){
      const files=el('div','moon-signs')
      for(const {path} of e.attachments.slice(0,4)){
        const b=el('button','moon-swatch')
        b.type='button'
        b.title=basename(path)
        b.setAttribute('aria-label','Open '+basename(path))
        b.append(kindOf(path)==='image'?thumbnail(path):icon('file',16))
        b.onclick=()=>openFile(path)
        files.append(b)
      }
      his.append(files)
    }
    rise(his)
    const foot=el('div','moon-bubble-foot'), shut=action('Close','close',()=>shown.length?next():hush())
    if(words.scrollHeight>words.clientHeight+4||e.kind==='decision')foot.append(more('Read all',()=>{readOn();hush()}))
    if(shown.length)foot.append(more('Next',next))
    his.classList.toggle('plain',!foot.childElementCount)
    foot.append(shut)
    his.append(foot)
    keepIn()
    started()
    hold(e)
  }
  const more=(text,fn)=>{const b=el('button','moon-more',text);b.type='button';b.onclick=fn;return b}
  // Keeps a bubble for as long as it takes to read, longer while the owner is on it or away.
  function hold(e){
    clearTimeout(fading)
    fading=wait(()=>{
      if(document.hidden||his.matches(':hover,:focus-within'))return hold(e)
      shown.length?next():hush()
    },lingers(e.text))
  }
  // Shifts the bubble to stay on the page while its point stays on him.
  function keepIn(){
    if(his.hidden)return
    his.style.setProperty('--shift','0px')
    const b=his.getBoundingClientRect(), r=root.getBoundingClientRect()
    const by=b.left<r.left+12?r.left+12-b.left:b.right>r.right-12?r.right-12-b.right:0
    his.style.setProperty('--shift',Math.round(by)+'px')
  }

  // -- what was said ------------------------------------------------------------------------------
  // Reads the thread and shows what is new. The first read shows only what was unread.
  async function read(force){
    if(!thread||loading&&!force)return
    loading=true
    try{
      const {entries}=await api.thread(thread)
      if(ended)return
      const all=entries.filter(incoming)
      if(seen===null){
        const unread=unreadCount(thread,{incoming_count:all.length})
        seen=new Set(all.slice(0,unread?-unread:all.length).map(e=>e.id))
      }
      const fresh=all.filter(e=>!seen.has(e.id))
      if(fresh.length&&!document.hidden){
        for(const e of fresh)seen.add(e.id)
        shown.push(...fresh.slice(-5))
        if(sent){sent=null;wait(()=>{if(!sent)leave(mine)},2600)}
        if(!speaking||speaking==='…')next()
        markConversationRead(thread,entries,{enabled:true,visible:true,current:scope.current(),newest:true,connected:root.isConnected})
      }
    }catch{}
    finally{loading=false}
    pace()
  }
  // Shows whether he is answering, and reads again soon while the owner waits.
  function pace(){
    const busy=working(agent())
    if(sent){
      if(!busy)sent.busy=false
      if(Date.now()-sent.at>GIVE_UP){sent=null;leave(mine)}
    }
    if(sent&&busy&&!sent.busy){mine.querySelector('small')?.remove();thinking()}
    else if(speaking==='…'&&!(sent&&busy))hush()
    clearTimeout(timer)
    if(sent&&!ended)timer=wait(async()=>{
      try{if(!document.hidden)scope.refresh(await api.state())}catch{}
      read()
    },WAITING)
  }

  return {bar,over,mine,
    get busy(){return Boolean(sent||speaking)},
    get thread(){return thread},
    focus(text){if(text&&!write.value.trim()){write.value=draft=text;grow()}write.focus({preventScroll:true})},
    refresh(){
      const v=view()
      bar.hidden=!v.agent
      const ask='Say something to '+v.name
      if(write.placeholder!==ask){write.placeholder=ask;write.setAttribute('aria-label',ask)}
      thread??=v.thread||null
      keepIn()
      read()
    },
    destroy(){ended=true;for(const t of later)clearTimeout(t)}}
}
