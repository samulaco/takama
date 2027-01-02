// Every note of a project in one list: answered, not sent yet, waiting and done.
import {api,el,btn,action,row,grow,label,basename} from './surface.js'
import {openFile} from './files.js'
import {sections,drafts,stateOf,sendWords,on} from './notes-model.js'
import {announce,markDone,noteRow,sendNotes,whenNotesChange} from './notes.js'

// Opens a note where it was left: its board or its file.
export function goToNote(scope,world,note,place){
  if(!note.board) return openFile(note.path,{place,note:note.id})
  return scope.go('canvas',world,{board:note.board,note:note.id})
}
// Fills `box`. `go(note)` opens one.
export function notesList(box,world,go){
  const list=el('div','notes-list')
  let last='', ended=false
  box.replaceChildren(list)
  async function load(){
    const {result}=await api.projectNotes(world), now=JSON.stringify(result.notes)
    if(ended||now===last) return
    last=now
    draw(result.notes)
  }
  function draw(notes){
    const waiting=drafts(notes), answered=notes.filter(n=>stateOf(n)==='answered')
    if(!notes.length){
      const none=el('div','notes-none')
      none.append(el('h2','','No notes yet'),el('p','muted','Press Comment on an open file, or C on a canvas, and press where something should change.'))
      list.replaceChildren(none)
      return
    }
    const top=row(grow(),answered.length>1?btn('Mark answered done',async()=>{
      for(const note of answered) await api.resolveNote(note.id,true)
      announce()
    },'check'):null,waiting.length?btn(sendWords(waiting.length),()=>sendNotes([...new Set(waiting.map(n=>n.path))]),'send','pill primary'):null)
    list.replaceChildren(...(top.childElementCount>1?[top]:[]),...sections(notes).map(([title,group])=>{
      const done=title==='Done', part=el(done?'details':'section','notes-part'), head=el(done?'summary':'h3','',title)
      head.append(el('small','',String(group.length)))
      part.append(head,...group.map(note=>{
        const line=el('div','notes-line')
        line.append(noteRow(note,go,[note.board?note.name:basename(note.path),on(note)].filter((v,i,all)=>v&&all.indexOf(v)===i).join(' · ')))
        if(title==='Answered') line.append(action('Mark done','check',()=>markDone(note)))
        return line
      }))
      return part
    }))
  }
  const stop=whenNotesChange(load)
  load().catch(err=>list.replaceChildren(label(err.message)))
  return {refresh:load,destroy(){ended=true;stop();list.remove()}}
}
