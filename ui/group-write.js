// Where the owner writes in Main Group: one line, as in any group chat. Only those it tags with an @ receive it, and a reply
// goes to whoever wrote the message it answers.
import {api,el,btn,input,toast,fail} from './surface.js'
import {people,typing,found,hint,mentions,goesTo,route,lateFor} from './group-model.js'
import {face} from './group-message.js'

// `cards` gives the cards as they are now; `sent` brings them up to date after a line is sent.
export function writing(scope,{cards,sent}){
  const box=el('form','group-write'), list=el('div','group-who glass'), bar=el('div','group-bar glass'), to=el('div','group-replying glass')
  const text=input('Message Main. @ tags a project or everyone','textarea'), says=el('small','group-hint')
  const send=btn('Send',()=>go(),'send','icon-only primary'), tag=btn('Tag someone',()=>at(),null,'icon-only group-at-key')
  let reply=null
  tag.textContent='@'
  text.rows=1
  text.className='group-field'
  list.setAttribute('role','listbox')
  list.setAttribute('aria-label','Who to tag')
  bar.append(tag,text,send)
  box.append(list,to,bar,says)
  const everyone=()=>people(cards(),scope.state)
  // Who gets the line as it stands: those tagged, and whoever wrote the message it replies to.
  const chosen=all=>[...new Set([...(reply?[reply.card.world]:[]),...mentions(text.value,all)])]
  function draw(){
    const all=everyone(), name=typing(text.value,all), ready=all.filter(p=>p.ready)
    const named=name==null?[]:found(all,name)
    const every=btn('Everyone',()=>put('everyone'),null,'group-tag')
    every.append(el('small','',ready.length+' can read it now'))
    list.hidden=name==null||(!named.length&&!'everyone'.startsWith(name.toLowerCase()))
    list.replaceChildren(...(ready.length>1&&'everyone'.startsWith((name||'').toLowerCase())?[every]:[]),...named.map(p=>{
      const b=btn(p.name,
        ()=>p.ready?put(p.name):p.note==='Needs your help'?scope.answer({kind:'failed',agent:p.lead}):p.id==='desk'?scope.talk('desk'):
          p.note==='No lead yet'?scope.start(p.id):scope.talk(p.id),null,'group-tag')
      b.prepend(face(p.id,scope.state))
      b.append(el('small','',p.note))
      return b
    }))
    to.hidden=!reply
    if(reply){
      const off=btn('Stop replying',()=>{reply=null;draw();text.focus()},'close','icon-only')
      const words=el('div','group-quote')
      words.append(el('b','',reply.card.name),el('span','',reply.item.text))
      to.replaceChildren(words,off)
    }
    const ids=chosen(all), home=reply?.card.world
    says.textContent=text.value.trim()||reply?hint(ids,all,reply&&ids.every(id=>id===home)?reply.card.name:null):''
  }
  // Puts a name in place of the one being typed.
  function put(name){
    const typed=typing(text.value,everyone())
    text.value=text.value.slice(0,text.value.length-(typed==null?0:typed.length+1))+'@'+name+' '
    grow()
    draw()
    text.focus()
  }
  function at(){
    if(typing(text.value,everyone())==null)text.value+=(text.value&&!/\s$/.test(text.value)?' ':'')+'@'
    draw()
    text.focus()
  }
  async function go(){
    const words=text.value.trim()
    if(!words){text.focus();return}
    const all=everyone(), ids=goesTo(words,all,Boolean(reply)), home=reply?.card.world, way=reply?route(reply.item,reply.settled):null
    const others=way==='post'?[...new Set([home,...ids])]:way?ids.filter(id=>id!==home):ids
    let done=false
    box.inert=true
    try{
      if(way==='decide')await api.decide(reply.item.entry,null,words)
      if(way==='report')await api.reportAnswer(reply.item.entry,words)
      if(!way||way==='post'||others.length)await api.groupPost({text:words,projects:others.filter(id=>id!=='desk'),main:others.includes('desk'),
        ...(way==='post'?{reply:reply.item.entry}:{})})
      done=true
      text.value=''
      reply=null
      grow()
      draw()
    }catch(err){fail(err)}
    finally{box.inert=false}
    await sent()
    const late=done&&lateFor(everyone().filter(p=>p.id===home||ids.includes(p.id)))
    if(late)toast(late)
    text.focus()
  }
  const grow=()=>{text.style.height='auto';text.style.height=Math.min(text.scrollHeight,140)+'px'}
  text.oninput=()=>{grow();draw()}
  text.onkeydown=e=>{
    if(e.isComposing)return
    const name=typing(text.value,everyone())
    if((e.key==='Enter'||e.key==='Tab')&&name!=null&&!list.hidden){
      // the first name that fits what is typed; a bare @ picks nobody
      const all=everyone(), first=found(all,name).find(p=>p.ready), every='everyone'.startsWith(name.toLowerCase())&&all.filter(p=>p.ready).length>1
      e.preventDefault()
      if(name&&(first||every))put(first?first.name:'everyone')
    }else if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();go()}
    else if(e.key==='Escape'&&reply){reply=null;draw()}
    else if(e.key==='Escape')text.blur()
  }
  box.onsubmit=e=>e.preventDefault()
  // a press on the list must not take focus
  list.onpointerdown=e=>e.preventDefault()
  draw()
  return {element:box,refresh:()=>{if(!list.matches(':hover'))draw()},reply:x=>{reply=x;draw();text.focus()}}
}
