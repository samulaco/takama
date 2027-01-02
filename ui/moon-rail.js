// The round icons on the left of Hotaru's moon, and the bars of what he needs on the right.
import {el,icon} from './surface.js'
import {barsOf} from './hotaru-model.js'

const NAMES='aki-moon-names'
const kept=()=>{try{return localStorage.getItem(NAMES)==='1'}catch{return false}}

// `items`: [id, name, icon, press]. A name shows beside its icon on hover, and stays when the row is opened up.
export function rail(items){
  const bar=el('nav','moon-rail'), of={}
  bar.setAttribute('aria-label','Hotaru’s things')
  function button(name,symbol,press){
    const b=el('button','moon-tool')
    b.type='button'
    b.append(icon(symbol),el('span','',name))
    b.onclick=()=>press(b)
    bar.append(b)
    return b
  }
  for(const [id,name,symbol,press] of items)of[id]=button(name,symbol,press)
  const more=button('Show names','next',()=>show(!bar.classList.contains('named'),true))
  more.classList.add('moon-names')
  function show(named,keep){
    bar.classList.toggle('named',named)
    more.setAttribute('aria-expanded',String(named))
    more.firstChild.replaceWith(icon(named?'less':'next'))
    more.lastChild.textContent=named?'Hide names':'Show names'
    if(keep)try{localStorage.setItem(NAMES,named?'1':'0')}catch{}
  }
  show(kept())
  return {element:bar,of,
    name(id,text){if(of[id].lastChild.textContent!==text)of[id].lastChild.textContent=text},
    count(id,n){n?of[id].dataset.count=n:delete of[id].dataset.count},
    current(id){for(const [key,b] of Object.entries(of))b.setAttribute('aria-expanded',String(key===id))}}
}

// Energy, his needs and boredom, each a bar with its reason on hover.
export function needBars(){
  const box=el('aside','moon-bars'), rows=new Map()
  box.setAttribute('aria-label','What Hotaru needs')
  return {element:box,refresh(view){
    const bars=barsOf(view)
    box.hidden=!bars.length
    for(const [id,r] of rows)if(!bars.some(b=>b.id===id)){r.remove();rows.delete(id)}
    for(const b of bars){
      let line=rows.get(b.id)
      if(!line){
        line=el('div','moon-need')
        const track=el('span','moon-bar')
        track.append(el('i'))
        track.setAttribute('role','meter')
        track.setAttribute('aria-label',b.name)
        track.setAttribute('aria-valuemin','0');track.setAttribute('aria-valuemax','100')
        line.append(el('b','',b.name),track)
        rows.set(b.id,line)
        box.append(line)
      }
      line.title=b.why
      line.dataset.low=b.warn
      line.dataset.of=b.id
      const track=line.lastChild
      track.setAttribute('aria-valuenow',b.level)
      track.setAttribute('aria-valuetext',b.said)
      track.firstChild.style.width=b.level+'%'
    }
  }}
}
