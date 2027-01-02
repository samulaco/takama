// A project's name, its planet and colour, and the project it sits inside. Its folder and files stay as they are.
import {api,btn,el,grow,input,label,modal,row,select,sheet,toast} from './surface.js'
import {planetImage} from './planets.js'

const model=window.TAKAMA_MODEL
const NAMES={red:'Red',orange:'Orange',gold:'Gold',green:'Green',teal:'Teal',blue:'Blue',violet:'Violet',pink:'Pink'}
const PLANETS=['Ringed','Cratered','Banded','Lagoon','Ocean','Dune']      // in the order of model.PLANETS

// The projects this one can sit inside. Projects nest one level deep, so one that holds others stays at the top.
export function homesFor(worlds,id){
  const inside=w=>w.parent&&w.parent!==w.id
  if(worlds.some(w=>w.id!==id&&w.parent===id))return []
  return worlds.filter(w=>w.id!==id&&!inside(w))
}
// Only what is different, in the shape the host reads; null when nothing is.
export function changesOf(world,draft){
  const out={}, name=draft.name.trim().replace(/\s+/g,' ')
  if(name!==world.name)out.name=name
  for(const key of ['planet','color'])if(draft[key]!==world[key])out[key]=draft[key]
  if((draft.parent||null)!==(world.parent||null))out.parent=draft.parent||null
  return Object.keys(out).length?out:null
}

// Edits one project in the sheet. `then` gets the project as saved.
export function editProject(scope,id,then=()=>{}){
  const worlds=scope.state.worlds, world=worlds.find(w=>w.id===id)
  if(!world)return
  const draft={name:world.name,planet:world.planet,color:world.color,parent:world.parent||''}
  const box=modal('Edit project','project-edit'), name=input('Project name'), homes=homesFor(worlds,id)
  name.value=world.name
  name.maxLength=60
  name.oninput=()=>{draft.name=name.value;mark()}
  name.onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing){e.preventDefault();if(!save.disabled)save.click()}}
  function choices(title,options,key,face){
    const set=el('fieldset',key+'-choices'), list=el('div','line')
    for(const [value,words] of options){
      const b=el('button','choice')
      b.type='button'
      b.title=words
      b.setAttribute('aria-label',words)
      b.dataset.value=value
      b.append(face(value))
      b.onclick=()=>{draft[key]=value;mark()}
      list.append(b)
    }
    set.append(el('legend','',title),list)
    return set
  }
  const planets=choices('Planet',model.PLANETS.map((p,i)=>[p,PLANETS[i]]),'planet',planet=>planetImage({planet,color:draft.color}))
  const colors=choices('Color',Object.entries(NAMES),'color',color=>{
    const dot=el('i','')
    dot.style.background=`hsl(${model.WORLD_COLORS[color]} 62% 64%)`
    return dot
  })
  const save=btn('Save',async()=>{
    const changes=changesOf(world,draft)
    if(!changes)return
    if('name' in changes&&!changes.name){name.focus();return}
    const {state}=await api.editWorld(id,changes), now=state||await api.state()
    sheet.close()
    scope.refresh(now)
    await then(now.worlds.find(w=>w.id===id))
    toast((changes.name||world.name)+' is saved.')
  },null,'pill primary')
  let worn=draft.color
  function mark(){
    for(const set of [planets,colors])for(const b of set.querySelectorAll('.choice'))
      b.setAttribute('aria-pressed',String(b.dataset.value===draft[set===planets?'planet':'color']))
    if(worn!==draft.color){
      worn=draft.color
      for(const b of planets.querySelectorAll('.choice'))b.replaceChildren(planetImage({planet:b.dataset.value,color:worn}))
    }
    save.disabled=!changesOf(world,draft)||!draft.name.trim()
  }
  const place=homes.length?select([['','On its own'],...homes.map(w=>[w.id,'Inside '+w.name])],draft.parent,v=>{draft.parent=v;mark()},'Where it sits'):null
  box.append(name,planets,colors,...(place?[place]:[]),label('The name here changes. The folder keeps its own.'),
    row(grow(),btn('Cancel',()=>sheet.close()),save))
  mark()
  name.focus()
}
