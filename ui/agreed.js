// What a project agreed: lines its agents read before they work. The owner settles them on the project's page.
import {api,el,btn,action,row,grow,label,input,modal,sheet,toast,when} from './surface.js'

export const waitingOn=items=>items.filter(a=>a.state==='suggested'||a.state==='stands'&&a.doubts.some(d=>!d.answer)).length
const standing=items=>items.filter(a=>a.state==='stands')
// What waits for the owner first, then what stands, newest first; what was let go is last.
function inOrder(items){
  const rank=a=>a.state==='ended'?3:a.state==='suggested'?0:a.doubts.some(d=>!d.answer)?1:2
  return [...items].sort((a,b)=>rank(a)-rank(b)||(a.at<b.at?1:-1))
}
export const read=async world=>(await api.explore({agreed:{world}})).items
const settle=async(world,verb,give)=>(await api.explore({agreed:{world,[verb]:give}})).items

// Writes one line, or changes one that stands. `draft` starts it from something settled on a canvas or in the Open Studio.
export function writeLine(world,name,{draft=null,line=null,doubt=null,changed=()=>{}}={}){
  const box=modal(line?'Change what '+name+' agreed':'Agree on this in '+name,'agreed-write')
  const text=input('A rule, a choice, something to keep','textarea'), why=input('Why? (optional)')
  text.maxLength=240
  text.rows=2
  why.maxLength=400
  text.value=(line?.text||draft?.text||'').slice(0,240)
  why.value=(line?.why||draft?.why||'').slice(0,400)
  const save=btn(line?'Save':'Agree',async()=>{
    if(!text.value.trim()){text.focus();return}
    const said={text:text.value.trim(),...(why.value.trim()?{why:why.value.trim()}:{})}
    const items=line?await settle(world,'change',{id:line.id,...said,...(doubt?{doubt:doubt.id}:{})})
      :await settle(world,'add',{...said,...(draft?.from?{from:draft.from}:{})})
    sheet.close()
    toast('Agents of '+name+' read this before they work')
    changed(items)
  },'check','pill primary')
  text.onkeydown=e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();save.click()}}
  box.append(text,why,row(grow(),save))
  text.focus()
}

// The lines themselves. What waits comes whole, with its answers; the rest is one line each until the owner opens them all.
export function agreedLines(items,{world,name,most=4,all=false,unfold,changed}){
  const box=el('div','agreed-lines'), act=async(verb,give)=>changed(await settle(world,verb,give))
  function item(a){
    const node=el('article','agreed-item '+a.state), line=el('div','agreed-line'), open=a.doubts.filter(d=>!d.answer),
      waits=a.state==='suggested'||open.length>0
    const menu=a.state==='stands'?[action('Change it','edit',()=>writeLine(world,name,{line:a,changed})),action('Let it go','close',()=>act('end',{id:a.id}))]
      :a.state==='ended'?[action('Bring it back','undo',()=>act('back',{id:a.id})),action('Delete it','trash',()=>act('remove',{id:a.id}))]:[]
    line.append(el('p','',a.text),...menu)
    node.append(line)
    node.classList.toggle('waits',waits)
    if(a.why&&(all||a.state==='suggested'))node.append(el('p','agreed-why',a.why))
    if(a.state==='suggested')node.append(row(label(a.name+' suggests this'),grow(),btn('Not now',()=>act('remove',{id:a.id})),
      btn('Agree',()=>act('accept',{id:a.id}),'check','pill primary')))
    for(const d of open){
      node.append(el('p','agreed-why',d.name+' isn’t sure: '+d.why))
      if(d.instead)node.append(el('p','agreed-instead',d.instead))
      node.append(row(grow(),btn('Keep it',()=>act('keep',{id:a.id,doubt:d.id})),
        d.instead?btn('Use this instead',()=>act('change',{id:a.id,text:d.instead,why:d.why,doubt:d.id}),null,'pill primary')
          :btn('Change it',()=>writeLine(world,name,{line:a,doubt:d,changed}),null,'pill primary')))
    }
    const past=a.versions.length, last=a.versions[past-1]
    if(all&&a.state==='stands'&&(past||a.from)){
      if(past)node.append(el('p','agreed-why','Changed '+when(last.until)+(last.because?', after '+last.because:'')),
        ...[...a.versions].reverse().map(v=>el('p','agreed-past',v.text)))
      if(a.from)node.append(el('p','agreed-why','From “'+a.from.title+'”'))
    }
    return node
  }
  const sorted=inOrder(items), waits=sorted.slice(0,waitingOn(items)), stands=standing(sorted).filter(a=>!waits.includes(a)),
    gone=sorted.filter(a=>a.state==='ended')
  const shown=all?stands:stands.slice(0,Math.max(1,most-waits.length))
  box.append(...waits.map(item),...shown.map(item))
  if(all&&gone.length)box.append(el('p','agreed-why','Let go'),...gone.map(item))
  const more=stands.length>shown.length||gone.length||standing(items).some(a=>a.why||a.from||a.versions.length)
  const foot=row(btn('Write one',()=>writeLine(world,name,{changed}),null,'more'),more?btn(all?'Show less':'All of them',unfold,null,'more'):null)
  foot.classList.add('agreed-foot')
  box.append(foot)
  return box
}

// Main has no page of its own, so its lines open here.
export async function openAgreed(world,name){
  let items=await read(world), all=false
  const box=modal('What '+name+' agreed')
  const draw=()=>box.replaceChildren(agreedLines(items,{world,name,most:8,all,unfold:()=>{all=!all;draw()},changed:next=>{
    items=next
    box.isConnected?draw():openAgreed(world,name)
  }}))
  draw()
}
