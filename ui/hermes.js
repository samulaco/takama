// Starting and switching Main, and the owner's review of each paid send to Hermes.
// Only an explicit paid send carries a session-bound review marker, and the host checks it again on delivery.
import {api,el,btn,input,row,label,grow,modal,sheet,select,toast,fail} from './surface.js'
import {modelItems} from './seat.js'

export const mainSeat=s=>s?.agents.find(a=>a.role==='main')
const resting=a=>!a||['failed','resting'].includes(a.state)
const hermes=a=>a?.provider==='hermes'

// Starts Main, or switches it to another brand.
export async function chooseMain(ctx,brands,provider){
  const [state,{providers}]=await Promise.all([api.state(),api.providers()])
  const current=mainSeat(state)
  const inner=modal(current?'Switch Main':'Start Main')
  const choices=providers.filter(p=>!p.roles||p.roles.includes('main'))
  if(!choices.length){inner.append(btn('Brands',brands));return}
  if(current)inner.append(label('Current · '+current.provider+' · '+current.state))
  const details=el('div','stack')
  const options=choices.map(p=>[p.id,p.label])
  const picker=select(options,provider||current?.provider,draw,'Provider')
  inner.append(picker,details,btn('Brands',brands))
  function draw(){
    const p=choices.find(x=>x.id===picker.value)
    if(!p)return
    const limited=p.id==='hermes'
    const item=state.roster?.find(r=>r.provider===p.id)
    const unavailable=item?.ready===false
    const model=select([['','Default model'],...modelItems(p)],p.default_model,()=>{},'Model')
    details.replaceChildren()
    if(!limited)details.append(model)
    details.append(label(limited?
      'Text only. Starting is free. Each reviewed request uses your configured Hermes provider and may cost money. Up to 3 calls per task and 12 per day across TAKAMA.':
      'Starting Main opens a provider session and may use your plan.'))
    if(!resting(current))details.append(label('Switching stops the current Main session. The desk and its conversation stay here.'))
    if(unavailable){details.append(label(item.detail||'Unavailable. Check the connection in Brands.'));return}
    if(limited&&current?.hermes_budget?.today===0){
      details.append(label('The shared daily Hermes limit has been reached. Choose another provider or try tomorrow.'))
      return
    }
    const action=!current?'Start Main':limited&&hermes(current)?'New Hermes task':'Switch to '+p.label
    details.append(btn(action,async()=>{
      const fresh=(await api.brandsCheck()).state
      const destination=fresh.roster?.find(r=>r.provider===p.id)
      if(!destination?.ready)throw Error(destination?.detail||'Provider unavailable. Check Brands.')
      const check=mainSeat(fresh)
      if(check?.id!==current?.id||check?.provider!==current?.provider||check?.session!==current?.session)
        throw Error('Main changed. Open the switcher again.')
      if(!resting(check)){
        if(!confirm('Stop '+check.provider+' Main and start '+p.label+'? Any unfinished turn may be interrupted.'))return
        await api.stopAgent(check.id)
      }
      await api.startMain(p.id,limited?null:model.value)
      await ctx.talk('desk')
    },'next','pill primary'))
  }
  draw()
}

// The line above Main's message field. `keep(text)` places a reply as a note on the board the owner is looking at.
export function deskControls(box,talk,scope,keep){
  const composer=box.querySelector('.composer'),write=composer.querySelector('textarea')
  const send=composer.querySelector('[title="Send"]')
  const bar=row()
  bar.classList.add('desk-controls')
  composer.prepend(bar)
  const refresh=talk.refresh
  talk.refresh=async()=>{draw();await refresh()}
  let signature
  function draw(){
    const a=mainSeat(scope.state)
    const next=JSON.stringify([a?.provider,a?.state,a?.hermes_budget])
    if(signature===next)return
    signature=next
    bar.hidden=Boolean(a)&&!hermes(a)
    bar.replaceChildren(btn('Switch Main',()=>scope.start('desk')))
    if(!hermes(a)){
      if(a)bar.prepend(label(a.provider+' · '+a.state),grow())
      return
    }
    const b=a.hermes_budget
    bar.prepend(label(b?'Hermes · '+b.left+' left · '+b.today+' today':'Hermes · '+a.state),grow(),
      btn('Use reply',useReply))
  }
  draw()

  // Hermes reviews a message before it goes
  send.addEventListener('click',event=>{
    const a=mainSeat(scope.state)
    if(!hermes(a))return
    event.stopImmediatePropagation()
    if(a.state!=='idle')return toast('Main is '+a.state+'. Check Waiting for you or switch Main.')
    if(!a.hermes_budget?.left||!a.hermes_budget.today)return toast('Check your call limits in Switch Main.')
    if(composer.querySelector('.chat-chips .chip'))return toast('Remove the files first. Hermes can only review text.')
    review(a).catch(fail)
  },true)

  async function review(a){
    const draft=write.value
    const body=modal('Review for Hermes','hermes-review')
    const text=input('Text to share','textarea')
    text.value=draft
    const count=label('')
    const update=()=>{count.textContent=text.value.length.toLocaleString()+' / 8,000'}
    text.oninput=update
    update()
    const insert=part=>{text.value=[part,text.value].filter(Boolean).join('\n\n');update()}
    body.append(label('Only the text below goes to your configured Hermes provider. Include any context it needs.'),
      text,count,row(btn('Add recent messages',async()=>{
        const {entries}=await api.thread(talk.thread)
        const recent=entries.slice(-4).map(e=>(e.from==='robin'?'Robin':e.from===a.id?'Main':'Team')+' · '+e.text)
        insert(recent.join('\n'))
      }),btn('Add project status',()=>{
        const names={needs:'Review requested',none:'No lead',running:'In progress',idle:'Ready'}
        const worlds=scope.state.worlds.map(w=>w.name+' · '+(names[w.state]||w.state))
        insert(worlds.join('\n')||'No open projects.')
      })),btn('Send · 1 paid call',async()=>{
        const message=text.value.trim()
        if(!message||message.length>8000)throw Error('Enter between 1 and 8,000 characters.')
        await api.post(talk.thread,'/hermes-review '+a.session+'\n'+message)
        if(write.value===draft){write.value='';write.dispatchEvent(new Event('input'))}
        if(body.isConnected)sheet.close()
        await talk.refresh()
      },'send','pill primary'))
  }

  async function useReply(){
    const body=modal('Use a Main reply','hermes-review')
    const {entries}=await api.thread(talk.thread)
    const replies=entries.filter(e=>e.from===scope.state.main&&e.text).reverse()
    if(!replies.length){body.append(label('No replies yet.'));return}
    const text=input('Edit the draft','textarea')
    text.value=replies[0].text
    const pick=select(replies.map((e,i)=>[String(i),e.text.slice(0,60)]),'0',i=>{text.value=replies[i].text},'Reply')
    body.append(pick,text,btn('Add to canvas',()=>{
      if(!text.value.trim())return
      keep(text.value)
      sheet.close()
    },'plus'))
    const rooms=scope.state.rooms.filter(r=>r.project)
    if(rooms.length){
      const room=select(rooms.map(r=>[r.id,scope.state.worlds.find(w=>w.id===r.world)?.name||r.title]),
        rooms[0].id,()=>{},'Destination')
      body.append(label('Open a project draft for review before sending.'),room,btn('Draft assignment',()=>{
        const target=rooms.find(r=>r.id===room.value)
        return scope.talk(target.world,{draft:text.value})
      },'comms'))
    }
  }
}
