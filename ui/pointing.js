// Words that point: a message that names something on the stage, the canvas or in the Commons lets the owner find it.
// Matching is in pointing-model.js. The words of a message never change.
import {el} from './surface.js'
import {findNames} from './pointing-model.js'

const SKIP='a,button,code,pre,.points,textarea,input'
export function pointing(log,things){
  let queued=0, last=''
  function clear(){
    for(const p of log.querySelectorAll('.points')){const up=p.parentNode;p.replaceWith(p.textContent);up.normalize()}
  }
  function draw(){
    queued=0
    const all=things(), sig=JSON.stringify(all.map(t=>[t.id,t.name]))
    if(sig!==last){clear();last=sig}
    if(!all.length)return
    for(const said of log.querySelectorAll('.said')){
      if(said.dataset.pointed===sig)continue
      said.dataset.pointed=sig
      const walk=document.createTreeWalker(said,NodeFilter.SHOW_TEXT), texts=[]
      while(walk.nextNode())if(!walk.currentNode.parentElement.closest(SKIP))texts.push(walk.currentNode)
      for(const t of texts){
        const found=findNames(t.data,all)
        if(!found.length)continue
        const out=document.createDocumentFragment()
        let at=0
        for(const {start,end,thing} of found){
          const p=el('span','points',t.data.slice(start,end))
          p.role='button'
          p.tabIndex=0
          p.title=thing.where
          p.onpointerenter=p.onfocus=()=>thing.over?.(true)
          p.onpointerleave=p.onblur=()=>thing.over?.(false)
          p.onclick=()=>{thing.over?.(false);thing.go()}
          p.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();p.onclick()}}
          out.append(t.data.slice(at,start),p)
          at=end
        }
        out.append(t.data.slice(at))
        t.replaceWith(out)
      }
    }
  }
  const refresh=()=>{if(!queued)queued=requestAnimationFrame(draw)}
  const watch=new MutationObserver(refresh)
  watch.observe(log,{childList:true})
  refresh()
  return {refresh,destroy(){watch.disconnect();cancelAnimationFrame(queued)}}
}
