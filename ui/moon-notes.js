// The notes Hotaru leaves the owner: one paper on the moon, and the list it opens (resident_notes.py).
import {api,el,btn,row,when,fail} from './surface.js'

export const standing=view=>(view.notes||[]).filter(n=>!n.away)
export const unread=view=>standing(view).filter(n=>!n.read).length

// The paper that stands on the moon while a note stands.
export function notePaper(press){
  const b=el('button','moon-paper'), words=el('span','moon-tip')
  b.type='button'
  b.append(el('i'),words)
  b.onclick=press
  return {element:b,refresh(view){
    const notes=standing(view), fresh=unread(view)
    b.hidden=!notes.length
    if(b.hidden)return
    b.dataset.seen=!fresh
    words.textContent=notes[0].text
    b.setAttribute('aria-label',(notes.length===1?'Read the note':'Read the '+notes.length+' notes')+' '+view.name+' left you')
  }}
}

// `answer(text)` starts a message to him; `changed(view)` takes what the host says after a change.
export function noteList({view,face,open,answer,changed}){
  const root=el('div','moon-notes')
  const act=body=>api.explore({resident:'hotaru',...body}).then(changed,fail)
  function item(n){
    const a=el('article','moon-letter'), at=new Date(n.at*1000).toISOString()
    a.append(el('p','',n.text))
    if(n.path){
      const b=el('button','moon-item'), swatch=el('span','moon-swatch')
      b.type='button'
      swatch.append(face(n.path))
      b.append(swatch,el('b','',n.path.split('/').pop()))
      b.onclick=()=>open(n.path)
      a.append(b)
    }
    a.append(row(el('small','',when(at)),el('span','grow'),
      ...(n.away?[btn('Bring back',()=>act({note:n.id,away:false}),'undo','pill small')]
        :[btn('Answer',()=>answer('About your note “'+(n.text.length>90?n.text.slice(0,88).trimEnd()+'…':n.text)+'”: '),'comms','pill small'),
          btn('Put away',()=>act({note:n.id,away:true}),'check','pill small')])))
    return a
  }
  let drawn='', past=false
  function refresh(){
    const v=view(), key=JSON.stringify(v.notes)
    if(unread(v))act({notes:'read'})
    if(key===drawn)return
    drawn=key
    const now=standing(v), away=(v.notes||[]).filter(n=>n.away)
    root.replaceChildren(...now.map(item))
    if(!now.length)root.append(el('p','moon-quiet',v.name+' can leave you a note here about something he wants or needs.'))
    if(away.length){
      const box=el('details','moon-away')
      box.open=past
      box.ontoggle=()=>{past=box.open}
      box.append(el('summary','','Put away, '+away.length),...away.map(item))
      root.append(box)
    }
  }
  refresh()
  return {element:root,refresh}
}
