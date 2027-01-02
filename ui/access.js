// Owner-only controls: brands, launch requests and held agents.
// Terminal work starts only from a click, and text in a brief is never interpreted.
import {api,el,btn,row,label,grow,input,select,modal,toast,when} from './surface.js'

const model=window.TAKAMA_MODEL
const card=()=>el('article','access-card stack')
const line=(...items)=>{const block=row(...items);block.classList.add('wrap');return block}
function field(name,control){
  const box=el('label','stack')
  box.append(label(name),control)
  return box
}
// Runs `fn` once at a time and holds the box still meanwhile.
function pending(box,fn){
  return async()=>{
    if(box.inert)return
    box.inert=true
    try{await fn()}finally{box.inert=false}
  }
}

// The Brands window: each brand's state, sign-in and update.
export async function brands(){
  const box=modal('Brands','access')
  async function draw(check){
    const state=check?(await api.brandsCheck()).state:await api.state()
    if(!box.isConnected)return
    box.replaceChildren(line(label('On this Mac'),grow(),btn('Check again',pending(box,()=>draw(true)),'check')))
    const providers=model.brandRows(state.roster)
    if(!providers.length)box.append(label('No brand information yet. Check again to refresh.'))
    for(const b of providers){
      const item=card()
      const run=async signIn=>{
        if(!signIn&&!confirm('Open Terminal and start the update for '+b.label+'?'))return
        await (signIn?api.brandSignin(b.provider):api.brandUpdate(b.provider))
        toast('Finish in Terminal, then choose Check again.')
      }
      item.append(line(el('h3','',b.name),grow(),el('span',b.ready?'ready':'muted',b.statusLabel)),
        label([b.cost,b.version,b.defaultModel].filter(Boolean).join(' · ')))
      if(b.detail)item.append(el('p','',b.detail))
      const facts=el('details')
      facts.append(el('summary','','Models and launch policy'),label([b.roles,b.noCard,b.models.join(', '),
        b.checked&&'Checked '+when(b.checked)].filter(Boolean).join(' · ')))
      item.append(facts)
      const actions=line()
      if(b.canSignIn||b.signInAgain)actions.append(btn(b.canSignIn?'Sign in':'Sign in again',pending(item,()=>run(true))))
      if(b.update==='terminal')actions.append(btn('Update',pending(item,()=>run(false))))
      if(b.update==='app')actions.append(label('Update through the Mac app.'))
      if(actions.children.length)item.append(actions)
      box.append(item)
    }
  }
  await draw(false)
}

// Edits a launch request and saves it as a new revision.
async function change(req,reload){
  const box=modal('Change '+req.name,'access')
  const {providers}=await api.providers()
  const options=providers.filter(p=>p.roles?.join()!=='resident').map(p=>[p.id,p.label])
  if(!options.some(([key])=>key===req.provider))options.unshift([req.provider,req.provider])
  const provider=select(options,req.provider,()=>{engine.value=''},'Brand')
  const engine=input('Default model')
  const grant=input('Leave blank for read only','textarea')
  const task=input('Brief','textarea')
  task.rows=6
  engine.value=req.model||''
  task.value=req.task
  grant.value=(req.grant||[]).join('\n')
  box.append(field('Brand',provider),field('Model',engine),field('Writable folders · one per line',grant),field('Task',task),
    label('Save a new revision for review. Approval starts the agent.'),
    line(btn('Cancel',reload),grow(),btn('Save revision',pending(box,async()=>{
      if(!task.value.trim())throw new Error('Give the agent a task.')
      const changes={provider:provider.value,model:engine.value.trim()||null,task:task.value.trim(),
        grant:grant.value.split('\n').map(x=>x.trim()).filter(Boolean)}
      if(!['claude','codex'].includes(provider.value)&&req.koma)changes.koma=false
      await api.launchChange(req.id,req.revision,changes)
      if(box.isConnected)await reload()
      toast('Revision saved for review.')
    }),'check','pill primary')))
}

// A launch request to decline, change or approve. It approves only the exact revision shown.
export function launchCard(req,state,reload){
  const tile=card()
  const brand=model.brandRows(state.roster).find(b=>b.provider===req.provider)
  tile.append(label(['Requested by '+(req.proposer_name||req.proposer||'Robin'),'v'+req.revision].join(' · ')),
    el('h3','',[req.name,model.launchPersona(req)||req.role].filter(Boolean).join(' · ')),
    label([brand?.label||req.provider,req.model||brand?.defaultModel,brand?.cost].filter(Boolean).join(' · ')))
  if(brand&&!brand.ready)tile.append(el('p','warning',[brand.statusLabel,brand.detail].filter(Boolean).join(' · ')))
  if(req.card_note)tile.append(el('p','warning',req.card_note))
  tile.append(el('p','',req.task),label('Write access'),
    el('code','',req.grant?.length?req.grant.join('\n'):'Read only'))
  const tick=el('input')
  tick.type='checkbox'
  tick.checked=!!req.koma
  if(req.role==='worker'&&['claude','codex'].includes(req.provider)){
    const opt=el('label','line')
    opt.append(tick,"Enable Koma’s video tools"+(req.koma_requested?' · requested':''))
    tile.append(opt)
  }
  const approve=async()=>{
    let rev=req.revision
    if(tick.checked!==!!req.koma){
      const updated=await api.launchChange(req.id,rev,{koma:tick.checked})
      rev=updated.result?.revision
      if(!Number.isInteger(rev)||rev<=req.revision)throw new Error('Review the updated request under Waiting for you.')
      if(!tile.isConnected)return
    }
    await api.launchApprove(req.id,rev)
    if(tile.isConnected)await reload()
    toast('Approved. Starting '+req.name+'.')
  }
  tile.append(line(btn('Decline',pending(tile,async()=>{
    await api.launchDecline(req.id,req.revision)
    if(tile.isConnected)await reload()
    toast('Request declined.')
  })),btn('Change',()=>change(req,reload)),grow(),btn('Approve and start',pending(tile,approve),'check','pill primary')))
  return tile
}

// An agent on hold, with its access and a way to release it.
export function heldCard(n,state,title,reload){
  const agent=state.agents.find(a=>a.id===n.agent)
  if(!agent)return null
  const item=card()
  item.append(el('p','',n.title))
  if(agent.activity)item.append(label(agent.activity))
  const details=el('details')
  details.append(el('summary','','Review access'),el('code','',(agent.grant||[]).join('\n')||'Read only'))
  item.append(details,line(label([agent.provider,agent.model].filter(Boolean).join(' · ')),grow(),
    btn('Release',pending(item,async()=>{
      if(!confirm('Release '+agent.name+' in '+title(n.world)+' and let it continue?'))return
      await api.release(agent.id)
      if(item.isConnected)await reload()
    }),'check','pill primary')))
  return item
}
