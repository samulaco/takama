// Hotaru's taste as a grid of pictures and short notes. What one is about, and why, shows when it is pointed at.
import {el,btn} from './surface.js'
import {TASTE,tilesOf,titleOf} from './hotaru-model.js'

// `face(path)` draws a file as a small picture; `open(path)` opens one.
export function tasteGrid({view,face,open,pictured}){
  const root=el('div','moon-taste'), grid=el('div','moon-grid'), about=el('div','moon-about')
  about.setAttribute('aria-live','polite')
  let drawn='', shown=null
  function tell(t,tile){
    shown=t.id
    for(const b of grid.children)b.dataset.on=b===tile
    const signs=el('div','moon-signs')
    for(const path of t.paths.slice(0,6)){
      const b=el('button','moon-swatch')
      b.type='button'
      b.title=titleOf(path)
      b.setAttribute('aria-label','Open '+titleOf(path))
      b.append(face(path))
      b.onclick=()=>open(path)
      signs.append(b)
    }
    about.replaceChildren(el('b','',t.title),...(t.why?[el('p','',t.why)]:[]),...t.facts.map(f=>el('small','',f)),...(t.paths.length?[signs]:[]))
  }
  function refresh(){
    const v=view(), tiles=tilesOf(v), key=JSON.stringify([tiles,tiles.map(t=>t.paths.map(p=>v.pictures?.[p]))])
    if(key===drawn)return
    drawn=key
    if(!tiles.length)return root.replaceChildren(el('p','moon-quiet','Nothing written yet.'))
    grid.replaceChildren(...tiles.map(t=>{
      const b=el('button','moon-tile'), path=t.paths.find(pictured)
      b.type='button'
      b.dataset.faded=t.faded
      if(path)b.append(face(path))
      else b.classList.add('written')
      b.append(el('span','',t.title))
      b.onpointerenter=b.onfocus=()=>tell(t,b)
      b.onclick=()=>{tell(t,b);if(t.paths[0]&&matchMedia('(hover:hover)').matches)open(t.paths[0])}
      return b
    }))
    root.replaceChildren(grid,about,...(v.taste.trim()?[btn('Open his notes',()=>open(TASTE),'file','pill')]:[]))
    const at=Math.max(0,tiles.findIndex(t=>t.id===shown))
    tell(tiles[at],grid.children[at])
  }
  refresh()
  return {element:root,refresh}
}
