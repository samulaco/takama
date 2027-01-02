// What the objects on a board look like, shared by a project's canvases and the stage beside a conversation.
import {$,el,btn,row,label,grow,input,toast,safeColor,hash} from './surface.js'
import {preview,still,kindOf} from './files.js'
import {panel} from './panel.js'
import {slides,chart,scene} from './draw.js'
import {diagram} from './diagram.js'
import {ORBIT} from './commons-model.js'

// An agent's colour: its own, or one kept for its id.
export const toneOf=(id,profiles)=>safeColor(profiles?.[id]?.color,ORBIT[hash(id||'')%ORBIT.length])

// A file on the board, or its small copy. A picture's frame takes the picture's proportions.
export async function drawFile(box,node,{board,open,small=false}){
  try{
    if(!small||!await still(box,node.path)) await preview(box,node.path,{open})
    if(kindOf(node.path)!=='image') return
    const img=$('img',box), fit=()=>board()?.fitRatio(node.id,img.naturalWidth/img.naturalHeight)
    box.closest('.tb-item')?.classList.add('bare')
    if(img?.complete&&img.naturalWidth) fit()
    else img?.addEventListener('load',fit,{once:true})
  }catch(err){box.replaceChildren(el('p','empty-file',err.message))}
}

const DRAWN={diagram,slides,chart,scene}
// Any other object. `say(text,ids)` writes in the message to the lead; `study(node,text)` sends a joined group.
export function drawObject(box,node,{board,say,study}){
  if(DRAWN[node.kind]){
    box.closest('.tb-item')?.classList.add('drawn')
    return DRAWN[node.kind](box,node,{say})
  }
  if(node.kind==='panel') return panel(box,node,{board,send:say})
  if(node.kind==='study') return together(box,node,{board,study})
  const list=el('div','instrument '+node.kind)
  if(node.text) list.append(el('p','',node.text))
  for(const item of node.items||[]){
    if(node.kind==='palette'){
      const tone=safeColor(item), chip=btn(item,async()=>{await navigator.clipboard.writeText(tone);toast('Copied '+tone)},null,'tone')
      chip.style.setProperty('--tone',tone)
      list.append(chip)
    }else if(node.kind==='poll') list.append(btn(item,()=>say(`My pick for “${node.title||node.text||'the poll'}”: ${item}`,[node.id]),null,'pill choice'))
    else list.append(el('div','step',item))
  }
  if(!list.childElementCount) list.append(label(node.kind==='takes'?'This box showed a round of takes. Its pictures are in the project’s files.':
    'This version of TAKAMA can’t draw “'+node.kind+'”.'))
  box.append(list)
}

const ASKS=[['Compare','Compare these side by side. Where do they agree, and where do they differ?'],
  ['What they share','Find what these have in common, and what that suggests.'],
  ['Summarize','Summarize these together on one page.'],
  ['Make something new','Make something new that grows out of all of these.']]
// The objects with an arrow into `id`. Arrows out of it are what came of it.
export function joined(nodes,id){
  return nodes.filter(n=>n.kind==='arrow'&&n.to?.id===id).map(a=>nodes.find(n=>n.id===a.from?.id)).filter(Boolean)
}
// The card for several documents joined to one task.
function together(box,node,{board,study}){
  const face=el('form','instrument study'), count=label(''), write=input('What should happen with these?','textarea')
  write.rows=3
  write.value=node.text||''
  write.oninput=()=>board().tune(node.id,{[node.id]:{text:write.value}},false)
  write.onchange=()=>board().tune(node.id,{[node.id]:{text:write.value}},true)
  const ids=()=>joined(board().getNodes(),node.id).map(n=>n.id)
  const recount=()=>{const n=ids().length;count.textContent=n?n+' connected':'Draw an arrow from a document to here'}
  const send=btn(node.asked?'Ask again':'Ask',async()=>{
    if(!write.value.trim()){write.focus();return}
    await study(node,write.value.trim())
  },'send','pill primary')
  face.onsubmit=e=>{e.preventDefault();send.click()}
  const ideas=el('div','line wrap')
  ideas.append(...ASKS.map(([name,text])=>btn(name,()=>{write.value=text;write.onchange();write.focus()})))
  face.append(write,ideas,row(count,grow(),send))
  box.append(face)
  requestAnimationFrame(()=>{if(box.isConnected) recount()})
  const item=box.closest('.tb-item'), over=()=>{recount();board()?.mark(ids(),true)}, out=()=>board()?.mark(ids(),false)
  item?.addEventListener('pointerenter',over)
  item?.addEventListener('pointerleave',out)
}
