// Plays back how a canvas was made: whose hand, what they said, and when. It never restores anything.
import {api,el,btn,action,icon,toast,when} from './surface.js'
import {scenes} from './replay-model.js'

const PACE=2600   // milliseconds a step
export function replayer(stage,{world,board,who,flush,make,current}){
  let open=false
  let end=()=>{}
  async function play(){
    if(open)return
    open=true
    let all
    try{
      await flush()
      all=scenes(await api.saveSpace({world,board,past:true}))
    }catch(e){open=false;throw e}
    if(!current()){open=false;return}
    if(all.length<2){open=false;return toast('There is only one step so far.')}
    const box=el('div','replay'), area=el('div','replay-board'), bar=el('div','glass replay-bar')
    const orb=el('i','orb-dot'), name=el('b',''), said=el('span',''), time=el('small',''), words=el('div','replay-words')
    const range=el('input','')
    range.type='range'
    range.min=0
    range.max=all.length-1
    range.setAttribute('aria-label','Step')
    words.append(name,said,time)
    const run=action('Pause','pause',()=>timer?stop():go())
    bar.append(run,orb,words,range,btn('Done',()=>close(),null,'pill primary'))
    box.append(area,bar)
    stage.append(box)
    let at=0, timer=null
    const held=make(area,all.at(-1).nodes)
    held.fit()
    held.receive(all.at(-1).nodes,all[0].nodes,true)
    const person=by=>by==='robin'?{name:'You',color:'#eef3fa'}:who(by)
    function show(next,quick){
      const from=all[at], to=all[next], me=person(to.by), hand=!quick&&next===at+1
      if(next!==at)held.receive(from.nodes,to.nodes,true)
      at=next
      range.value=at
      range.style.setProperty('--done',at/(all.length-1)*100+'%')
      orb.style.setProperty('--who',me.color)
      name.textContent=me.name
      said.textContent=to.said+(to.undone?' (undone later)':'')
      time.textContent=when(to.at)
      range.setAttribute('aria-valuetext',me.name+': '+to.said)
      if(hand)held.visit({name:me.name,color:me.color,ids:to.ids.filter(id=>to.nodes.some(n=>n.id===id)).slice(0,6)})
    }
    const face=(title,symbol)=>{run.title=title;run.setAttribute('aria-label',title);run.replaceChildren(icon(symbol))}
    function stop(){clearInterval(timer);timer=null;face('Play','play')}
    function go(){
      if(at===all.length-1)show(0,true)
      face('Pause','pause')
      timer=setInterval(()=>{show(at+1);if(at===all.length-1)stop()},PACE)
    }
    range.oninput=()=>{stop();show(Number(range.value),true)}
    const key=e=>{if(e.key==='Escape'){e.stopPropagation();close()}}
    function close(){stop();document.removeEventListener('keydown',key,true);held.destroy();box.remove();open=false;end=()=>{}}
    end=close
    document.addEventListener('keydown',key,true)
    show(0,true)
    go()
    run.focus({preventScroll:true})
  }
  return {play,close:()=>end()}
}
