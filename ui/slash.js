// The list that opens when a message starts with a slash: what can be done with the agent of this conversation, and the skills
// it may use. The same for every brand. Picking a skill only puts words in the write box. Anything else after a slash is sent as it is.
import {api,el,btn,fail,when} from './surface.js'
import {working} from './crew-model.js'
import {choose,compact,compacts,modelOf,startFresh} from './seat.js'
import {terminals} from './terminals.js'
import {agentSettings} from './agent-settings.js'
import {budgets} from './budgets.js'
import {planOf} from './plan-left.js'
import {inWords,toShow} from './plan-model.js'
import {typedAfterSlash,fitting} from './slash-model.js'

const FRESH=6e4
const kept=new Map()      // agent -> {at, skills}

// `write` is the write box, `who()` its agent, `put(text)` replaces what is written.
export function slash(write,{scope,who,put}){
  const box=el('div','group-who glass slash')
  let shown=[], on=0, away=false
  box.id='slash-'+Math.random().toString(36).slice(2)
  box.hidden=true
  box.setAttribute('role','listbox')
  box.setAttribute('aria-label','What you can do here')

  function actions(a){
    const known=scope.state.agents.some(x=>x.id===a.id), awake=known&&a.session&&!['resting','failed','retired'].includes(a.state)
    const short=awake&&compacts(a), plan=toShow(planOf(scope.state,a)), later=working(a)&&'When '+a.name+' finishes'
    return [
      {name:'Model and effort',about:modelOf(a),also:'change switch',run:()=>choose(scope,a)},
      short&&{name:'Compact',about:a.compacting?'On its way':later||(a.state==='held'?'When '+a.name+' continues':'It writes down what matters, then starts fresh'),
        also:'summarize shorten',off:a.compacting||working(a)||a.state==='held',run:()=>compact(scope,a)},
      awake&&{name:'Start fresh',about:later||'A new session, from its last handoff',also:'clear new reset restart'+(short?'':' compact'),off:working(a),run:()=>startFresh(scope,a)},
      awake&&{name:'Open its terminal',about:'Its own commands work there',also:'login',run:()=>terminals(a.id)},
      known&&{name:'How full it is',about:'What fits in its conversation',also:'context tokens',run:()=>agentSettings(scope,a.id)},
      {name:'Usage left',about:plan?inWords(plan,when):'What is left of each plan',also:'limits cost plan status budgets',run:budgets}
    ].filter(Boolean)
  }
  function skills(a){
    if(!scope.state.agents.some(x=>x.id===a.id))return []
    const had=kept.get(a.id)
    if(!had||Date.now()-had.at>FRESH){
      kept.set(a.id,{at:Date.now(),skills:had?.skills||[]})
      api.skills(a.id).then(r=>{kept.set(a.id,{at:Date.now(),skills:r.skills});draw()}).catch(()=>{})
    }
    return kept.get(a.id).skills.map(s=>({...s,skill:true,run:()=>put('Use the skill `'+s.path+'`: ')}))
  }
  function pick(item){
    if(item.off)return
    if(!item.skill)put('')
    Promise.resolve(item.run()).catch(fail)
  }
  function draw(){
    const words=typedAfterSlash(write.value), a=words!=null&&!away&&who()
    shown=a?fitting([...actions(a),...skills(a)],words):[]
    on=Math.min(on,Math.max(0,shown.length-1))
    box.hidden=!shown.length
    box.replaceChildren(...shown.flatMap((item,i)=>{
      const b=btn(item.name,()=>pick(item),null,'group-tag')
      b.id=box.id+'-'+i
      b.tabIndex=-1
      b.disabled=Boolean(item.off)
      b.setAttribute('role','option')
      b.setAttribute('aria-selected',String(i===on))
      b.append(el('small','',item.about))
      if(item.about)b.title=item.about
      return item.skill&&!shown[i-1]?.skill?[el('b','','Skills'),b]:[b]
    }))
    if(box.hidden)write.removeAttribute('aria-activedescendant')
    else{
      write.setAttribute('aria-controls',box.id)
      write.setAttribute('aria-activedescendant',box.id+'-'+on)
    }
  }
  function move(by){
    on=(on+by+shown.length)%shown.length
    draw()
    box.children.length&&box.querySelector('[aria-selected=true]')?.scrollIntoView({block:'nearest'})
  }
  // a press on the list must not take focus
  box.onpointerdown=e=>e.preventDefault()
  write.addEventListener('blur',()=>{away=true;draw()})
  write.addEventListener('focus',()=>{if(away){away=false;draw()}})
  return {
    element:box,
    typed(){on=0;away=false;draw()},
    // The agent may have finished since. Not under the pointer, where a press may be on its way.
    refresh(){if(typedAfterSlash(write.value)!=null&&!box.matches(':hover'))draw()},
    // Whether the list used this key.
    key(e){
      if(box.hidden||e.isComposing)return false
      if(e.key==='ArrowDown')move(1)
      else if(e.key==='ArrowUp')move(-1)
      else if(e.key==='Enter'&&!e.shiftKey||e.key==='Tab'&&!e.shiftKey)pick(shown[on])
      else if(e.key==='Escape'){away=true;draw();e.stopPropagation()}
      else return false
      e.preventDefault()
      return true
    }
  }
}
