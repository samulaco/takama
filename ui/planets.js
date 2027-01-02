// A project's planet, drawn in its color.
import {el} from './surface.js'
const model=window.TAKAMA_MODEL
// Main's face: the little astronaut of the brand it runs on.
export function mainFace(state){
  const img=el('img','main-face'), brand=state.agents?.find(a=>a.id===state.main)?.provider
  img.alt=''
  img.draggable=false
  img.src='assets/astronaut-'+(['claude','codex','hermes'].includes(brand)?brand+'-idle-v2':'neutral-takama')+'.png'
  return img
}
export function planetImage(world){
  const img=el('img','planet-face')
  img.alt=''
  img.draggable=false
  img.src='assets/'+(model.PLANETS.includes(world?.planet)?world.planet:model.PLANETS[0])+'.png'
  img.style.filter=model.planetFilter(world?.planet,model.worldColor(world))
  return img
}
