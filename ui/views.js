// How an agent sees the work: lines it holds, who sees them differently, and the owner's corrections.
import {api,el,btn,action,row,grow,label,input,toast,when} from './surface.js'
import {held,openPoints} from './views-model.js'

export const readViews=async agent=>(await api.explore({views:agent?{agent}:{}})).views

// The list of an agent's lines, with a field to tell it something.
export function viewsOf(a){
  const root=el('section','outlook'), list=el('div','views-list'), say=input('Tell '+a.name+' something to keep in mind')
  let views=[], editing=null, past=false
  root.setAttribute('aria-label','How '+a.name+' sees it')
  const act=async(verb,give)=>{views=(await api.explore({views:{agent:a.id,[verb]:give}})).views;draw()}
  say.maxLength=200
  const tell=btn('Tell',async()=>{
    if(!say.value.trim())return say.focus()
    await act('tell',{text:say.value.trim()})
    say.value=''
    toast(a.name+' will read this before working')
  },null,'pill')
  say.onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing){e.preventDefault();tell.click()}}
  function edit(v){
    const form=el('div','views-edit'), line=input('The line','textarea')
    line.value=v.text
    line.maxLength=200
    const save=btn('Save',async()=>{
      if(!line.value.trim())return line.focus()
      editing=null
      await act('change',{id:v.id,text:line.value.trim(),...(v.why?{why:v.why}:{})})
    },null,'pill primary')
    line.onkeydown=e=>{
      if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();save.click()}
      if(e.key==='Escape'){e.preventDefault();e.stopPropagation();editing=null;draw()}
    }
    form.append(line,row(grow(),btn('Cancel',()=>{editing=null;draw()}),save))
    return form
  }
  function item(v){
    const node=el('article','view '+v.state)
    if(editing===v.id){node.append(edit(v));return node}
    const head=el('div','view-line')
    head.append(el('p','',v.text),...(v.state==='held'
      ?[action('Correct it','edit',()=>{editing=v.id;draw();list.querySelector('textarea')?.focus()}),action('Let it go','close',()=>act('end',{id:v.id}))]
      :[btn('Bring back',()=>act('back',{id:v.id})),action('Delete it','trash',()=>act('remove',{id:v.id}))]))
    node.append(head)
    const from=[v.by==='robin'?'You said this':v.robin?'In your words':'',v.why,v.from?'From “'+v.from+'”':''].filter(Boolean)
    if(from.length)node.append(el('p','view-why',from.map(x=>/[.!?”]$/.test(x)?x:x+'.').join(' ')))
    for(const d of openPoints(v)){
      const other=el('p','view-differ')
      other.append(el('b','',d.name+' sees it differently. '),el('span','',d.why))
      node.append(other)
    }
    const settled=(v.differ||[]).filter(d=>d.answer==='kept'&&d.reply)
    if(v.versions.length||settled.length||v.robin&&v.by!=='robin'){
      const more=el('details','view-past'), last=v.versions.at(-1)
      more.append(el('summary','',last?'Changed '+when(last.until)+(last.because==='you'?' by you':last.because?', after '+last.because:''):'More'))
      for(const was of [...v.versions].reverse())more.append(el('p','was',was.text))
      for(const d of settled)more.append(el('p','',d.name+' said: '+d.why+' '+a.name+' kept it: '+d.reply))
      if(v.robin&&v.by!=='robin')more.append(btn('Let '+a.name+' change it again',()=>act('free',{id:v.id})))
      node.append(more)
    }
    return node
  }
  function draw(){
    const now=held(views).sort((x,y)=>x.at<y.at?1:-1), gone=views.filter(v=>v.state==='gone').sort((x,y)=>x.ended<y.ended?1:-1)
    list.replaceChildren(...now.map(item))
    if(!now.length)list.append(el('p','views-none',a.name+' hasn’t settled on anything yet.'))
    if(gone.length)list.append(btn((past?'Hide':'Show')+' what was let go',()=>{past=!past;draw()},null,'agreed-gone'),...(past?gone.map(item):[]))
  }
  root.append(el('h3','','How '+a.name+' sees it'),list,row(say,tell))
  readViews(a.id).then(v=>{views=v;draw()}).catch(()=>{list.replaceChildren(label('This can’t be read right now.'))})
  return root
}
