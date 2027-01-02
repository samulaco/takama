// A panel: an interface an agent made for one task. Its controls are data the host checked.
// Moving one changes its targets on the board at once; letting go saves both as one step.
import {el,btn,row,grow,label,input,safeColor} from './surface.js'
import {LAYOUT,reach,choose,layOut,spoken} from './board-model.js'

// A value with the decimals its step needs, and its unit.
const shown=(c,v)=>String(+(+v).toFixed(c.step<.1?2:c.step<1?1:0))+(c.unit?' '+c.unit:'')

// Fills `box` with the panel's controls and returns what takes it down.
export function panel(box,node,{board,send}){
  const id=node.id, start=structuredClone(node.values||{})
  let values=structuredClone(start)
  const face=el('div','instrument panel'), refresh=[]
  if(node.text) face.append(el('p','',node.text))

  // Applies one change to the targets. Only a layout control lays objects out again, so places chosen by hand stay.
  function act(changed,next,done){
    values=next
    const self={...node,values}, {things,grid}=reach(self), change={[id]:{values:structuredClone(values)}}
    const nodes=new Map(board().getNodes().map(n=>[n.id,n]))
    for(const [key,want] of Object.entries(things)){
      const n=nodes.get(key)
      if(!n) continue
      const look={...n.look}
      for(const prop of want.touched) delete look[prop]
      Object.assign(look,want.look)
      change[key]={look:Object.keys(look).length?look:undefined}
      if(want.color&&changed.prop==='color') change[key].color=want.color
      if(want.text&&changed.prop==='text') change[key].text=want.text
    }
    const lays=LAYOUT.includes(changed.prop)||changed.options?.some(o=>LAYOUT.some(p=>p in (o.set||{})))
    if(lays){
      const targets=[...new Set([...(grid.columns?.targets||[]),...(grid.gap?.targets||[])])].map(k=>nodes.get(k)).filter(Boolean)
      if(targets.length){
        const spots=layOut([...nodes.values()],targets,grid.columns?.value||Math.ceil(Math.sqrt(targets.length)),grid.gap?.value??40,id)
        for(const [key,spot] of Object.entries(spots)) change[key]={...change[key],...spot}
      }
    }
    board().tune(id,change,done)
    refresh.forEach(fn=>fn())
  }
  const set=(c,v,done=true)=>act(c,{...values,[c.id]:v},done)

  for(const c of node.controls||[]){
    const part=el('div','control '+c.type)
    if(c.type==='slider'){
      const track=el('input','range'), read=el('output','')
      Object.assign(track,{type:'range',min:c.min,max:c.max,step:c.step,value:values[c.id]})
      track.setAttribute('aria-label',c.label)
      track.oninput=()=>set(c,+track.value,false)
      track.onchange=()=>set(c,+track.value)
      track.ondblclick=()=>set(c,start[c.id])
      refresh.push(()=>{
        if(+track.value!==values[c.id]) track.value=values[c.id]
        track.style.setProperty('--at',(values[c.id]-c.min)/(c.max-c.min)*100+'%')
        read.textContent=shown(c,values[c.id])
      })
      part.append(row(el('span','',c.label),grow(),read),track)
    }else if(c.type==='choice'){
      const options=el('div','line wrap')
      for(const o of c.options){
        const b=btn(o.label,()=>act(c,choose({...node,values},c,o.label),true),null,'pill')
        refresh.push(()=>b.setAttribute('aria-pressed',String(values[c.id]===o.label)))
        options.append(b)
      }
      part.append(label(c.label),options)
    }else if(c.type==='toggle'){
      const b=el('button','switch')
      b.type='button'
      b.setAttribute('role','switch')
      b.append(el('span','',c.label),el('i',''))
      b.onclick=()=>set(c,!values[c.id])
      refresh.push(()=>b.setAttribute('aria-checked',String(Boolean(values[c.id]))))
      part.append(b)
    }else if(c.type==='color'){
      const well=el('input','well')
      well.type='color'
      well.setAttribute('aria-label',c.label)
      well.oninput=()=>set(c,well.value,false)
      well.onchange=()=>set(c,well.value)
      refresh.push(()=>{well.value=safeColor(values[c.id])})
      part.append(row(el('span','',c.label),grow(),well))
    }else{
      const write=input(c.label)
      write.maxLength=400
      write.value=values[c.id]||''
      write.oninput=()=>set(c,write.value,false)
      write.onchange=()=>set(c,write.value)
      part.append(label(c.label),write)
    }
    face.append(part)
  }
  refresh.forEach(fn=>fn())
  // Every control at the value that changes nothing.
  const neutral=()=>{
    const out={...values}
    for(const c of node.controls) out[c.id]=c.type==='slider'?
      Math.max(c.min,Math.min(c.max,{brightness:1,contrast:1,saturation:1,opacity:1,zoom:1,weight:400}[c.prop]??(LAYOUT.includes(c.prop)?values[c.id]:0))):
      c.type==='toggle'?false:c.type==='choice'?null:values[c.id]
    return out
  }
  const end=row(btn('Reset',()=>act({},neutral(),true)),grow(),
    btn('Send these settings',()=>send(`With “${node.title}” I set:\n${spoken({...node,values})}`,[id]),'send'))
  end.classList.add('wrap')
  face.append(end)
  box.append(face)
  const item=box.closest('.tb-item')
  const reached=[...new Set([...(node.targets||[]),...node.controls.flatMap(c=>c.targets)])]
  const over=()=>board()?.mark(reached,true), out=()=>board()?.mark(reached,false)
  item?.addEventListener('pointerenter',over)
  item?.addEventListener('pointerleave',out)
  // keep the object as tall as its controls
  const fit=new ResizeObserver(()=>{const end=face.lastChild;if(face.offsetParent) board()?.fitHeight(id,end.offsetTop+end.offsetHeight+50)})
  for(const child of face.children) fit.observe(child)
  return ()=>{fit.disconnect();out()}
}
