// Usage: what is left of each plan, how full each agent's conversation is, and the limits on agents. Nothing is estimated:
// a missing figure reads "Not reported".
import {api,el,btn,row,label,grow,modal,when,projectName} from './surface.js'
import {pace} from './discover.js'
import {dollars} from './hotaru-model.js'
import {limits,LOW,resetWords} from './plan-model.js'

const model=window.TAKAMA_MODEL
const NONE='Not reported'
const known=n=>Number.isFinite(n)
const plural=(n,one)=>n+' '+one+(n===1?'':'s')

// A thin bar with the numbers beside it, or only the words when there is no maximum. `high` marks one to watch.
function meter(name,used,max,text,high=used/max>=.9){
  const box=el('div','stat')
  box.append(row(el('span','',name),grow(),el('span','muted',text)))
  if(known(used)&&known(max)&&max>0){
    const bar=el('div','meter')
    bar.setAttribute('role','meter')
    bar.setAttribute('aria-label',name)
    bar.setAttribute('aria-valuemin','0')
    bar.setAttribute('aria-valuemax',String(max))
    bar.setAttribute('aria-valuenow',String(used))
    bar.setAttribute('aria-valuetext',text)
    const fill=el('i','')
    fill.style.width=Math.min(100,Math.max(0,used/max*100))+'%'
    if(high)bar.classList.add('high')
    bar.append(fill)
    box.append(bar)
  }
  return box
}
const fact=(name,value,missing)=>{
  const out=row(el('span','',name),grow(),el('span',missing?'muted':'',value))
  out.classList.add('fact')
  return out
}
const section=(name,...items)=>{
  const box=el('section','tools-block stack')
  box.append(el('h3','',name),...items.filter(Boolean))
  return box
}

export async function budgets(){
  const box=modal('Usage','tools budgets')
  let state, data, shown=''
  const title=w=>projectName(state,w)
  const agent=id=>state.agents.find(a=>a.id===id)

  // What is left of each brand's plan. Hermes counts calls instead.
  function brandBlock(){
    const rows=model.brandRows(state.roster)
    if(!rows.length)return section('Plans',label('No brand information yet. Open Brands to check.'))
    const items=rows.map(b=>{
      const item=el('div','tools-row stack')
      item.append(row(el('b','',b.name),grow(),el('span','muted',b.cost)))
      if(b.provider==='hermes'){
        const hermes=state.agents.find(a=>a.provider==='hermes'&&a.hermes_budget)?.hermes_budget
        item.append(fact('Calls left today',hermes?String(hermes.today):NONE,!hermes))
        if(hermes)item.append(fact('Calls left for this task',String(hermes.left)))
      }else if(b.money)item.append(meter('Today',b.money.spent,b.money.limit,dollars(b.money.spent)+' of '+dollars(b.money.limit)),
        label('Change the daily amount on Hotaru’s moon, under Provider.'))
      else{
        const reading=state.plan_usage?.[b.provider], all=limits(reading)
        for(const l of all)item.append(meter(l.name,l.left,100,l.left+'% left',l.left<=LOW),
          label(resetWords(l,when)))
        if(!all.length)item.append(fact('What is left',NONE,true))
        else if(known(reading.at))item.append(label('Updated '+when(reading.at*1000)+'.'))
      }
      if(b.paid&&!b.money&&b.provider!=='hermes')item.append(fact('Spending limit',NONE,true))
      if(!b.ready&&b.detail)item.append(label(b.detail))
      return item
    })
    return section('Plans',...items)
  }

  function contextBlock(){
    const items=state.agents.map(a=>{
      const context=a.context
      const item=el('div','tools-row stack')
      if(!known(context?.tokens)||!known(context?.window)||context.window<=0){
        item.append(fact(a.name,NONE,true))
      }else{
        const percent=Math.round(context.tokens/context.window*100)
        item.append(meter(a.name,context.tokens,context.window,
          percent+'% · '+context.tokens.toLocaleString()+' of '+context.window.toLocaleString()+' tokens'))
        if(context.estimate)item.append(label('Window size assumed; fill is an estimate.'))
        if(context.stale)item.append(label('Older reading; the latest turn was not measured.'))
        if(known(context.measured_at))item.append(label('Last measured '+when(context.measured_at*1000)+'.'))
      }
      return item
    })
    return section('Agent context',label('What each agent holds in its current session. Separate from plan usage.'),
      ...(items.length?items:[label('No agents yet.')]))
  }

  function runningBlock(){
    const live=state.live
    if(!live)return section('Agents running',label(NONE))
    const items=[meter('In all',live.alive,live.cap,live.alive+' of '+live.cap),
      label(plural(live.working,'agent')+' working now, '+live.awake+' awake. Sleeping agents still count.')]
    const here=Object.entries(live.per_world||{}).filter(([w,e])=>w!=='desk'&&e.alive)
    for(const [w,e] of here)items.push(meter(title(w),e.alive,e.cap,e.alive+' of '+e.cap))
    items.push(meter('Automatic starts this hour',live.starts_this_hour,live.starts_cap,
      live.starts_this_hour+' of '+live.starts_cap))
    if(live.next_start_at)items.push(label('The next one is free at '+when(live.next_start_at)+'.'))
    return section('Agents running',...items)
  }

  function pausedBlock(reload){
    const held=state.agents.filter(a=>a.state==='held'&&a.hold==='budget')
    if(!held.length)return null
    const items=held.map(a=>{
      const line=row(el('span','',a.name),label(title(a.world||'desk')),grow(),
        btn('Let it continue',async()=>{
          if(!confirm('Release '+a.name+' in '+title(a.world||'desk')+' and let it continue?'))return
          await api.release(a.id)
          await reload()
        }))
      line.classList.add('wrap')
      return line
    })
    return section('Used its turns',label('These agents hit their turn limit and wait for you.'),...items)
  }

  function exploreBlock(){
    const entries=Object.entries(data?.explorers||{}).filter(([id,x])=>x.on&&agent(id))
    if(!entries.length)return null
    const items=entries.map(([id,x])=>{
      const a=agent(id)
      const item=el('div','tools-row stack')
      item.append(meter(a.name,x.today||0,x.per_day,(x.today||0)+' of '+x.per_day+' today'),
        label('Every '+(x.every>=60?plural(Math.round(x.every/60),'hour'):x.every+' minutes')+'. Each one is a turn on its plan.'))
      const more=el('details')
      more.append(el('summary','','Change'),pace(a,data))
      item.append(more)
      return item
    })
    return section('Exploring in the background',...items)
  }

  // Redraws only after a real change, and never while a menu in it is in use.
  async function draw(force){
    const [s,space]=await Promise.all([api.state(),api.space('desk').catch(()=>null)])
    if(!box.isConnected)return
    state=s
    data=space
    const next=JSON.stringify([s.roster,s.plan_usage,s.live,s.agents.map(a=>[a.id,a.name,a.state,a.hold,a.hermes_budget,a.context]),s.worlds.map(w=>w.name),
      space?.explorers,Math.floor(Date.now()/6e4)])
    if(!force&&next===shown)return
    if(!force&&box.contains(document.activeElement)&&document.activeElement.matches('select,summary,input'))return
    shown=next
    box.replaceChildren(
      ...[brandBlock(),contextBlock(),runningBlock(),pausedBlock(()=>draw(true)),exploreBlock()].filter(Boolean))
  }
  api.askPlans().catch(()=>{}).then(()=>setTimeout(()=>{if(box.isConnected)draw(false).catch(()=>{})},1200))
  await draw(true)
  const timer=setInterval(()=>{
    if(!box.isConnected)return clearInterval(timer)
    if(document.hidden)return
    draw(false).catch(()=>{})
  },5000)
}
