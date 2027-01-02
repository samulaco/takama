// Draws a study's shapes and colors as a cloud of points that can be turned.

// Points as [x, y, z, color], the same every time for the same study.
function points(visual){
  if(!visual) return []
  const {palette,shapes}=visual
  const layers=shapes.length?[[0,0,100,100,0],...shapes]:
    palette.map((_,i)=>[i*100/palette.length,0,100/palette.length,100,i])
  let seed=2383
  const noise=()=>((seed=(Math.imul(seed,1664525)+1013904223)>>>0)/4294967296)
  return layers.flatMap(([x,y,w,h,color],layer)=>{
    const columns=Math.max(2,Math.round(w*.7)), rows=Math.max(2,Math.round(h*.7))
    const result=[]
    for(let row=0;row<rows;row++) for(let col=0;col<columns;col++){
      result.push([x+(col+noise())/columns*w-50,(y+(row+noise())/rows*h-50)*.64,
        layer*7-12+(noise()-.5)*2,palette[color]])
    }
    return result
  })
}

export function studyScene(canvas){
  const ctx=canvas.getContext?.('2d')
  if(!ctx) return {show(){},destroy(){}}
  const reduced=matchMedia('(prefers-reduced-motion: reduce)')
  let clouds=[], yaw=-.22, pitch=-.13, drag, request=0, revealed=-Infinity
  const scaleLimit=v=>Math.max(-1.1,Math.min(1.1,v))
  function draw(now){
    request=0
    const width=canvas.clientWidth, height=canvas.clientHeight
    if(!width||!height) return
    const dpr=Math.min(devicePixelRatio,2)
    if(canvas.width!==Math.round(width*dpr)||canvas.height!==Math.round(height*dpr)){
      canvas.width=Math.round(width*dpr)
      canvas.height=Math.round(height*dpr)
    }
    ctx.setTransform(dpr,0,0,dpr,0,0)
    ctx.clearRect(0,0,width,height)
    const progress=reduced.matches?1:Math.min(1,Math.max(0,(now-revealed)/750))
    const scatter=(1-progress)**3
    const size=Math.min(width/clouds.length/130,height/92)
    const cy=Math.cos(yaw), sy=Math.sin(yaw), cx=Math.cos(pitch), sx=Math.sin(pitch)
    clouds.forEach((cloud,index)=>{
      const originX=(index+.5)*width/clouds.length
      for(let i=0;i<cloud.length;i++){
        const [x,y,z,color]=cloud[i]
        const depth=z*cy-x*sy
        const angle=i*2.399963
        const perspective=250/(250-(y*sx+depth*cx))
        const px=(x*cy+z*sy+Math.cos(angle)*65*scatter)*size*perspective
        const py=(y*cx-depth*sx+Math.sin(angle)*50*scatter)*size*perspective
        ctx.fillStyle=color
        ctx.globalAlpha=(.57+Math.sin(angle)*.24)*(1-scatter*.72)
        const dot=Math.max(.8,Math.min(2.2,size*.72*perspective))
        ctx.fillRect(originX+px,height*.49+py,dot,dot)
      }
    })
    if(progress<1&&clouds.length) update()
  }
  function update(){if(!request)request=requestAnimationFrame(draw)}
  const resize=new ResizeObserver(update)
  resize.observe(canvas)

  canvas.onpointerdown=e=>{
    if(!clouds.length||e.button!==0)return
    drag={x:e.clientX,y:e.clientY}
    canvas.setPointerCapture(e.pointerId)
  }
  canvas.onpointermove=e=>{
    if(!drag)return
    yaw+=(e.clientX-drag.x)*.009
    pitch=scaleLimit(pitch+(e.clientY-drag.y)*.009)
    drag={x:e.clientX,y:e.clientY}
    update()
  }
  canvas.onpointerup=canvas.onpointercancel=canvas.onlostpointercapture=()=>{drag=null}
  canvas.onkeydown=e=>{
    const delta={ArrowLeft:[-.15,0],ArrowRight:[.15,0],ArrowUp:[0,-.15],ArrowDown:[0,.15]}[e.key]
    if(!delta||!clouds.length)return
    e.preventDefault()
    yaw+=delta[0]
    pitch=scaleLimit(pitch+delta[1])
    update()
  }
  return {
    show(visuals,{animate=false}={}){
      clouds=visuals.filter(Boolean).map(points)
      revealed=animate?performance.now():-Infinity
      update()
    },
    destroy(){resize.disconnect();cancelAnimationFrame(request)}
  }
}
