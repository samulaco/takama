// What agents draw on a board besides words, files and diagrams: slides, charts and 3D scenes.
// Draws only data the host checked in shapes.py; never run an agent's code here.
import {el,btn,action,row,label,grow,safeColor,basename,svgEl} from './surface.js'
import {thumbnail,kindOf,address,draggable} from './files.js'

const still=matchMedia('(prefers-reduced-motion:reduce)')

// -- slides ---------------------------------------------------------------------------------------

function picture(path){
  if(kindOf(path)==='image') return draggable(thumbnail(path),path)
  if(kindOf(path)==='video'){
    const v=el('video','thumb')
    v.controls=true
    v.preload='metadata'
    address(path).then(url=>{v.src=url},()=>v.remove())
    return v
  }
  return el('div','slide-file',basename(path))
}
// One slide: a picture, words, or both.
function leaf(slide){
  const page=el('div','slide'), words=el('div','slide-words')
  if(slide.title) words.append(el('h3','',slide.title))
  if(slide.text) words.append(el('p','',slide.text))
  page.classList.add(slide.path?(words.childElementCount?'both':'full'):'words')
  if(slide.path) page.append(picture(slide.path))
  if(words.childElementCount) page.append(words)
  return page
}
// Slides on the board, with a full-screen Present.
export function slides(box,node){
  const all=node.slides, view=el('div','slides'), shown=el('div','slide-view'), count=label('')
  view.tabIndex=0
  view.setAttribute('aria-label',(node.title||'Slides')+', '+all.length)
  let at=0
  const show=(to,where=shown)=>{
    at=Math.max(0,Math.min(all.length-1,to))
    where.replaceChildren(leaf(all[at]))
    count.textContent=at+1+' / '+all.length
  }
  const turn=(e,where)=>{
    const by={ArrowRight:1,' ':1,PageDown:1,ArrowLeft:-1,PageUp:-1}[e.key]
    if(!by) return
    e.preventDefault()
    e.stopPropagation()
    show(at+by,where)
  }
  const present=()=>{
    const over=el('dialog','present'), page=el('div','slide-view'), back=document.activeElement
    over.setAttribute('aria-label',node.title||'Slides')
    over.append(page,action('Close','close',()=>over.close()))
    over.onkeydown=e=>turn(e,page)
    page.onclick=e=>{if(!e.target.closest('video')) show(at+(e.clientX<innerWidth*.3?-1:1),page)}
    over.onclose=()=>{over.remove();show(at);back?.focus?.()}
    document.body.append(over)
    over.showModal()
    show(at,page)
  }
  view.onkeydown=e=>turn(e)
  view.append(shown,row(btn('Present',present,'expand'),grow(),count,action('Previous slide','back',()=>show(at-1)),action('Next slide','next',()=>show(at+1))))
  box.append(view)
  show(0)
}

// -- charts ---------------------------------------------------------------------------------------

const SERIES=['#3987e5','#199e70','#c98500','#9085e9','#e66767']   // color-blind safe in this order
const tidy=v=>Math.abs(v)>=1e6?+(v/1e6).toFixed(1)+'M':Math.abs(v)>=1e4?+(v/1e3).toFixed(1)+'k':String(+v.toFixed(2))
// Round numbers for an axis from `low` to `high`.
export function ticks(low,high,about=4){
  if(low===high){low-=1;high+=1}
  const raw=(high-low)/about, size=10**Math.floor(Math.log10(raw)), by=[1,2,2.5,5,10].map(k=>k*size).find(k=>k>=raw)
  const from=Math.floor(low/by)*by, out=[]
  for(let v=from;v<high+by*.999;v+=by) out.push(+v.toPrecision(12))
  return out
}
// Bars, lines or dots, redrawn to fit its box, with the same numbers as a table. Returns its cleanup.
export function chart(box,node){
  const c=node.chart, unit=c.unit?' '+c.unit:'', bars=c.type==='bars', tone=i=>safeColor(c.series[i].color,SERIES[i])
  const wrap=el('figure','drawn-chart'), tip=el('div','chart-tip')
  tip.hidden=true
  const named=c.series.length>1
  if(named||c.series[0].name){
    const key=el('figcaption','chart-key')
    c.series.forEach((s,i)=>{
      const name=el('span','',s.name||'Series '+(i+1))
      if(named){const dot=el('i','');dot.style.background=tone(i);name.prepend(dot)}
      key.append(name)
    })
    wrap.append(key)
  }
  const plot=el('div','chart-plot'), all=c.series.flatMap(s=>s.values)
  wrap.append(plot,tip)
  box.append(wrap)
  const marks=ticks(Math.min(bars?0:Infinity,...all),Math.max(bars?0:-Infinity,...all))
  const draw=()=>{
    const W=plot.clientWidth, H=plot.clientHeight
    if(W<40||H<40) return
    const left=Math.max(...marks.map(m=>tidy(m).length))*7+12, top=8, bottom=24, w=W-left-8, h=H-top-bottom
    const low=marks[0], high=marks[marks.length-1], y=v=>top+h*(1-(v-low)/(high-low)), n=c.labels.length, band=w/n, x=i=>left+band*(i+.5)
    const svg=svgEl('svg',{viewBox:`0 0 ${W} ${H}`,width:W,height:H,role:'img','aria-label':(node.title||'Chart')+(unit?', in'+unit:'')})
    for(const m of marks){
      svgEl('line',{x1:left,x2:W-8,y1:y(m),y2:y(m),class:m===0?'axis':'grid'},svg)
      svgEl('text',{x:left-8,y:y(m)+4,class:'tick end'},svg).textContent=tidy(m)
    }
    const room=Math.max(1,Math.ceil(Math.max(...c.labels.map(t=>Math.min(t.length,14)))*6.6/band))
    c.labels.forEach((t,i)=>{if(i%room===0) svgEl('text',{x:x(i),y:H-7,class:'tick'},svg).textContent=t.length>14?t.slice(0,13)+'…':t})
    const guide=svgEl('line',{y1:top,y2:top+h,class:'guide',visibility:'hidden'},svg)
    const each=Math.min(24,(band*.74-(c.series.length-1)*2)/c.series.length)
    c.series.forEach((s,k)=>{
      const color=tone(k)
      if(bars) s.values.forEach((v,i)=>{
        const bx=x(i)-(each*c.series.length+2*(c.series.length-1))/2+k*(each+2), y0=y(Math.max(low,Math.min(0,high))), y1=y(v),
          r=Math.min(4,each/2,Math.abs(y1-y0)), dir=y1<y0?1:-1
        svgEl('path',{d:`M${bx} ${y0}V${y1+r*dir}Q${bx} ${y1} ${bx+r} ${y1}H${bx+each-r}Q${bx+each} ${y1} ${bx+each} ${y1+r*dir}V${y0}Z`,fill:color},svg)
      })
      else{
        if(c.type==='line') svgEl('polyline',{points:s.values.map((v,i)=>x(i)+','+y(v)).join(' '),stroke:color,class:'trace'},svg)
        if(c.type==='dots'||n<=12) s.values.forEach((v,i)=>svgEl('circle',{cx:x(i),cy:y(v),r:4.5,fill:color,class:'dot'},svg))
      }
    })
    svg.onpointermove=e=>{
      const r=svg.getBoundingClientRect(), i=Math.max(0,Math.min(n-1,Math.floor(((e.clientX-r.left)/r.width*W-left)/band)))
      guide.setAttribute('x1',x(i))
      guide.setAttribute('x2',x(i))
      guide.setAttribute('visibility','visible')
      tip.replaceChildren(el('b','',c.labels[i]),...c.series.map((s,k)=>{
        const line=el('span','',(named?(s.name||'Series '+(k+1))+' · ':'')+tidy(s.values[i])+unit)
        if(named){const dot=el('i','');dot.style.background=tone(k);line.prepend(dot)}
        return line
      }))
      tip.hidden=false
      const a=x(i)/W
      tip.style.left=a*100+'%'
      tip.style.translate=a>.6?'calc(-100% - 12px)':'12px'
    }
    svg.onpointerleave=()=>{tip.hidden=true;guide.setAttribute('visibility','hidden')}
    plot.replaceChildren(svg)
  }
  const table=el('table','chart-table'), head=el('tr')
  head.append(el('th','',''),...c.series.map((s,i)=>el('th','',s.name||'Series '+(i+1))))
  table.append(head,...c.labels.map((t,i)=>{const tr=el('tr');tr.append(el('th','',t),...c.series.map(s=>el('td','',tidy(s.values[i])+unit)));return tr}))
  table.hidden=true
  const flip=action('Show as a table','panel',()=>{
    table.hidden=!table.hidden
    plot.hidden=!table.hidden
    flip.setAttribute('aria-pressed',String(!table.hidden))
    if(!plot.hidden) draw()
  })
  flip.classList.add('chart-flip')
  wrap.append(table,flip)
  const sized=new ResizeObserver(draw)
  sized.observe(plot)
  return ()=>sized.disconnect()
}

// -- 3D scenes ------------------------------------------------------------------------------------

const TAU=Math.PI*2
let engine
// A shape one unit across, as triangles: x, y, z and the normal for each corner.
function solid(shape){
  const p=[]
  const tri=(a,b,c,na,nb,nc)=>p.push(...a,...na,...b,...(nb||na),...c,...(nc||na))
  const turnAround=(profile,seg=40)=>{   // [radius, height, normal r, normal y]
    for(let i=0;i<seg;i++) for(let k=0;k<profile.length-1;k++){
      const at=(q,a)=>[[Math.cos(a)*q[0],q[1],Math.sin(a)*q[0]],[Math.cos(a)*q[2],q[3],Math.sin(a)*q[2]]]
      const a=i/seg*TAU, b=(i+1)/seg*TAU, [p0,n0]=at(profile[k],a), [p1,n1]=at(profile[k],b), [p2,n2]=at(profile[k+1],a), [p3,n3]=at(profile[k+1],b)
      tri(p0,p2,p1,n0,n2,n1)
      tri(p1,p2,p3,n1,n2,n3)
    }
  }
  if(shape==='box') for(const [axis,s] of [[0,1],[0,-1],[1,1],[1,-1],[2,1],[2,-1]]){
    const n=[0,0,0], at=(u,v)=>{const q=[0,0,0];q[axis]=s*.5;q[(axis+1)%3]=u*.5;q[(axis+2)%3]=v*.5;return q}
    n[axis]=s
    tri(at(-1,-1),at(1,-1),at(1,1),n)
    tri(at(-1,-1),at(1,1),at(-1,1),n)
  }else if(shape==='plane'){
    tri([-.5,0,-.5],[.5,0,-.5],[.5,0,.5],[0,1,0])
    tri([-.5,0,-.5],[.5,0,.5],[-.5,0,.5],[0,1,0])
  }else if(shape==='sphere') turnAround(Array.from({length:25},(_,i)=>{
    const a=-Math.PI/2+i/24*Math.PI
    return [.5*Math.cos(a),.5*Math.sin(a),Math.cos(a),Math.sin(a)]
  }))
  else if(shape==='cylinder') turnAround([[0,-.5,0,-1],[.5,-.5,0,-1],[.5,-.5,1,0],[.5,.5,1,0],[.5,.5,0,1],[0,.5,0,1]])
  else if(shape==='cone') turnAround([[0,-.5,0,-1],[.5,-.5,0,-1],[.5,-.5,.89,.45],[0,.5,.89,.45]])
  else turnAround(Array.from({length:25},(_,i)=>{const a=i/24*TAU;return [.36+.14*Math.cos(a),.14*Math.sin(a),Math.cos(a),Math.sin(a)]}),56)
  return new Float32Array(p)
}
// The one hidden WebGL canvas that draws every scene; each scene copies its picture from it. Null without WebGL.
function start3d(){
  const canvas=document.createElement('canvas'), gl=canvas.getContext('webgl2',{antialias:true,alpha:true,premultipliedAlpha:true,preserveDrawingBuffer:true})
  if(!gl) return null
  const make=(type,text)=>{const s=gl.createShader(type);gl.shaderSource(s,text);gl.compileShader(s);return s}
  const prog=gl.createProgram()
  gl.attachShader(prog,make(gl.VERTEX_SHADER,`#version 300 es
    layout(location=0) in vec3 p; layout(location=1) in vec3 n;
    uniform mat4 view, model; uniform mat3 turn; uniform vec3 size; out vec3 nn, at;
    void main(){ vec4 w=model*vec4(p*size,1.); at=w.xyz; nn=turn*(n/size); gl_Position=view*w; }`))
  gl.attachShader(prog,make(gl.FRAGMENT_SHADER,`#version 300 es
    precision highp float; in vec3 nn, at; uniform vec3 tint, eye; out vec4 c;
    void main(){
      vec3 n=normalize(nn), look=normalize(eye-at); if(dot(n,look)<0.) n=-n;
      vec3 key=normalize(vec3(.5,.85,.55)), rim=normalize(vec3(-.7,.2,-.6));
      float light=.26+.16*n.y+.72*max(0.,dot(n,key)); float edge=pow(1.-max(0.,dot(n,look)),3.);
      float shine=pow(max(0.,dot(reflect(-key,n),look)),28.)*.22;
      c=vec4(pow(tint,vec3(2.2))*light+vec3(.55,.7,1.)*(edge*.16+.35*max(0.,dot(n,rim))*edge)+shine,1.);
      c.rgb=pow(c.rgb,vec3(1./2.2));
    }`))
  gl.linkProgram(prog)
  if(!gl.getProgramParameter(prog,gl.LINK_STATUS)) return null
  gl.useProgram(prog)
  gl.enable(gl.DEPTH_TEST)
  const at=Object.fromEntries(['view','model','turn','size','tint','eye'].map(k=>[k,gl.getUniformLocation(prog,k)])), shapes=new Map()
  const shape=name=>{
    let s=shapes.get(name)
    if(!s){
      const data=solid(name), vao=gl.createVertexArray()
      gl.bindVertexArray(vao)
      gl.bindBuffer(gl.ARRAY_BUFFER,gl.createBuffer())
      gl.bufferData(gl.ARRAY_BUFFER,data,gl.STATIC_DRAW)
      for(const i of [0,1]){gl.enableVertexAttribArray(i);gl.vertexAttribPointer(i,3,gl.FLOAT,false,24,i*12)}
      shapes.set(name,s={vao,count:data.length/6})
    }
    return s
  }
  return {canvas,draw(objects,{w,h,view,eye}){
    if(canvas.width<w||canvas.height<h){canvas.width=Math.max(w,canvas.width);canvas.height=Math.max(h,canvas.height)}
    gl.viewport(0,canvas.height-h,w,h)
    gl.clearColor(0,0,0,0)
    gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT)
    gl.uniformMatrix4fv(at.view,false,view)
    gl.uniform3fv(at.eye,eye)
    for(const o of objects){
      const s=shape(o.shape), t=o.turned
      gl.uniformMatrix4fv(at.model,false,[t[0],t[1],t[2],0,t[3],t[4],t[5],0,t[6],t[7],t[8],0,...o.at,1])
      gl.uniformMatrix3fv(at.turn,false,t)
      gl.uniform3fv(at.size,o.size)
      gl.uniform3fv(at.tint,o.tint)
      gl.bindVertexArray(s.vao)
      gl.drawArrays(gl.TRIANGLES,0,s.count)
    }
  }}
}
// Degrees about x, y and z as a 3 by 3 rotation: the columns of Ry·Rx·Rz.
export function turned([a,b,c]=[0,0,0]){
  const [x,y,z]=[a,b,c].map(v=>v*Math.PI/180), [cx,sx,cy,sy,cz,sz]=[Math.cos(x),Math.sin(x),Math.cos(y),Math.sin(y),Math.cos(z),Math.sin(z)]
  return [cy*cz+sy*sx*sz,cx*sz,-sy*cz+cy*sx*sz,-cy*sz+sy*sx*cz,cx*cz,sy*sz+cy*sx*cz,sy*cx,-sx,cy*cx]
}
// The view matrix and eye for a camera `far` from `mid`.
function camera(yaw,pitch,far,mid,ratio){
  const eye=[mid[0]+far*Math.cos(pitch)*Math.sin(yaw),mid[1]+far*Math.sin(pitch),mid[2]+far*Math.cos(pitch)*Math.cos(yaw)]
  const norm=v=>{const l=Math.hypot(...v)||1;return v.map(n=>n/l)}, cross=(a,b)=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]],
    dot=(a,b)=>a[0]*b[0]+a[1]*b[1]+a[2]*b[2]
  const f=norm(eye.map((v,i)=>v-mid[i])), s=norm(cross([0,1,0],f)), u=cross(f,s)
  const k=2.2, near=far*.02, deep=far*8, fx=ratio<1?k:k/ratio, fy=ratio<1?k*ratio:k, zz=(near+deep)/(near-deep), zw=2*near*deep/(near-deep)
  const V=[[...s,-dot(s,eye)],[...u,-dot(u,eye)],[...f,-dot(f,eye)]]
  const view=[]
  for(let c=0;c<4;c++) view.push(fx*V[0][c],fy*V[1][c],zz*V[2][c]+(c===3?zw:0),-V[2][c])
  return {view,eye}
}
// A 3D scene that turns by itself until it is touched. Returns its cleanup.
export function scene(box,node){
  engine??=start3d()||false
  if(!engine){box.append(el('p','empty-file','This device can’t draw 3D. The scene has '+node.scene.objects.length+' objects.'));return}
  const objects=node.scene.objects.map(o=>({shape:o.shape,at:o.at,size:o.size.map(v=>Math.max(v,.001)),turned:turned(o.turn),
    tint:[1,3,5].map(i=>parseInt(safeColor(o.color,'#c9d6e6').slice(i,i+2),16)/255)}))
  const low=[0,1,2].map(i=>Math.min(...objects.map(o=>o.at[i]-o.size[i]/2))), high=[0,1,2].map(i=>Math.max(...objects.map(o=>o.at[i]+o.size[i]/2)))
  const mid=low.map((v,i)=>(v+high[i])/2), reach=Math.max(.2,Math.hypot(...low.map((v,i)=>high[i]-v))/2)
  const canvas=el('canvas','drawn-scene'), g=canvas.getContext('2d')
  canvas.tabIndex=0
  canvas.setAttribute('role','img')
  canvas.setAttribute('aria-label',(node.title||'3D scene')+': '+objects.length+' objects. Drag, or use the arrow keys, to turn it.')
  let yaw=.7, pitch=.42, far=reach*2.6, drag=null, frame=0, spin=!still.matches, over=false
  const paint=()=>{
    frame=0
    const dpr=Math.min(2,devicePixelRatio||1), w=Math.round(canvas.clientWidth*dpr), h=Math.round(canvas.clientHeight*dpr)
    if(w<8||h<8||!canvas.isConnected) return
    if(canvas.width!==w||canvas.height!==h){canvas.width=w;canvas.height=h}
    engine.draw(objects,{w,h,...camera(yaw,pitch,far,mid,w/h)})
    g.clearRect(0,0,w,h)
    g.drawImage(engine.canvas,0,0,w,h,0,0,w,h)
    if(spin&&!document.hidden&&!over){yaw+=.0032;ask()}
  }
  const ask=()=>{frame||=requestAnimationFrame(paint)}
  canvas.onpointerdown=e=>{spin=false;drag=[e.clientX,e.clientY,yaw,pitch];canvas.setPointerCapture(e.pointerId);e.stopPropagation()}
  canvas.onpointermove=e=>{
    if(!drag) return
    yaw=drag[2]-(e.clientX-drag[0])*.008
    pitch=Math.max(-.3,Math.min(1.5,drag[3]+(e.clientY-drag[1])*.006))
    ask()
  }
  canvas.onpointerup=canvas.onpointercancel=()=>{drag=null}
  canvas.onpointerenter=()=>{over=true}
  canvas.onpointerleave=()=>{over=false;ask()}
  canvas.addEventListener('wheel',e=>{
    if(!e.ctrlKey&&!e.metaKey&&document.activeElement!==canvas) return
    e.preventDefault()
    e.stopPropagation()
    far=Math.max(reach*.8,Math.min(reach*8,far*Math.exp(e.deltaY*.002)))
    ask()
  },{passive:false})
  canvas.onkeydown=e=>{
    const by={ArrowLeft:[-.1,0],ArrowRight:[.1,0],ArrowUp:[0,.08],ArrowDown:[0,-.08]}[e.key]
    if(!by) return
    e.preventDefault()
    e.stopPropagation()
    spin=false
    yaw+=by[0]
    pitch=Math.max(-.3,Math.min(1.5,pitch+by[1]))
    ask()
  }
  box.append(canvas)
  const sized=new ResizeObserver(ask)
  sized.observe(canvas)
  document.addEventListener('visibilitychange',ask)
  return ()=>{cancelAnimationFrame(frame);sized.disconnect();document.removeEventListener('visibilitychange',ask)}
}
