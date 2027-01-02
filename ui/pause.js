// Pausing one worker: it finishes the turn it is in, then nothing wakes it until it is resumed.
import {api,btn,icon,toast} from './surface.js'

// Held by the owner or its lead. A hold from a budget or an uncertain turn is reviewed under Waiting for you instead.
export const paused=a=>a?.state==='held'&&['robin','pm'].includes(a.hold)
export const pausable=a=>Boolean(a)&&a.role==='worker'&&!a.retired&&!['resting','stopped','failed','retired'].includes(a.state)&&(a.state!=='held'||paused(a))

// A button for the agent `of()` returns now. Small, it shows only its icon.
export function pauseButton(scope,of,{small=false,then=()=>{}}={}){
  const b=btn('Pause',async()=>{
    const a=of(), stop=!paused(a)
    if(!pausable(a))return
    const {state}=await (stop?api.workerPause(a.id):api.workerResume(a.id))
    if(state)scope.refresh(state)
    draw()
    then()
    toast(!stop?a.name+' can work again.':a.busy?a.name+' finishes this turn, then stays paused.':a.name+' is paused. Messages wait until you resume it.')
  },'pause',small?'icon-only':'pill')
  let sig
  function draw(){
    const a=of(), on=pausable(a), now=JSON.stringify([on,a?.name,paused(a)])
    if(now===sig)return
    sig=now
    b.hidden=!on
    if(!on)return
    const word=paused(a)?'Resume':'Pause'
    b.title=word+' '+a.name
    b.setAttribute('aria-label',b.title)
    b.firstChild.replaceWith(icon(paused(a)?'play':'pause'))
    if(!small)b.lastChild.textContent=word
  }
  draw()
  return {element:b,refresh:draw}
}
