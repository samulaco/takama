// Earlier conversations: a chat with one agent or a small room, kept to read.
import {el,btn,modal,label,sheet,when} from './surface.js'
import {chat} from './chat.js'

// A project's earlier conversations that hold something, newest first.
export const earlierOf=(state,world)=>state.rooms.filter(r=>r.world===world&&!r.project&&r.id!==state.desk&&r.last_seq>0)
  .sort((a,b)=>String(b.last_at).localeCompare(String(a.last_at)))
// Whether a conversation is one of them.
export const earlier=(state,thread)=>state.rooms.some(r=>r.id===thread&&!r.project&&r.id!==state.desk&&r.world!=='desk')

// Opens one to read. Nothing is written here: the owner writes to the project's PM.
export function readEarlier(scope,thread){
  const room=scope.state.rooms.find(r=>r.id===thread), box=modal(room?.title||'Conversation','earlier-talk'), body=el('div','talk-body')
  box.append(label('Kept to read. To write, use the project’s conversation.'),body)
  const words=chat(body,thread,{scope})
  sheet.addEventListener('close',()=>words.destroy(),{once:true})
}
// Lists a project's earlier conversations, to pick one.
export function listEarlier(scope,world){
  const box=modal('Earlier conversations')
  box.append(...earlierOf(scope.state,world).map(r=>{
    const b=btn(r.title,()=>readEarlier(scope,r.id),'comms','list-item')
    b.append(label(when(r.last_at)))
    return b
  }))
}
