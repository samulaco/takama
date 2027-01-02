// The air of a project: the sky and the light its agents chose, worn by every page that belongs to it.
import {api} from './surface.js'
import {dress} from './mood-model.js'

const known=new Map()
let now=null
function paint(mood){
  const {colors,light,voice}=dress(mood), air=document.getElementById('air')
  document.body.dataset.voice=voice
  if(!air)return
  air.classList.toggle('on',Boolean(colors))
  if(!colors)return
  air.dataset.light=light
  colors.forEach((c,i)=>air.style.setProperty('--air'+(i+1),c))
}
// Wears a project's mood, or none on pages that belong to nobody. `fresh` is a mood already read.
export async function wear(world,fresh){
  now=world||null
  if(!now)return paint(null)
  if(fresh!==undefined)known.set(world,fresh)
  if(known.has(world))paint(known.get(world))
  if(fresh!==undefined)return
  try{
    const {mood=null}=await api.explore({overview:{world}})
    known.set(world,mood)
    if(now===world)paint(mood)
  }catch{}
}
