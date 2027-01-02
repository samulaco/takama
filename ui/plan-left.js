// How much is left of the plan an agent runs on, beside its model: a small ring and a number, with words where there is room.
import {el,svgEl,when} from './surface.js'
import {budgets} from './budgets.js'
import {forModel,inFull,inWords,limits,LOW,toShow} from './plan-model.js'

const ROUND=2*Math.PI*6
export const planOf=(state,a)=>forModel(limits(state.plan_usage?.[a?.provider]),a?.model)

// The button for the agent `of()` names. Hidden while its brand reports nothing.
export function planButton(scope,of){
  const b=el('button','plan-chip'), number=el('b',''), words=el('span',''), ring=svgEl('svg',{viewBox:'0 0 16 16',width:16,height:16,'aria-hidden':'true'})
  const part=(cls,more={})=>svgEl('circle',{class:cls,cx:8,cy:8,r:6,...more},ring)
  part('plan-all')
  const rest=part('plan-rest',{transform:'rotate(-90 8 8)'})
  b.type='button'
  b.append(ring,number,words)
  b.onclick=()=>budgets()
  let sig
  function refresh(){
    const a=of(), all=planOf(scope.state,a), first=toShow(all)
    b.hidden=!first
    if(!first)return
    const said=inWords(first,when), full=inFull(all,when), now=said+full+a.id
    if(now===sig)return
    sig=now
    number.textContent=first.left+'%'
    words.textContent=said
    rest.setAttribute('stroke-dasharray',ROUND*first.left/100+' '+ROUND)
    b.classList.toggle('low',first.left<=LOW)
    b.title='The plan '+a.name+' runs on. '+full
    b.setAttribute('aria-label',b.title)
  }
  refresh()
  return {element:b,refresh}
}
