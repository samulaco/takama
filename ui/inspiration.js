// Each agent's collection: source material, pins and lines of inquiry.
import {api,el,btn,row,select,input,basename,when} from './surface.js'
import {thumbnail,kindOf,openFile} from './files.js'

let lastSeat=null
const nothing=()=>({items:[],pins:[],interests:[],skills:[],enabled:[],more:false})
export const inspirationSeats=agents=>(agents||[])
  .filter(a=>['claude','codex','hermes-hotaru'].includes(a.provider)&&!a.retired&&!['retired','stopped'].includes(a.state))
export const sourceName=origin=>typeof origin==='string'?origin:origin?.name||origin?.title||origin?.path||'Unattributed'
// The items to show: each path once, with its pin, by source, pinned only, or by words.
export function collectionItems(items,pins,{source='',saved=false,query=''}={}){
  const pinned=new Map((pins||[]).map(p=>[p.path,p]))
  const unique=new Map((saved?pins||[]:items||[]).filter(p=>p.path).map(p=>[p.path,p]))
  const words=query.trim().toLocaleLowerCase()
  return [...unique.values()].map(p=>({...p,...pinned.get(p.path),pinned:pinned.has(p.path)}))
    .filter(p=>(!source||sourceName(p.origin)===source)&&
      (!words||[basename(p.path),sourceName(p.origin),p.reason].filter(Boolean).join(' ').toLocaleLowerCase().includes(words)))
}

export function inspiration(wrap,{scope}){
  const root=el('section','inspiration'), seats=inspirationSeats(scope.state.agents)
  root.setAttribute('aria-label','Inspiration')
  wrap.replaceChildren(root)
  const head=el('header','inspiration-head'), intro=el('div')
  intro.append(el('p','inspiration-eyebrow','A collection of things worth following'),el('h1','','Inspiration'))
  head.append(intro)
  root.append(head)
  if(!seats.length){
    root.append(el('p','inspiration-empty','Start a Claude or Codex agent to give it a collection of its own.'))
    return {destroy(){},refresh(){}}
  }
  let seat=seats.find(a=>a.id===lastSeat)||seats.find(a=>a.world===scope.id)||seats[0]
  let state=nothing(), page=0, source='', saved=false, serial=0, ended=false, busy=false, signature=''
  const current=()=>!ended&&scope.current()&&root.isConnected
  const picker=select(seats.map(a=>[a.id,[a.name,scope.state.worlds?.find(w=>w.id===a.world)?.name].filter(Boolean).join(' · ')]),seat.id,id=>{
    seat=seats.find(a=>a.id===id);lastSeat=id;source='';saved=false;page=0;state=nothing();signature='';search.value='';draw();load(0,true)
  },'Whose inspiration')
  picker.classList.add('inspiration-seat')
  head.append(picker)
  const layout=el('div','inspiration-layout'), main=el('div','inspiration-main'), side=el('aside','inspiration-sidebar')
  const controls=el('div','inspiration-controls'), modes=row(), all=btn('Browse',()=>{saved=false;draw()},null,'pill'),
    kept=btn('Pinned',()=>{saved=true;draw()},'pin','pill')
  modes.append(all,kept)
  const search=input('Find in this collection')
  search.type='search';search.setAttribute('aria-label','Find in this collection')
  search.oninput=()=>drawCards()
  const sources=el('select','field inspiration-source')
  sources.setAttribute('aria-label','Filter by source')
  sources.onchange=()=>{source=sources.value;drawCards()}
  controls.append(modes,search,sources)
  const status=el('p','inspiration-status'), grid=el('div','inspiration-grid'), tail=el('div','inspiration-tail')
  status.setAttribute('role','status')
  main.append(controls,status,grid,tail);layout.append(main,side);root.append(layout)

  // Fetches one page of the collection. An answer for another agent or an older request is dropped.
  async function load(next=0,replace=false){
    const mine=++serial, agent=seat.id
    busy=true;root.setAttribute('aria-busy','true');status.textContent=replace?'Gathering the collection…':'Updating…'
    try{
      const result=await api.explore({agent,inspiration:true,page:next})
      if(!current()||mine!==serial||agent!==seat.id)return
      const items=replace?result.items||[]:[...new Map([...state.items,...result.items||[]].map(p=>[p.path,p])).values()]
      state={...state,...result,items,more:!replace&&next<page?state.more:result.more};page=replace?next:Math.max(page,next)
      busy=false;root.setAttribute('aria-busy','false')
      const nextSignature=JSON.stringify(state)
      if(nextSignature!==signature){signature=nextSignature;draw()}else drawStatus()
    }catch(error){
      if(!current()||mine!==serial)return
      busy=false;root.setAttribute('aria-busy','false')
      status.textContent='Could not load this collection. '+(error.message||'Try again.')
      tail.replaceChildren(btn('Try again',()=>load(next,replace),null,'pill'))
    }
  }
  async function change(payload){
    const agent=seat.id
    await api.explore({agent,...payload})
    if(current()&&seat.id===agent)await load(0,false)
  }
  function draw(){
    all.setAttribute('aria-pressed',String(!saved));kept.setAttribute('aria-pressed',String(saved))
    kept.querySelector('span').textContent='Pinned'+(state.pins?.length?' · '+state.pins.length:'')
    const origins=[...new Set([...state.items,...state.pins||[]].map(p=>sourceName(p.origin)))].sort((a,b)=>a.localeCompare(b))
    sources.replaceChildren(...[['','All sources'],...origins.map(s=>[s,s])].map(([value,title])=>{
      const option=el('option','',title)
      option.value=value
      return option
    }))
    if(!origins.includes(source))source=''
    sources.value=source
    drawCards();drawPractice()
  }
  function drawCards(){
    const focused=grid.contains(document.activeElement)?
      {path:document.activeElement.closest('[data-path]')?.dataset.path,pin:document.activeElement.classList.contains('inspiration-pin')}:null
    const cards=collectionItems(state.items,state.pins,{source,saved,query:search.value})
    drawStatus(cards)
    grid.replaceChildren(...cards.map(card))
    if(!cards.length)grid.append(el('p','inspiration-empty',
      search.value||source?'Nothing matches this view.':saved?'Nothing pinned yet. Save something that deserves another look.':
        'No source material to show yet.'))
    tail.replaceChildren()
    if(!saved&&state.more)tail.append(btn('Show more',()=>load(page+1,false),null,'pill'))
    if(focused){
      const item=[...grid.children].find(e=>e.dataset.path===focused.path)
      item?.querySelector(focused.pin?'.inspiration-pin':'.inspiration-preview')?.focus({preventScroll:true})
    }
  }
  function drawStatus(cards=collectionItems(state.items,state.pins,{source,saved,query:search.value})){
    status.textContent=cards.length+' '+(cards.length===1?'item':'items')+(saved?' pinned':'')+(source?' from '+source:'')
  }
  function card(item){
    const box=el('article','inspiration-card'), name=basename(item.path), kind=kindOf(item.path)
    box.dataset.path=item.path
    const preview=btn('Preview '+name,()=>openFile(item.path),null,'inspiration-preview')
    preview.setAttribute('aria-label','Preview '+name)
    preview.replaceChildren()
    if(kind==='image'){
      const img=thumbnail(item.path,name)
      img.loading='lazy';img.decoding='async'
      img.addEventListener('error',()=>{img.replaceWith(el('span','inspiration-file','Image unavailable'))},{once:true})
      preview.append(img)
    }else{
      const cover=el('div','inspiration-file')
      cover.append(el('span','inspiration-file-kind',
        ({markdown:'Writing',text:'Writing',html:'Web page',video:'Video',pdf:'Document',word:'Document',audio:'Audio'})[kind]||'File'),
        el('span','inspiration-file-title',name))
      preview.append(cover)
    }
    const meta=el('div','inspiration-card-meta'), title=el('h2','',name), attribution=el('p','inspiration-attribution',sourceName(item.origin))
    attribution.title=item.path
    if(kind==='image')meta.append(title)
    meta.append(attribution)
    if(item.pinned){
      if(item.reason)meta.append(el('p','inspiration-reason',item.reason))
      meta.append(el('p','inspiration-by','Pinned'+(item.by?' by '+item.by:'')))
    }
    const save=payload=>change(payload).catch(error=>{if(current())status.textContent='Could not update pin. '+error.message})
    const pin=btn(item.pinned?'Unpin':'Pin',()=>item.pinned?save({unpin:item.path}):pinReason(),item.pinned?'check':'pin','pill inspiration-pin')
    pin.setAttribute('aria-label',(item.pinned?'Unpin ':'Pin ')+name)
    pin.setAttribute('aria-pressed',String(item.pinned))
    function pinReason(){
      const reason=input('What caught your eye? (optional)')
      reason.maxLength=300;reason.setAttribute('aria-label','Why pin '+name)
      const form=el('div','inspiration-pin-form'), send=btn('Save pin',()=>save({pin:item.path,reason:reason.value.trim()}),'pin','pill primary')
      reason.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();send.click()}if(e.key==='Escape'){form.remove();pin.hidden=false;pin.focus()}}
      form.append(reason,row(btn('Cancel',()=>{form.remove();pin.hidden=false;pin.focus()},null,'pill'),send))
      pin.hidden=true;meta.append(form);reason.focus()
    }
    meta.append(pin);box.append(preview,meta)
    return box
  }
  // The side: the agent's lines of inquiry and its practice tools.
  function drawPractice(){
    const toolsOpen=side.querySelector('.inspiration-skills')?.open||false
    const focusedSkill=side.contains(document.activeElement)?document.activeElement.value:null
    const interests=el('section','inspiration-interests'), skills=el('details','inspiration-skills')
    skills.open=toolsOpen
    interests.append(el('p','inspiration-eyebrow','From '+seat.name),el('h2','','Lines of inquiry'))
    if(!state.interests?.length)interests.append(el('p','inspiration-quiet','No interests recorded yet. What the agent chooses to pursue will appear here.'))
    for(const interest of state.interests||[]){
      const item=el('article','inspiration-interest')
      item.append(el('h3','',interest.title||'Untitled inquiry'))
      if(interest.status)item.append(el('span','inspiration-interest-status',interest.status))
      if(interest.question)item.append(el('p','',interest.question))
      if(interest.next){const next=el('p','inspiration-next');next.append(el('b','','Next · '),el('span','',interest.next));item.append(next)}
      if(interest.skill)item.append(el('p','inspiration-quiet','Using '+(state.skills.find(s=>s.id===interest.skill)?.name||interest.skill)))
      if(interest.steps?.length){
        const history=el('details','inspiration-steps'), list=el('ol')
        history.append(el('summary','',interest.steps.length+' '+(interest.steps.length===1?'step':'steps')))
        for(const step of interest.steps){
          const li=el('li')
          li.append(el('p','',step.note),el('small','', [when(step.at),step.skill].filter(Boolean).join(' · ')))
          list.append(li)
        }
        history.append(list);item.append(history)
      }
      interests.append(item)
    }
    const summary=el('summary','','Practice tools'+(state.enabled?.length?' · '+state.enabled.length:''))
    skills.append(summary,
      el('p','inspiration-quiet','Choose tools and skills for '+seat.name+' to practice with. Browsing, pinning and reflection work without them.'))
    const fieldset=el('fieldset','inspiration-skill-list');fieldset.append(el('legend','sr-only','Practice tools for '+seat.name))
    if(!state.skills?.length)fieldset.append(el('p','inspiration-quiet','No practice tools available.'))
    for(const skill of state.skills||[]){
      const choice=el('label','inspiration-skill'), check=el('input'), words=el('span')
      check.type='checkbox';check.value=skill.id;check.checked=state.enabled?.includes(skill.id)||false
      check.onchange=async()=>{
        const checks=[...fieldset.querySelectorAll('input')], enabled=checks.filter(c=>c.checked).map(c=>c.value)
        checks.forEach(c=>c.disabled=true)
        try{await change({skills:enabled})}catch(error){
          check.checked=!check.checked
          status.textContent='Could not save practice tools. '+error.message
        }finally{checks.forEach(c=>c.disabled=false)}
      }
      words.append(el('b','',skill.name));if(skill.description)words.append(el('small','',skill.description))
      choice.append(check,words);fieldset.append(choice)
    }
    skills.append(fieldset);side.replaceChildren(interests,skills)
    if(focusedSkill)[...fieldset.querySelectorAll('input')].find(c=>c.value===focusedSkill)?.focus()
  }
  load(0,true)
  return {refresh(revisions){
    if(busy||revisions&&revisions[seat.id]===(state.revision||undefined))return
    if(!root.querySelector('.inspiration-pin-form'))return load(0,false)
  },destroy(){ended=true;serial++}}
}
