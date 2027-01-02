// One piece's line, lit on the canvas, with who made each step. Esc or Done puts the canvas back.
import {el,btn} from './surface.js'
import {lineOf,named} from './line-model.js'

// `follow(id)` lights one piece's line and frames it; `close()` puts the canvas back.
export function lineView(stage,{board,who,inCommons}){
  let bar=null
  const key=e=>{if(e.key==='Escape'){e.stopPropagation();close()}}
  function close(){
    if(!bar)return
    bar.remove()
    bar=null
    document.removeEventListener('keydown',key,true)
    board()?.trace(null)
  }
  function follow(id){
    close()
    const line=lineOf(board().getNodes(),id), list=el('ol','')
    bar=el('div','glass line-bar')
    for(const n of line.steps){
      const maker=n.by&&who(n.by), item=el('li',''), step=btn(named(n),()=>board().focus([n.id]),null,'line-step'+(n.id===id?' here':''))
      const orb=el('i','')
      orb.style.setProperty('--who',maker?.color||'#eef3fa')
      step.prepend(orb)
      step.append(el('small','',maker?.name||(n.by?'An agent':'You')))
      item.append(step)
      list.append(item)
    }
    bar.append(list)
    const piece=line.steps.find(n=>n.piece)?.piece
    if(piece)bar.append(btn('In the Open Studio',()=>inCommons(piece),'explore'))
    bar.append(btn('Done',close,null,'pill primary'))
    bar.setAttribute('role','region')
    bar.setAttribute('aria-label','Where this came from and where it went')
    stage.append(bar)
    document.addEventListener('keydown',key,true)
    board().select([])
    board().trace(line)
    board().focus([...line.ids],false)
    list.querySelector('.here')?.scrollIntoView({block:'nearest',inline:'center'})
  }
  return {follow,close}
}
