// A project's conversation and its notes, standing beside its canvas. Made small, it is one button that says when something new came.
import {api,el,btn,action,grow,label,toast} from './surface.js'
import {chat,projectLead,unreadCount} from './chat.js'
import {deskControls} from './hermes.js'
import {modelButton} from './seat.js'
import {planButton} from './plan-left.js'
import {toneOf} from './objects.js'
import {notesList} from './notes-list.js'
import {cleanupLine} from './thread-list.js'

const SMALL='takama.dock.small'
const BAR=64          // px the small conversation takes at the side, as a bar
// On a narrow window the conversation and the canvas take turns.
const narrow=matchMedia('(max-width:899px)')

// `things()` is what a message can point at, `keep(text)` puts a reply on the canvas, `moved()` says the room changed.
// `openNote(note)` shows one of the project's notes. On a narrow window it comes first, unless the owner came for some `work`. `talk` opens it anywhere.
export function dock(stage,{scope,world,name,place,things,keep,moved,talk,work,openNote}){
  const root=el('aside','glass dock'), head=el('header','dock-head'), body=el('div','talk-body'), written=el('div','dock-notes')
  const state=()=>scope.state, room=()=>state().rooms.find(r=>r.world===world&&r.project)
  const thread=()=>world==='desk'?state().main&&state().desk:room()?.id
  const lead=()=>world==='desk'?state().agents.find(a=>a.id===state().main):room()&&projectLead(state(),room()).agent
  const mind=modelButton(scope,lead), plan=planButton(scope,lead)
  const title=world==='desk'&&el('b','dock-name',name)
  const who=btn('',()=>scope.person(lead().id),null,'dock-lead')
  who.append(el('i','presence'))
  const turn=action('Notes','note',()=>read(written.hidden))
  const fold=action('Make the conversation small','panel',()=>show(false,true))
  const opener=btn('Conversation',()=>show(true,true),'comms','glass dock-open')
  const due=el('div','dock-due'), dueText=el('span'), hand=btn('Ask the lead',handOver)
  due.append(dueText,hand)
  due.hidden=true
  root.setAttribute('aria-label','Conversation')
  head.append(...[who,title,mind.element,plan.element,grow(),turn,fold].filter(Boolean))
  root.append(head,due,body,written)
  stage.append(root,opener)
  let words, on=null, held='', list=null
  written.hidden=true

  // Shows the notes in place of the conversation, or the conversation again.
  function read(next){
    written.hidden=!next
    body.hidden=next
    turn.setAttribute('aria-pressed',String(next))
    list?.destroy()
    list=next?notesList(written,world,note=>{if(narrow.matches)show(false);return openNote(note)}):null
  }
  // Main's conversation is the middle of its screen, so on a wide window it is always open.
  const always=()=>world==='desk'&&!narrow.matches
  const answers=()=>turn.classList.toggle('unread',(state().notes?.[world]?.answered||0)>0)

  // The conversation, or what to do while there is none.
  function fill(){
    const id=thread()
    if(words?.thread===id&&id)return
    if(id){
      words?.destroy()
      held=''
      body.replaceChildren()
      words=chat(body,id,{scope,place,trackRead:true,onRead:unread,things,who:lead})
      if(world==='desk')deskControls(body,words,scope,keep)
      return
    }
    const route=world==='desk'?{message:'Main is your first point of contact.',action:'start'}:projectLead(state(),{world})
    const message=route.message||'The conversation is still loading.'
    if(held===message)return
    held=message
    body.replaceChildren(label(message),
      ...(route.action==='start'?[btn(world==='desk'?'Start Main':'Request a lead',()=>scope.start(world),'next','pill primary')]:
      route.action==='review'?[btn('Review it',()=>scope.review(),'inbox','pill primary')]:[]))
  }
  function dress(){
    const a=lead()
    who.hidden=!a
    if(!a)return
    who.style.setProperty('--tone',toneOf(a.id,{[a.id]:{color:a.color}}))
    who.title='About '+a.name
    who.setAttribute('aria-label',who.title)
  }
  // A clean-up that is due for this project's folder, and the button that hands it to the lead.
  function owed(){
    const a=lead(), c=world!=='desk'&&state().worlds.find(w=>w.id===world)?.cleanup
    due.hidden=!c||!a||!thread()
    if(due.hidden)return
    dueText.textContent=cleanupLine(c)
    hand.lastChild.textContent='Ask '+a.name
    hand.title='Puts the clean-up task for '+a.name+' in the write box. Nothing is sent until you send it.'
  }
  // Puts the task in the write box, as the host words it from the vault's steps. The owner reads it and sends it.
  async function handOver(){
    const {due:still,task,steps}=await api.cleanup(world)
    if(!root.isConnected)return
    if(!still)return toast('No clean-up is due any more.')
    if(!task)return toast('The steps could not be read: '+steps)
    quote(task)
  }
  function quote(text,files){show(true);read(false);words?words.quote(text,files):scope.start(world)}
  const unread=()=>opener.classList.toggle('unread',root.hidden&&world!=='desk'&&unreadCount(thread(),room())>0)
  const takes=()=>narrow.matches||world==='desk'?0:root.hidden?BAR:root.offsetWidth+16
  // Tells the canvas how much room is taken and fits the buttons to the window.
  function place_(){
    if(!root.isConnected)return
    stage.style.setProperty('--dock',takes()+'px')
    opener.hidden=!root.hidden
    fold.hidden=always()
    fold.title=narrow.matches?world==='desk'?'Show what is happening':'Show the canvas':'Make the conversation small'
    fold.setAttribute('aria-label',fold.title)
    stage.classList.toggle('talking',narrow.matches&&!root.hidden)
  }
  function show(next,chosen=false){
    next=next||always()
    if(next===on)return
    on=next
    root.hidden=!on
    if(chosen&&!narrow.matches)try{localStorage.setItem(SMALL,on?'0':'1')}catch{}
    place_()
    unread()
    if(on)words?.refresh()
    moved?.()
  }
  const small=()=>{try{return localStorage.getItem(SMALL)==='1'}catch{return false}}
  const refit=()=>{if(always())show(true);place_();moved?.()}
  narrow.addEventListener('change',refit)
  addEventListener('resize',refit)
  fill()
  dress()
  owed()
  answers()
  show(Boolean(talk||(narrow.matches?!work:!small())))
  return {
    // page pixels it takes from the canvas
    get taken(){return takes()},
    show,place:place_,
    leave(){stage.style.removeProperty('--dock');stage.classList.remove('talking')},
    quote,
    repoint:()=>words?.repoint(),
    refresh(){fill();dress();owed();mind.refresh();plan.refresh();unread();answers();return root.hidden?null:words?.refresh()},
    destroy(){narrow.removeEventListener('change',refit);removeEventListener('resize',refit);list?.destroy();words?.destroy()}
  }
}
