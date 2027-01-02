// Hotaru's line of thought: what he is on now, then every step and the words he wrote, newest first (resident_trail.py).
import {api,el,btn,row} from './surface.js'
import {followLinks} from './files.js'
import {terminals} from './terminals.js'
import {saying,joined,stepOf,dayOf} from './hotaru-model.js'

const clock=at=>new Date(at*1000).toLocaleTimeString(undefined,{hour:'numeric',minute:'2-digit'})

// `face(path, picture)` draws a file as a small picture; `open(path)` opens one.
export function thoughts({view,face,open}){
  const root=el('div','moon-thoughts'), now=el('div','moon-now'), list=el('div','moon-steps'), foot=row()
  let newest=[], older=[], more=false, drawn='', ended=false, reading=false
  root.append(now,list,foot)
  const ask=before=>api.explore({resident:'trail',...(before?{before}:{})})
  const session=btn('Open his session',()=>terminals(view().agent),'panel','pill')
  const earlier=btn('Show earlier',async()=>{
    const first=[...older,...newest][0], got=await ask(first.at)
    older=[...got.lines,...older]
    more=got.more
    draw()
  },'history','pill')
  foot.append(earlier,session)

  function files(paths,picture){
    const box=el('div','moon-signs')
    for(const path of paths.slice(0,8)){
      const b=el('button','moon-swatch')
      b.type='button'
      b.title=path.split('/').pop()
      b.setAttribute('aria-label','Open '+b.title)
      b.append(face(path,picture))
      b.onclick=()=>open(path)
      box.append(b)
    }
    if(paths.length>8)box.append(el('small','','and '+(paths.length-8)+' more'))
    return box
  }
  function line(x){
    const s=stepOf(x), a=el('article','moon-step'), words=el('div'), time=el('time','',clock(x.at))
    a.dataset.kind=x.kind
    time.dateTime=new Date(x.at*1000).toISOString()
    if(s.own){
      const said=el('div','said')
      said.innerHTML=window.TAKAMA_MARKDOWN.messageHtml(s.text)
      followLinks(said,'',open)
      words.append(said)
    }else{
      const p=el('p')
      if(s.verb)p.append(el('span','moon-verb',s.verb))
      if(s.text)p.append(document.createTextNode((s.verb?' ':'')+s.text))
      words.append(p)
    }
    for(const more of s.more)words.append(el('small','',more))
    if(s.found){
      const d=el('details','moon-asked')
      d.append(el('summary','','What came back'),el('p','',s.found))
      words.append(d)
    }
    if(s.paths.length)words.append(files(s.paths,x.picture))
    a.append(time,words)
    return a
  }
  function draw(){
    if(ended)return
    const v=view(), state=saying(v), lines=joined([...older,...newest]), key=JSON.stringify([lines,more])
    now.dataset.awake=!state.asleep
    now.replaceChildren(el('b','',state.text))
    session.hidden=!v.agent||state.asleep
    earlier.hidden=!more
    if(key===drawn)return
    drawn=key
    list.replaceChildren()
    let day='', minute=''
    for(const x of [...lines].reverse()){
      const of=dayOf(x.at), step=line(x), time=step.querySelector('time')
      if(of!==day){list.append(el('h3','',day=of));minute=''}
      // a minute is written once
      if(time.textContent===minute)time.textContent=''
      else minute=time.textContent
      list.append(step)
    }
    if(!lines.length)list.append(el('p','moon-quiet','Nothing yet. Every step he takes and what he writes while working will stand here.'))
  }
  async function refresh(){
    draw()
    if(reading)return
    reading=true
    try{
      const got=await ask(), from=got.lines[0]?.at
      // What moved out of the newest page joins the older lines, so nothing between them is lost.
      if(older.length&&from)older=[...older,...newest].filter(x=>x.at<from)
      else more=got.more
      newest=got.lines
      draw()
    }catch(e){
      if(e.status>=400&&e.status<500)list.replaceChildren(el('p','moon-quiet','His line of thought starts after Aki restarts.'))
    }finally{reading=false}
  }
  refresh()
  return {element:root,refresh,destroy(){ended=true}}
}
