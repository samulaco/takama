// Who shares this canvas, and what each of them is doing. A press goes to what they touched last.
import {el,when} from './surface.js'
import {toneOf} from './objects.js'
import {doing,working} from './crew-model.js'

const RECENT=10*60e3
// Whether an agent is on this canvas now, and the words for it.
export function presence(a,{board,needs,last,now=Date.now()}){
  const look=a.looking, here=Boolean(look&&look.board===board&&now-Date.parse(look.at)<RECENT)
  const is=doing(a,needs), at=here&&is.tone==='busy'
  return {here:at,tone:is.tone,text:at?(look.making?'Working on this canvas':'Reading this canvas')
    :is.text+(last?' · changed something here '+when(last.at).toLowerCase().replace(/^(\d)/,'at $1'):'')}
}
// Whoever is at work in a project, for the pointers on a board: what each is doing, and whether it is on this one.
export function companyOf(state,world,board,ids){
  return state.agents.filter(a=>(ids?ids.includes(a.id):a.world===world)&&!a.retired&&a.state!=='stopped'&&working(a)&&!a.waiting_on)
    .slice(0,5).map(a=>({id:a.id,text:doing(a).text,here:a.looking?.board===board&&Date.now()-Date.parse(a.looking.at)<RECENT}))
}
export function hereRow(stage,{scope,world,board,profiles,focus,exists}){
  const row=el('div','here-row glass'), last=new Map()
  row.setAttribute('role','group')
  row.setAttribute('aria-label','Who is here')
  let sig=''
  function draw(){
    const s=scope.state, needs=new Set(s.needs.map(n=>n.agent))
    const team=s.agents.filter(a=>a.world===world&&a.role!=='main'&&!a.retired&&a.state!=='stopped')
      .map(a=>({a,is:presence(a,{board,needs,last:last.get(a.id)})}))
      .sort((x,y)=>Number(y.is.here)-Number(x.is.here)||Number(y.is.tone==='busy')-Number(x.is.tone==='busy'))
    row.hidden=!team.length
    const now=JSON.stringify(team.map(({a,is})=>[a.id,a.name,is,toneOf(a.id,profiles()),last.get(a.id)?.at]))
    if(now===sig)return
    sig=now
    const held=row.contains(document.activeElement)?document.activeElement.dataset.agent:null
    row.replaceChildren(...team.slice(0,7).map(({a,is})=>{
      const b=el('button','here-one '+is.tone+(is.here?' here':'')), tip=el('span','here-tip')
      b.type='button'
      b.dataset.agent=a.id
      b.style.setProperty('--tone',toneOf(a.id,profiles()))
      b.setAttribute('aria-label',a.name+', '+is.text)
      b.title=a.name+' · '+is.text
      tip.append(el('b','',a.name),el('span','',is.text))
      b.append(el('i',''),tip)
      b.onclick=()=>{
        const ids=(last.get(a.id)?.ids||[]).filter(exists)
        ids.length?focus(ids):scope.contact(a)
      }
      return b
    }))
    if(held)row.querySelector(`[data-agent="${held}"]`)?.focus({preventScroll:true})
  }
  stage.append(row)
  return {element:row,refresh:draw,
    edits(list){for(const e of list)if(e.by&&e.ids?.length&&!(last.get(e.by)?.at>e.at))last.set(e.by,{at:e.at,ids:e.ids});draw()}}
}
