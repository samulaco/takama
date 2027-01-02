// What agents found while exploring, each drawn small as it would sit on the canvas.
// The owner tries one on the canvas, asks for more of it, or sets it aside.
import {api,el,btn,row,grow,label,input,select,toast,fail,safeColor,basename,when} from './surface.js'
import {thumbnail,kindOf} from './files.js'
import {toneOf} from './objects.js'
import {titleOf} from './diagram-model.js'
import {styleOf} from './board-model.js'

// A still picture of a proposal, without its scripts or controls.
function miniature(nodes,open,title){
  const box=btn(title,open,null,'mini')
  box.replaceChildren()
  box.setAttribute('aria-label','Open '+title)
  const solid=nodes.filter(n=>n.w&&n.h)
  if(!solid.length) return box
  const left=Math.min(...solid.map(n=>n.x)), top=Math.min(...solid.map(n=>n.y))
  const w=Math.max(...solid.map(n=>n.x+n.w))-left, h=Math.max(...solid.map(n=>n.y+n.h))-top
  const plane=el('span','mini-plane')
  box.style.aspectRatio=String(Math.max(.62,Math.min(2.6,w/h)))
  const item=(n,cls)=>{
    const out=el('span','mini-item '+cls)
    Object.assign(out.style,{left:n.x-left+'px',top:n.y-top+'px',width:n.w+'px',height:n.h+'px'})
    plane.append(out)
    return out
  }
  for(const n of solid){
    if(n.kind==='file'&&kindOf(n.path)==='image'){
      const tile=item(n,''), s=styleOf(n.look)
      for(const [k,v] of [['filter',s.filter],['tint',s.tint],['tint-by',s.tintOpacity],['frame',s.transform]]) tile.style.setProperty('--look-'+k,v)
      tile.append(thumbnail(n.path))
    }else if(n.kind==='palette'){
      const tile=item(n,'tones')
      for(const c of n.items){const i=el('i','');i.style.setProperty('--tone',safeColor(c));tile.append(i)}
    }else if(n.kind==='panel'){
      const tile=item(n,'rows')
      for(const c of n.controls){
        const line=el('i',''), v=n.values?.[c.id]
        if(c.type==='slider') line.style.setProperty('--at',(v-c.min)/(c.max-c.min)*100+'%')
        tile.append(el('span','',c.label),line)
      }
    }else if(n.kind==='text') item(n,'plain').textContent=n.text
    else item(n,'words').textContent=n.text||n.items?.map(titleOf).join(' → ')||n.title||basename(n.path)
  }
  box.append(plane)
  const scale=()=>{
    const k=Math.min(box.clientWidth/w,box.clientHeight/h)
    plane.style.transform=`translate(${(box.clientWidth-w*k)/2}px,${(box.clientHeight-h*k)/2}px) scale(${k})`
  }
  new ResizeObserver(scale).observe(box)
  return box
}

// How often one agent explores by itself.
export function pace(agent,data,changed){
  const box=el('section','pace'), state={on:false,every:180,per_day:4,...data.explorers?.[agent.id]}
  const toggle=el('button','switch')
  toggle.type='button'
  toggle.setAttribute('role','switch')
  toggle.append(el('span','','Keep exploring in the background'),el('i',''))
  const status=label('')
  const save=async()=>{
    const {explorers}=await api.explore({agent:agent.id,on:state.on,every:state.every,per_day:state.per_day})
    data.explorers={...data.explorers,...explorers}
    Object.assign(state,explorers[agent.id])
    draw()
    changed?.()
  }
  toggle.onclick=()=>{state.on=!state.on;save().catch(err=>{state.on=!state.on;draw();fail(err)})}
  const pick=(items,key,title)=>select(items,state[key],v=>{state[key]=Number(v);return save()},title)
  const every=pick([[60,'Every hour'],[180,'Every 3 hours'],[360,'Every 6 hours'],[720,'Every 12 hours']],'every','How often')
  const most=pick([[2,'At most 2 a day'],[4,'At most 4 a day'],[8,'At most 8 a day']],'per_day','How many a day')
  const choices=row(every,most)
  function draw(){
    toggle.setAttribute('aria-checked',String(state.on))
    choices.hidden=!state.on
    status.textContent=state.exploring?'Exploring now: '+state.lens:!state.on?'Each exploration is one turn on this agent’s plan.':
      state.why?state.why[0].toUpperCase()+state.why.slice(1)+'.'+(state.today?' '+state.today+' today.':''):'Goes out within a minute.'
  }
  box.append(toggle,choices,row(status,grow(),btn('Explore now',async()=>{
    const {explorers}=await api.explore({agent:agent.id,now:true})
    Object.assign(state,explorers[agent.id])
    draw()
    toast(agent.name+' is off exploring')
    changed?.()
  },'explore')))
  draw()
  return box
}

let explorersOpen=false
// The list of discoveries with one status, under the agents that are out exploring and the switch that sends each one.
export function discoveries(wrap,{scope,data,go,contact,status:shown,title}){
  const agentOf=id=>scope.state.agents.find(a=>a.id===id)
  const out=Object.entries(data.explorers||{}).filter(([,x])=>x.on||x.exploring)
  const roam=el('div','roam')
  for(const [id,x] of out){
    const a=agentOf(id)
    if(!a) continue
    const dot=el('i','presence'+(x.exploring?' busy':x.why&&!/^next/.test(x.why)?' asleep':''))
    dot.style.setProperty('--tone',toneOf(id,data.profiles))
    roam.append(row(dot,el('b','',a.name),el('span','',x.exploring?x.lens:x.why||'about to go out')))
  }
  const list=el('div','found'), items=data.experiments.filter(e=>e.status===shown)
  for(const e of items){
    const a=agentOf(e.agent), tone=toneOf(e.agent,data.profiles), tile=el('article','discovery')
    const open=()=>go('canvas',e.world,e.status==='kept'?{}:{experiment:e})
    const dot=el('i','presence')
    dot.style.setProperty('--tone',tone)
    const by=el('div','by')
    by.append(dot,el('span','',[a?.name||'An agent',title(e.world),when(e.at)].join(' · ')))
    const from=data.experiments.find(o=>o.id===e.from)
    tile.append(e.nodes.length?miniature(e.nodes,open,e.title):'',el('h3','',e.title),el('p','',e.text),by)
    if(e.interest_title) tile.append(label([e.interest_title,e.skill].filter(Boolean).join(' · ')))
    if(from) tile.append(label('Grew from “'+from.title+'”'))
    if(e.sources?.length) tile.append(label('From '+e.sources.map(basename).join(', ')))
    if(e.reason) tile.append(label('You said: '+e.reason))
    const actions=el('div','line wrap')
    const decide=async(status,reason='')=>{
      await api.saveSpace({world:e.world,experiment:e.id,status,...(reason?{reason}:{})})
      e.status=status
      tile.remove()
      if(!list.childElementCount) nothing()
    }
    const aside=()=>{
      const why=input('What was missing? (optional)'), done=()=>decide('dismissed',why.value.trim()).catch(fail)
      why.onkeydown=k=>{if(k.key==='Enter') done()}
      actions.replaceChildren(row(why,btn('Set aside',done,'check')))
      actions.firstChild.classList.add('grow')
      why.focus()
    }
    actions.append(btn(e.status==='kept'?'Open canvas':'Try on the canvas',open,'canvas','pill'+(e.status==='open'?' primary':'')),
      btn('Go further',()=>contact(a,`Take “${e.title}” (${e.id}) further with propose_space, from that discovery: `),'next'),
      e.status==='open'?btn('Set aside',aside):btn('Bring back',()=>decide('open')))
    tile.append(actions)
    list.append(tile)
  }
  function nothing(){
    const empty=el('div','empty')
    empty.append(el('h2','',shown==='open'?'Nothing new yet':shown==='kept'?'Nothing kept yet':'Nothing set aside'))
    if(shown==='open') empty.append(label(out.length?'Agents are looking. What they find appears here.':
      'Let an agent explore under Who explores. What it finds appears here.'))
    list.replaceWith(empty)
  }
  const able=scope.state.agents.filter(a=>!a.retired&&a.state!=='retired'&&!['hermes','gemini'].includes(a.provider))
  const who=el('details','explorers')
  who.open=explorersOpen
  who.ontoggle=()=>{explorersOpen=who.open}
  who.append(el('summary','','Who explores'),...able.map(a=>{
    const one=el('div','explorer')
    one.append(el('b','',a.name+' · '+title(a.world||'desk')),pace(a,data))
    return one
  }))
  wrap.replaceChildren(...(roam.childElementCount?[roam]:[]),...(able.length?[who]:[]),list)
  if(!items.length) nothing()
}
