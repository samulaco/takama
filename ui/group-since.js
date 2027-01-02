// What changed since the owner last looked at Group: a line for each project, which opens to say what.
import {api,el,btn,label,when,basename,fail} from './surface.js'
import {face} from './group-message.js'
import {openFile} from './files.js'
import {goToNote} from './notes-list.js'
import {changed} from './group-model.js'

// `open` is the project whose line is open; `turn(world)` opens or closes one.
export function sinceLast(scope,since,open,turn){
  if(!since.projects.length) return []
  const list=el('div','group-work since')
  list.append(el('h2','group-label','Since '+when(new Date(since.at*1000))))
  for(const p of since.projects){
    const b=btn(p.name,()=>turn(p.world),null,'group-at')
    b.prepend(face(p.world,scope.state))
    b.append(el('small','',changed(p)))
    b.setAttribute('aria-expanded',String(p.world===open))
    list.append(b)
  }
  const p=since.projects.find(p=>p.world===open)
  return p?[list,told(scope,p)]:[list]
}
function told(scope,p){
  const box=el('div','group-told'), part=(title,...inside)=>{
    const s=el('section')
    s.append(el('h3','',title),...inside)
    box.append(s)
  }
  if(p.main) part('Main wrote to '+p.main.pm,el('p','',p.main.text),p.main.answer?el('p','group-answered',p.main.answer):label('No answer yet'))
  if(p.answered.count) part('Your notes, answered',...p.answered.last.map(n=>{
    const b=btn(n.note,async()=>{
      const note=(await api.projectNotes(p.world)).result.notes.find(x=>x.id===n.id)
      if(note) goToNote(scope,p.world,note)
    },null,'group-line')
    b.append(el('small','',n.answer))
    return b
  }))
  if(p.done.count) part('Finished',...p.done.last.map(text=>el('p','',text)))
  if(p.made.count) part('New files',...p.made.last.map(path=>btn(basename(path),()=>openFile(path).catch?.(fail),null,'group-line')))
  return box
}
