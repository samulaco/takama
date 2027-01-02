// A room seen from its middle: things hang on a curved wall all around, one floor above another. The mouse looks around.
// Sideways (wheel, drag, arrows) turns the floor you are on; scrolling down rides to older floors and settles on the nearest.
import {el} from './surface.js'

// -- the wall -------------------------------------------------------------------------------------
const RAD=180/Math.PI
const clamp=(n,a,b)=>Math.max(a,Math.min(b,n))

// Columns of `rows`, newest first, opening to the right. Angles in degrees; `first` and `last` are how far it turns.
export function hang(count,width,height){
  const depth=clamp(width*.56,400,900), radius=depth*1.42, tile=radius*(count<4?.42:count<9?.33:.275), across=tile/radius*RAD*1.16,
    down=(tile/1.42+62)/radius*RAD
  const fits=Math.max(1,Math.floor(2*Math.atan((height*.5-92)/depth)*RAD/down))
  const rows=clamp(count<4?1:count<9?2:fits,1,Math.min(4,fits)), columns=Math.ceil(count/rows)
  const spots=Array.from({length:count},(_,i)=>{
    const column=Math.floor(i/rows), tall=Math.min(rows,count-column*rows)
    return {turn:(column-(columns-1)/2)*across,tilt:((tall-1)/2-i%rows)*down}
  })
  const reach=Math.max(0,(columns-1)/2*across-Math.atan(width*.5/depth)*RAD+across*.62)
  return {depth,radius,tile,spots,first:-reach,last:reach}
}

// -- the room -------------------------------------------------------------------------------------
const HINT='aki-floors-hint'
const GAP=74      // screen px between two floors

// `items` hang on one floor; with `floors()` (a list of {label, items}) each gets its own floor, newest on top.
// `at` is {floor, turns} from an earlier visit.
export function room(items,{at,label,floors}={}){
  const levels=(typeof floors==='function'?floors():null)||[{label:'',items}], many=levels.length>1
  const box=el('section','room'), stage=el('div','room-stage'), ring=el('div','room-ring')
  const names=levels.map(l=>{const n=el('p','room-floor-caption',l.label);n.setAttribute('aria-hidden','true');return n})
  const groups=levels.map((l,f)=>{const g=el('div','room-floor');g.append(...(many?[names[f]]:[]),...l.items);return g})
  const where=new Map(levels.flatMap((l,f)=>l.items.map((item,i)=>[item,[f,i]])))
  box.setAttribute('aria-label',label||'Files')
  ring.append(...groups)
  stage.append(ring)
  box.append(stage)
  const calm=matchMedia('(prefers-reduced-motion:reduce)')
  // half heights, places, and wall-to-screen scale
  let plans=[], tall=[], at3=[], depth=0, shrink=1
  const last0=levels.length-1
  const turn=levels.map((_,f)=>Number.isFinite(at?.turns?.[f])?at.turns[f]:null), aim=[...turn], drawn=[]
  let camPos=clamp(Math.round(at?.floor)||0,0,last0), camAim=camPos, cur=camPos
  let lookX=0, lookY=0, seenX=0, seenY=0, raf=0, last=0, drag=null, lock=null, sum=[0,0], lastWheel=0, from=camPos, settling=0

  // one button per floor
  const index=many?el('nav','room-floors'):null, buttons=[]
  if(index){
    index.setAttribute('aria-label','Floors')
    levels.forEach((l,f)=>{
      const b=el('button','room-floor-btn'), n=l.items.length
      b.type='button'
      b.setAttribute('aria-label',l.label+', '+n+(n===1?' item':' items'))
      b.append(el('i'),el('b','',l.label),el('small','',String(n)))
      b.onclick=()=>goFloor(f)
      buttons.push(b)
    })
    index.append(...buttons)
    box.append(index)
  }
  // a hint, shown once ever
  let hint=null
  if(many){
    let seen=false
    try{seen=localStorage.getItem(HINT)==='1'}catch{}
    if(!seen){
      hint=el('p','room-hint',
        matchMedia('(pointer:coarse)').matches?'Swipe up to go down · Swipe sideways to turn':'Scroll to go down · Shift-scroll or drag to turn')
      hint.setAttribute('role','note')
      box.append(hint)
    }
  }
  const hush=()=>{
    if(!hint) return
    hint.remove()
    hint=null
    try{localStorage.setItem(HINT,'1')}catch{}
  }
  const hintTimer=hint?setTimeout(hush,9000):0

  // -- layout and drawing -------------------------------------------------------------------------
  // Hangs every floor for the size of the box.
  function place(){
    if(!box.clientWidth) return
    const w=box.clientWidth, h=box.clientHeight
    plans=levels.map(l=>hang(l.items.length,w,h))
    depth=plans[0].depth
    shrink=depth/plans[0].radius
    tall=plans.map(p=>p.radius*Math.sin(Math.max(0,...p.spots.map(s=>s.tilt))/RAD)+(p.tile/1.42+56)/2)
    at3=[0]
    for(let f=1;f<plans.length;f++) at3[f]=at3[f-1]+tall[f-1]+tall[f]+GAP/shrink
    stage.style.perspective=depth+'px'
    levels.forEach((l,f)=>{
      const plan=plans[f]
      groups[f].style.setProperty('--tile',plan.tile+'px')
      l.items.forEach((item,i)=>{
        const s=plan.spots[i]
        item.style.transform=`translate(-50%,-50%) rotateY(${-s.turn}deg) rotateX(${-s.tilt}deg) translateZ(${-plan.radius}px)`
        item.style.setProperty('--order',Math.min(14,Math.abs(i-4)))
      })
      if(turn[f]===null) turn[f]=plan.first
      aim[f]=turn[f]=clamp(turn[f],plan.first,plan.last)
    })
    drawn.length=0
    draw()
  }
  // Where floor `p` is on the wall; `p` can lie between two.
  const along=p=>{const f=clamp(Math.floor(p),0,last0), n=Math.min(last0,f+1);return at3[f]+(at3[n]-at3[f])*(p-f)}
  // Screen pixels from here to the next floor.
  const stepPx=()=>{const f=clamp(Math.floor(camPos),0,Math.max(0,last0-1));return Math.max(120,((at3[f+1]??0)-at3[f])*shrink)}
  // Floors out of sight are hidden, and a picture loads when it first comes into view.
  // Dimming is a variable, never opacity: opacity would flatten a floor's 3D.
  function draw(){
    if(!plans.length) return
    const here=along(camPos), half=box.clientHeight*.5/shrink
    ring.style.transform=`translateZ(${depth}px) rotateX(${-seenY}deg)`
    levels.forEach((l,f)=>{
      const gap=f-camPos, g=groups[f], away=at3[f]-here, near=Math.abs(away)-tall[f]<half*1.25
      g.style.visibility=near?'':'hidden'
      if(!near) return
      const around=turn[f]+seenX
      if(many) names[f].style.transform=`translate(-50%,-50%) rotateY(${-turn[f]}deg) translateY(${-tall[f]-26/shrink}px) translateZ(${-plans[f].radius}px)`
      g.style.transform=`translateY(${away.toFixed(1)}px) rotateY(${around}deg)`
      g.style.setProperty('--dim',(1-Math.min(1,Math.abs(gap))*.45).toFixed(3))
      const key=around.toFixed(2)
      if(drawn[f]===key) return
      drawn[f]=key
      const spots=plans[f].spots
      l.items.forEach((item,i)=>{
        const far=Math.abs(spots[i].turn-around)
        item.style.visibility=far>74?'hidden':''
        if(far<=74&&item.show){const show=item.show;item.show=null;show()}
        item.style.setProperty('--away',clamp((far-30)/44,0,1).toFixed(3))
      })
    })
    const now=Math.round(camPos)
    if(now!==cur){
      cur=now
      mark()
    }
  }
  function mark(){
    names.forEach((n,f)=>n.classList.toggle('now',f===cur))
    buttons.forEach((b,f)=>{
      if(f===cur){b.setAttribute('aria-current','true');b.scrollIntoView?.({block:'nearest'})}
      else b.removeAttribute('aria-current')
    })
  }
  function step(now){
    raf=0
    const ease=calm.matches?1:1-Math.exp(-Math.min(50,now-last||16)*.0075)
    last=now
    let rest=0
    camPos+=(camAim-camPos)*ease
    if(Math.abs(camAim-camPos)<.002) camPos=camAim
    rest+=Math.abs(camAim-camPos)*60
    levels.forEach((_,f)=>{
      if(!plans[f]) return
      turn[f]+=(aim[f]-turn[f])*ease
      rest+=Math.abs(aim[f]-turn[f])
    })
    seenX+=(lookX-seenX)*ease*.7
    seenY+=(lookY-seenY)*ease*.7
    draw()
    if(rest+Math.abs(lookX-seenX)+Math.abs(lookY-seenY)>.02) move()
  }
  const move=()=>{if(!raf){raf=requestAnimationFrame(step)}}
  const turnTo=(f,to)=>{if(!plans[f]) return;aim[f]=clamp(to,plans[f].first,plans[f].last);move()}
  const goFloor=f=>{hush();from=camAim=clamp(f,0,last0);move()}
  // Where a gesture ends: the nearest floor, but a real push toward the next one always gets there.
  const settle=start=>{
    const near=Math.round(camPos), d=camPos-start
    goFloor(near===Math.round(start)&&Math.abs(d)>.1?near+Math.sign(d):near)
  }

  // -- wheel, drag and keys -----------------------------------------------------------------------
  box.onwheel=e=>{
    if(e.ctrlKey||e.metaKey) return
    e.preventDefault()
    if(!plans.length) return
    const t=performance.now()
    // a new gesture picks its direction again
    if(t-lastWheel>200){lock=null;sum=[0,0];from=camPos}
    lastWheel=t
    const unit=e.deltaMode===1?16:e.deltaMode===2?box.clientHeight:1
    let dx=e.deltaX*unit, dy=e.deltaY*unit
    if(e.shiftKey&&!dx){dx=dy;dy=0}
    if(!lock){
      sum[0]+=dx;sum[1]+=dy
      if(Math.max(Math.abs(sum[0]),Math.abs(sum[1]))>=6){lock=Math.abs(sum[0])>Math.abs(sum[1])?'x':'y';dx=sum[0];dy=sum[1]}
      else return
    }
    hush()
    if(lock==='x') turnTo(cur,aim[cur]+dx*.045)
    else if(many){
      clearTimeout(settling)
      camPos=camAim=clamp(camPos+dy/(stepPx()*.85),0,last0)
      draw()
      settling=setTimeout(()=>settle(from),150)
    }
  }
  box.onpointermove=e=>{
    if(drag){
      const dx=e.clientX-drag.x, dy=e.clientY-drag.y
      if(!drag.on&&Math.max(Math.abs(dx),Math.abs(dy))>6){
        drag.on=true
        drag.axis=Math.abs(dx)>=Math.abs(dy)||!many?'x':'y'
        box.setPointerCapture(e.pointerId)
        hush()
      }
      if(!drag.on) return
      if(drag.axis==='x') turnTo(drag.floor,drag.turn-dx*.075)
      else{camPos=camAim=clamp(drag.pos-dy/stepPx(),0,last0);draw()}
    }else if(!calm.matches&&e.pointerType!=='touch'){
      lookX=(e.clientX/innerWidth-.5)*9
      lookY=(e.clientY/innerHeight-.5)*5
      move()
    }
  }
  box.onpointerdown=e=>{if(!e.button&&!e.target.closest?.('.room-floors')) drag={x:e.clientX,y:e.clientY,floor:cur,turn:aim[cur],pos:camPos}}
  const drop=()=>{
    const was=drag
    drag=null
    if(was?.on&&was.axis==='y') settle(was.pos)
    return was?.on
  }
  box.onpointercancel=drop
  let dragged=false
  box.onpointerup=()=>{dragged=Boolean(drop())}
  box.addEventListener('click',e=>{if(dragged){e.stopPropagation();e.preventDefault();dragged=false}},true)
  box.ondragstart=e=>e.preventDefault()
  box.onkeydown=e=>{
    if(e.key==='PageUp'||e.key==='PageDown'){
      if(!many) return
      e.preventDefault()
      return goFloor(Math.round(camAim)+(e.key==='PageDown'?1:-1))
    }
    const by={ArrowLeft:-1,ArrowRight:1,ArrowUp:-1,ArrowDown:1}[e.key], found=where.get(document.activeElement)
    if(!found||!by) return
    e.preventDefault()
    const [f,i]=found, list=levels[f].items, spots=plans[f].spots, here=spots[i], sideways=e.key==='ArrowLeft'||e.key==='ArrowRight'
    const far=n=>(spots[n].turn-here.turn)*by+Math.abs(spots[n].tilt-here.tilt)*.4
    let near=sideways?list.keys().filter(n=>(spots[n].turn-here.turn)*by>.1).toArray().sort((a,b)=>far(a)-far(b))[0]
      :Math.abs((spots[i+by]?.turn??1e9)-here.turn)<.1?i+by:undefined
    if(near!==undefined) return list[near].focus({preventScroll:true})
    if(sideways||!levels[f+by]) return
    // onto the next floor, at what is in front
    const next=levels[f+by].items, flat=plans[f+by].spots
    const score=n=>Math.abs(flat[n].turn-turn[f+by])+(by>0?-flat[n].tilt:flat[n].tilt)*.4
    goFloor(f+by)
    next[next.keys().toArray().sort((a,b)=>score(a)-score(b))[0]].focus({preventScroll:true})
  }
  box.addEventListener('focusin',e=>{
    const found=where.get(e.target)
    box.scrollLeft=box.scrollTop=0
    if(!found||!e.target.matches(':focus-visible')) return
    const [f,i]=found
    if(f!==Math.round(camAim)) goFloor(f)
    if(Math.abs(plans[f].spots[i].turn-aim[f])>18) turnTo(f,plans[f].spots[i].turn)
  })
  mark()
  const watch=new ResizeObserver(place)
  watch.observe(box)
  return {box,get at(){return {floor:Math.round(camAim),turns:[...aim]}},destroy(){
    watch.disconnect()
    cancelAnimationFrame(raf)
    clearTimeout(settling)
    clearTimeout(hintTimer)
  }}
}
