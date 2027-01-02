// Which model an agent thinks with and how hard: their names, a small button for them, and the window where they change.
import {api,el,btn,label,modal,row,grow,select,sheet,toast,when} from './surface.js'
import {working} from './crew-model.js'
import {dollars} from './hotaru-model.js'

const FRESH=6e4
let known=null, asked=0, asking=null
// Choices just made, shown at once: the host names a new model only after the agent has started.
const chosen=new Map(), SETTLE=15e3
const chips=new Map()     // the buttons on the page -> what draws each again
const redraw=()=>chips.forEach((draw,b)=>b.isConnected?draw():chips.delete(b))
function current(a){
  const c=chosen.get(a.id)
  if(!c)return a
  if(Date.now()>c.until||a.provider===c.provider&&(a.model||'')===c.model&&(a.effort||'')===c.effort){chosen.delete(a.id);return a}
  return {...a,provider:c.provider,model:c.model,effort:c.effort}
}
// What each brand offers on this Mac, asked again after a minute.
export async function brands(){
  if(known&&Date.now()-asked<FRESH)return known
  asking??=api.providers().then(r=>{known=r.providers;asked=Date.now();return known}).finally(()=>{asking=null})
  return asking
}
const short=p=>(p?.label||'').split(' (')[0]
// A brand's models for a menu, the newest of each kind first.
export const modelItems=p=>(p.models||[]).map(m=>m.older?[m.id,m.label,'Earlier models']:[m.id,m.label])
const said=id=>id&&id.length<14&&/^[a-z]+$/.test(id)?id[0].toUpperCase()+id.slice(1):id
function modelName(a,list=known){
  const brand=list?.find(p=>p.id===a.provider), id=a.model||brand?.default_model
  return id?brand?.models?.find(m=>m.id===id)?.label||said(id):(short(brand)||said(a.provider))
}
// The effort levels a model takes, as its brand lists them. Without a model, those the brand's models share.
export const levels=(p,model)=>(model?p?.models?.find(m=>m.id===model)?.efforts:p?.efforts)||[]
export const levelName=id=>id==='xhigh'?'Extra high':id[0].toUpperCase()+id.slice(1)
const thinks=a=>modelName(a)+(a.effort?' · '+levelName(a.effort):'')
export const modelOf=a=>thinks(current(a))
export function modelButton(scope,of){
  const b=el('button','model-chip'), name=el('span','')
  b.type='button'
  b.append(name)
  let sig
  function draw(){
    const real=of(), a=real&&current(real)
    b.hidden=!a||a.provider==='hermes'&&a.role!=='main'
    if(b.hidden)return
    const now=JSON.stringify([a.id,a.provider,a.model,a.effort,Boolean(known)])
    if(now===sig)return
    sig=now
    name.textContent=thinks(a)
    b.title='Change the model and effort of '+a.name
    b.setAttribute('aria-label',b.title+', now '+name.textContent)
  }
  b.onclick=()=>choose(scope,of())
  chips.set(b,draw)
  draw()
  brands().then(draw).catch(()=>{})
  return {element:b,refresh:draw}
}
// Whether a brand can be this agent's. Some are for Hotaru alone, and Hermes as Main has its own window.
export const fits=(p,a)=>p.id!=='hermes'&&(a.role==='worker'||p.id!=='gemini')&&
  (!p.roles||p.roles.includes(a.role)||p.roles.includes('resident')&&['hotaru','agt_hotaru'].includes(a.id))
// What Hotaru may spend in a day on a brand that is paid by use. The host stops at it.
const DAILY=[.25,.5,1,2,5,10,20]
function daily(money){
  const amounts=[...new Set([...DAILY,money.limit])].sort((x,y)=>x-y)
  const line=row(select(amounts.map(n=>[n,'Up to '+dollars(n)+' a day']),money.limit,async n=>{
    await api.explore({resident:'hotaru',daily:Number(n)})
    toast('Hotaru can use up to '+dollars(Number(n))+' a day.')
  },'Most he can use in a day'),label(dollars(money.spent)+' used today'))
  line.classList.add('model-money')
  return line
}
export async function choose(scope,a,then=()=>{}){
  const box=modal('Model for '+a.name,'models'), note=label('Looking at what is on this Mac…')
  box.append(note)
  const list=(await brands()).filter(p=>fits(p,a))
  if(!box.isConnected)return
  let pick={provider:a.provider,model:a.model||list.find(p=>p.id===a.provider)?.default_model||'',effort:a.effort||''}
  const first=JSON.stringify(pick), had=pick, use=btn('Use this model',change,null,'pill primary')
  // It may finish, or start on something, while this window is open.
  const busy=()=>working(a.choose?a:scope.state.agents.find(x=>x.id===a.id)||a)
  function ready(){
    use.disabled=busy()||JSON.stringify(pick)===first
    const says=a.choose?'You can change it later. '+a.name+' keeps everything.':busy()?a.name+' is working. Change its model when it finishes.':
      a.name+' keeps this conversation and starts fresh from its handoff the next time you write.'
    if(note.textContent!==says)note.textContent=says
  }
  const NONE='-', menus=new Map()
  const sets=list.map(p=>{
    const set=el('fieldset','model-set')
    const found=scope.state.roster?.find(r=>r.provider===p.id), shut=found?.ready===false
    // a brand without a default decides for itself
    const all=[...(p.default_model?[]:[['','Its own choice']]),...modelItems(p)]
    if(p.id===a.provider&&a.model&&!all.some(([id])=>id===a.model))all.unshift([a.model,a.model])
    // Only the brand in use shows a model; choosing in another menu moves the agent to that brand.
    const menu=select([[NONE,'Choose a model'],...all],NONE,id=>{if(id!==NONE)pick={provider:p.id,model:id,effort:pick.effort};mark()},short(p)+' models')
    menu.options[0].hidden=true
    menu.disabled=shut
    menus.set(p.id,menu)
    set.append(el('legend','',short(p)),menu)
    if(p.note)set.append(label(p.note))
    if(found?.money)set.append(daily(found.money))
    if(shut)set.append(label(found.detail||'Not ready on this Mac. See Brands in the menu.'))
    return set
  })
  // Hermes has its own window, with its costs
  if(a.role==='main'&&known?.some(p=>p.id==='hermes')){
    const set=el('fieldset','model-set')
    set.append(el('legend','','Hermes'),btn('Use Hermes',()=>scope.start('desk','hermes'),'next'),
      label('Text only: it has no tools and opens no files. Each request is paid, and you approve it first.'))
    sets.push(set)
  }
  // Under the chosen model, when it takes effort levels. A level the model does not have goes back to the default.
  const effort=el('div','model-effort')
  function drawEffort(menu){
    const all=levels(list.find(p=>p.id===pick.provider),pick.model).map(l=>l.id)
    if(pick.effort&&!all.includes(pick.effort)&&(pick.provider!==had.provider||pick.model!==had.model||!all.length))pick={...pick,effort:''}
    if(pick.effort&&!all.includes(pick.effort))all.push(pick.effort)
    if(!menu||!all.length)return effort.remove()
    const about=levels(list.find(p=>p.id===pick.provider),pick.model).find(l=>l.id===pick.effort)?.about
    const which=select([['','Default'],...all.map(id=>[id,levelName(id)])],pick.effort,id=>{pick={...pick,effort:id};mark()},'Effort')
    which.disabled=menu.disabled
    effort.replaceChildren(row(label('Effort'),which),label((about?about+'. ':'')+'More effort is usually slower and uses more of your plan.'))
    menu.after(effort)
  }
  function mark(){
    for(const [id,menu] of menus){
      menu.value=id===pick.provider?pick.model:NONE
      menu.classList.toggle('chosen',id===pick.provider)
    }
    const typing=effort.contains(document.activeElement)
    drawEffort(menus.get(pick.provider))
    if(typing)effort.querySelector('select')?.focus()
    ready()
  }
  async function change(){
    const res=await seat(a,pick)
    chosen.set(a.id,{...pick,until:Date.now()+SETTLE})
    // then the buttons follow the host again
    const show=()=>{redraw();then()}
    setTimeout(show,SETTLE+50)
    sheet.close()
    if(res?.state)scope.refresh(res.state)
    show()
    toast(a.name+' now uses '+modelName({...a,...pick})+(pick.effort?' with '+levelName(pick.effort).toLowerCase()+' effort':'')+'.')
  }
  box.replaceChildren(...sets,row(note,grow(),use))
  mark()
  const watch=setInterval(()=>box.isConnected&&use.isConnected&&sheet.open?ready():clearInterval(watch),1000)
}
// Puts an agent on another model, stopping it first where the host needs that. Hotaru, not awake yet, keeps the choice himself.
async function seat(a,{provider,model,effort}){
  if(a.choose)return a.choose(provider,model||null,effort||null)
  if(a.role==='main'){
    if(!['resting','failed'].includes(a.state))await api.stopAgent(a.id)
    return api.startMain(provider,model||null,effort||null)
  }
  try{return await api.setSeat(a.id,provider,model||null,effort||null)}
  catch(err){
    if(err.status!==409||a.asleep||!/must be resting/.test(err.message))throw err
    await api.stopAgent(a.id)
    return api.setSeat(a.id,provider,model||null,effort||null)
  }
}
// Whether an agent can write down what matters before a fresh start. Hermes in Main has no file to write in.
export const compacts=a=>'compacting' in a&&Boolean(a.handoff)
export async function compact(scope,a){
  const res=await api.compact(a.id)
  if(res?.state)scope.refresh(res.state)
  toast(a.name+' is writing down what matters. Then it starts fresh.')
}
// A fresh session with the same model, for an agent whose conversation is long or has gone off course.
export function startFresh(scope,a){
  const written=a.handoff?.written_at
  modal('Start '+a.name+' fresh','models').append(
    el('p','',(written?'It goes on from its handoff (last written: '+when(written)+'). What is not written there it no longer remembers.':
      'It has written no handoff yet, so it no longer remembers what you talked about.')+' This conversation stays here.'),
    row(grow(),btn('Start fresh',async()=>{
      const res=await seat(a,a)
      sheet.close()
      if(res?.state)scope.refresh(res.state)
      toast(a.role==='main'?a.name+' is starting fresh.':a.name+' starts fresh when you write to it.')
    },null,'pill primary')))
}
