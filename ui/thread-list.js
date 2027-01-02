// The one list of who the owner talks to: Main Group, Main, then every project's PM, with the agents of the project on screen
// under it. It stands beside each conversation.
import {el,btn,icon} from './surface.js'
import {planetImage,mainFace} from './planets.js'
import {hisPlace} from './hotaru-model.js'

// Main Group first, then Main, then projects by name, each followed by the ones inside it. A loop of parents hides none.
// Leaves out Hotaru's own project.
export function threadsOf(state){
  const his=hisPlace(state).world, worlds=state.worlds.filter(w=>w.id!=='desk'&&w.id!==his&&!w.closed), ids=new Set(worlds.map(w=>w.id))
  const out=[{id:'group',name:'Main Group'},{id:'desk',name:'Main'}], seen=new Set(), byName=(a,b)=>a.name.localeCompare(b.name)
  const add=(w,inside)=>{
    if(seen.has(w.id))return
    seen.add(w.id)
    out.push(inside?{...w,inside}:w)
    for(const x of worlds.filter(x=>x.parent===w.id).sort(byName))add(x,w.name)
  }
  for(const w of worlds.filter(w=>!w.parent||w.parent===w.id||!ids.has(w.parent)).sort(byName))add(w)
  for(const w of worlds)add(w)
  const waits=new Set((state.needs||[]).map(n=>n.world))
  return out.map(w=>({...w,needs:w.id==='group'?worlds.some(x=>waits.has(x.id)):waits.has(w.id)}))
}

// What to say of a project whose folder is due for a clean-up. `due` is {since:'2026-12-27',after:'handoff'}, from the vault's check.
export function cleanupLine(due){
  const d=new Date(due.since+'T12:00:00'), day=isNaN(d)?due.since:d.toLocaleDateString(undefined,{month:'short',day:'numeric'})
  return 'Clean-up due since '+(due.after==='handoff'?'the handoff of ':due.after?.startsWith('marked ')?'it was '+due.after+' on ':'')+day
}

// The list itself. `here` is the one on screen: `desk`, `group` or a project's id. `go(id)` opens another.
// It opens scrolled to the one on screen, and redraws only when something changed. `box.under(node)` puts a node under the
// one on screen: who works there.
export function threadList(here,{state,go}){
  const box=el('nav','thread-list')
  box.setAttribute('aria-label','Conversations')
  let drawn='', extra=null
  function draw(){
    const list=threadsOf(state()), key=JSON.stringify([state().main,list.map(w=>[w.id,w.name,w.planet,w.color,w.inside,w.needs,w.cleanup?.since])])
    if(key===drawn)return
    drawn=key
    const held=box.contains(document.activeElement)?document.activeElement.dataset.world:null, at=box.scrollTop
    box.replaceChildren(...list.map(w=>{
      const b=btn(w.name,()=>w.id===here?null:go(w.id),null,'thread-pick')
      if(w.id==='desk')b.prepend(mainFace(state()))
      else if(w.id==='group')b.prepend(icon('comms',18))
      else b.prepend(planetImage(w))
      b.dataset.world=w.id
      b.title=[w.name,w.inside&&'in '+w.inside,w.needs&&'waiting for you',w.cleanup&&'clean-up due'].filter(Boolean).join(' · ')
      b.classList.toggle('needs',w.needs)
      b.classList.toggle('due',Boolean(w.cleanup))
      if(w.id===here)b.setAttribute('aria-current','page')
      return w.id===here&&extra?[b,extra]:[b]
    }).flat())
    box.scrollTop=at
    if(held)box.querySelector(`[data-world="${CSS.escape(held)}"]`)?.focus({preventScroll:true})
  }
  draw()
  requestAnimationFrame(()=>{
    const b=box.querySelector('[aria-current]')
    if(b&&b.offsetTop+b.offsetHeight>box.clientHeight)box.scrollTop=b.offsetTop-box.clientHeight/2
  })
  box.refresh=draw
  box.under=node=>{extra=node;drawn='';draw()}
  return box
}
