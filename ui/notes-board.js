// Notes on a board: pins left with the Comment tool, which stay with the object they are on.
import {btn} from './surface.js'
import {pinned,sendNotes} from './notes.js'
import {boardPath,drafts,sendWords} from './notes-model.js'

// The button that sends them stands over the board while any wait.
export function boardNotes(area,board,key,{open}){
  const path=boardPath(key), send=btn('',()=>sendNotes([path]),'send','pill primary notes-send')
  const notes=pinned(board.pins,path,{host:area,open,spot:n=>board.pixel(n.anchor),drawn(all){
    const count=drafts(all).length
    send.hidden=!count
    send.lastChild.textContent=send.title=sendWords(count)
  }})
  send.hidden=true
  area.append(send)
  const ready=notes.load().catch(()=>{})
  return {
    place:notes.place,load:notes.load,
    destroy(){send.remove();notes.destroy()},
    write:(anchor,at)=>notes.write({kind:'board',...anchor},at),
    // Brings a note's place into the middle and opens it.
    async show(id){
      await ready
      const note=notes.notes.find(n=>n.id===id)
      if(!note) return
      board.look(note.anchor)
      notes.show(id)
    }
  }
}
