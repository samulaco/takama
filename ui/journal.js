// Saves the board as it changes, brings in what agents saved meanwhile, and shows its history.
import {api,modal,row,label,btn,sheet,toast,input} from './surface.js'

let current
// Saves one at a time against the last revision the host confirmed, and stops at a conflict.
// `bring(basis,remote,force)` puts agents' edits on screen, or returns false to be offered them again later. `canvases(list)`
// hears of the project's canvases each time it asks.
export function journal(initial,indicator,reopen,{bring,arrived,nodes:onScreen,who,canvases}={}){
  let saved=initial, pending, saving, timer, failed
  const held=[]   // not on screen yet: [basis, remote]
  const arrivals=[]
  // Takes the host's answer as the saved board, and queues what agents changed in it.
  function accept(space,basis){
    const last=saved.revision
    saved=space
    if(bring&&JSON.stringify(space.nodes)!==JSON.stringify(basis)) held.push([basis,space.nodes])
    const edits=space.history.filter(h=>h.revision>last&&h.by&&!h.undone).sort((a,b)=>a.revision-b.revision)
    arrivals.push(...edits)
    show()
  }
  // Puts queued boards on screen; false while the owner is busy.
  function show(force=false){
    while(held.length){
      if(!bring(...held[0],force)) return false
      held.shift()
      if(pending) pending=structuredClone(onScreen())
    }
    if(arrivals.length) arrived?.(arrivals.splice(0))
    return true
  }
  const display=(message,error=false)=>{
    indicator.textContent=message
    indicator.classList.toggle('error',error)
  }
  const store={
    change(nodes){
      pending=structuredClone(nodes)
      if(failed)return
      display('Saving…')
      clearTimeout(timer)
      timer=setTimeout(()=>store.flush().catch(()=>{}),550)
    },
    async flush(){
      clearTimeout(timer)
      if(saving) return saving
      if(failed) throw failed
      if(!pending) return
      show(true)
      saving=(async()=>{
        while(pending){
          const nodes=pending
          const space=await api.saveSpace({world:saved.world,board:saved.board,revision:saved.revision,nodes})
          if(pending===nodes) pending=null
          accept(space,nodes)
          show(Boolean(pending))
        }
        display('Saved')
      })().catch(e=>{
        failed=e
        display('Unsaved · Review',true)
        toast('Board couldn’t save. Open Unsaved to recover your work.')
        throw e
      }).finally(()=>{saving=null})
      return saving
    },
    // Fetches what agents saved since.
    async poll(){
      if(pending||saving||failed){return}
      if(held.length&&!show()) return
      const basis=saved, space=await api.space(saved.world,saved.revision,saved.board)
      if(space.canvases) canvases?.(space.canvases)
      if(space.unchanged||pending||saving||saved!==basis) return
      accept(space,basis.nodes)
    },
    async undoEdit(revision){
      await store.flush()
      const basis=saved.nodes
      accept(await api.saveSpace({world:saved.world,board:saved.board,undo:revision}),basis)
      show(true)
      display('Saved')
    },
    // Saves or restores a named state. An edit made meanwhile is saved after it.
    async namedState(action){
      await store.flush()
      show(true)
      const basis=saved.nodes
      saving=(async()=>{
        const space=await api.saveSpace({world:saved.world,board:saved.board,revision:saved.revision,state:action})
        accept(space,basis)
        show(true)
      })().finally(()=>{saving=null})
      await saving
      await store.flush()
      display('Saved')
    },
    async history(){
      if(!failed)await store.flush().catch(()=>{})
      const box=modal(failed?'Recover canvas':'Canvas history')
      if(failed){
        box.append(label(failed.message),btn('Try saving again',async()=>{
          failed=null
          try{await store.flush();sheet.close()}catch{store.history()}
        }),btn('Reload saved board',async()=>{
          if(!confirm('Discard the unsaved changes on this device?'))return
          saved=await api.space(saved.world,null,saved.board)
          held.length=arrivals.length=0
          pending=null
          failed=null
          sheet.close()
          display('Saved')
          reopen(saved)
        }))
        return
      }
      const name=input('Name this canvas state')
      name.maxLength=80
      box.append(row(name,btn('Save this state',async()=>{
        await store.namedState({save:name.value})
        await store.history()
      })))
      box.append(label('Saved states stay available. Restoring keeps the current board under Before restoring.'))
      for(const state of saved.states||[]){
        box.append(row(label(state.name+' · '+new Date(state.at).toLocaleString()+' · '+state.count+' objects'),
          btn(state.recovery?'Bring back':'Restore state',async()=>{
            if(!confirm('Restore "'+state.name+'"? The current board will also be kept.'))return
            await store.namedState({restore:state.id})
            sheet.close()
            reopen(saved)
          })))
      }
      box.append(label('Restoring a layout creates a revision. Messages and original files stay intact.'))
      for(const h of [...saved.history].sort((a,b)=>b.revision-a.revision)){
        box.append(row(label('v'+h.revision+' · '+new Date(h.at)
          .toLocaleString()+' · '+h.count+' objects'+(h.by?' · '+(who?.(h.by).name||'An agent')+(h.note?': '+h.note:'')+(h.undone?' (undone)':''):'')),
          h.revision===saved.revision?label('Current'):btn('Restore',async()=>{
            if(!confirm('Restore this board layout?'))return
            saved=await api.saveSpace({world:saved.world,board:saved.board,revision:saved.revision,restore:h.revision})
            held.length=arrivals.length=0
            sheet.close()
            reopen(saved)
          })))
      }
    },
    activate(){current=store},
    dirty:()=>Boolean(pending),
    data:()=>saved
  }
  current=store
  display('Saved')
  indicator.onclick=()=>store.history().catch(e=>toast(e.message))
  return store
}
window.addEventListener('beforeunload',e=>{
  if(current?.dirty()){e.preventDefault();e.returnValue=true}
})
document.addEventListener('visibilitychange',()=>{
  if(document.hidden)current?.flush().catch(()=>{})
})
