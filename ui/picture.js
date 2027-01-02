// Editing a picture: pick an area, paint, erase, mirror, crop and correct colour.
// Saving writes a new version beside the original (pictures.py). The first parts have no DOM, so node can test them.
import {api,el,btn,action,row,label,grow,toast} from './surface.js'

// -- masks and areas ------------------------------------------------------------------------------
const clamp=(n,low,high)=>Math.min(high,Math.max(low,n))
export const NEUTRAL={light:0,contrast:0,saturation:0,warmth:0,shadows:0}
export const isNeutral=p=>Object.keys(NEUTRAL).every(k=>!p[k])
const STEPS=15, BUDGET=400*1024*1024   // undo steps, and their bytes

// The connected area whose colour is near the clicked pixel's, as a mask: 255 inside, 0 outside. Fills whole runs.
export function floodFill(data,w,h,x,y,tolerance){
  x=Math.floor(x)
  y=Math.floor(y)
  const out=new Uint8Array(w*h)
  if(x<0||y<0||x>=w||y>=h) return out
  const at=(y*w+x)*4, r=data[at], g=data[at+1], b=data[at+2], a=data[at+3]
  const limit=(clamp(tolerance,0,100)*5.1)**2   // 510 is the furthest apart, with alpha
  const open=i=>{
    if(out[i]) return false
    const j=i*4, dr=data[j]-r, dg=data[j+1]-g, db=data[j+2]-b, da=data[j+3]-a
    return dr*dr+dg*dg+db*db+da*da<=limit
  }
  const stack=[x,y]
  while(stack.length){
    const cy=stack.pop(), cx=stack.pop(), start=cy*w
    if(!open(start+cx)) continue
    let left=cx, right=cx
    while(left>0&&open(start+left-1)) left--
    while(right<w-1&&open(start+right+1)) right++
    for(let i=left;i<=right;i++) out[start+i]=255
    for(const ny of [cy-1,cy+1]){
      if(ny<0||ny>=h) continue
      let inside=false
      for(let i=left;i<=right;i++){
        const free=open(ny*w+i)
        if(free&&!inside) stack.push(i,ny)
        inside=free
      }
    }
  }
  return out
}
// A freehand loop (points in picture pixels) as a mask, by the even-odd rule.
export function polygonMask(points,w,h){
  const out=new Uint8Array(w*h)
  if(points.length<3) return out
  const rows=new Array(h)
  for(let i=0;i<points.length;i++){
    const [x1,y1]=points[i], [x2,y2]=points[(i+1)%points.length]
    if(y1===y2) continue
    const top=Math.max(0,Math.ceil(Math.min(y1,y2)-.5)), bottom=Math.min(h-1,Math.ceil(Math.max(y1,y2)-.5)-1)
    for(let y=top;y<=bottom;y++) (rows[y]||(rows[y]=[])).push(x1+(y+.5-y1)*(x2-x1)/(y2-y1))
  }
  rows.forEach((xs,y)=>{
    xs.sort((p,q)=>p-q)
    for(let k=0;k+1<xs.length;k+=2){
      const from=Math.max(0,Math.ceil(xs[k]-.5)), to=Math.min(w-1,Math.ceil(xs[k+1]-.5)-1)
      for(let x=from;x<=to;x++) out[y*w+x]=255
    }
  })
  return out
}
const maskEmpty=mask=>!mask||!mask.some(Boolean)
// How a new area meets the old one: 'add' joins, 'sub' takes away, anything else replaces.
export function combine(old,fresh,mode){
  if(!old||(mode!=='add'&&mode!=='sub')) return maskEmpty(fresh)?null:fresh
  const out=new Uint8Array(old.length)
  for(let i=0;i<out.length;i++) out[i]=mode==='add'?(old[i]||fresh[i]?255:0):(old[i]&&!fresh[i]?255:0)
  return maskEmpty(out)?null:out
}
export function invertMask(mask,size){
  const out=new Uint8Array(size)
  for(let i=0;i<size;i++) out[i]=mask&&mask[i]?0:255
  return maskEmpty(out)?null:out
}
// Delete the area (keep=false), or keep only the area (keep=true). Returns new pixels; the old are left alone.
export function clearWhere(data,mask,keep){
  const out=new Uint8ClampedArray(data)
  for(let i=0;i<mask.length;i++){
    const m=keep?mask[i]/255:1-mask[i]/255
    if(m<1) out[i*4+3]=Math.round(data[i*4+3]*m)
  }
  return out
}
export function hasTransparency(data){
  for(let i=3;i<data.length;i+=4) if(data[i]<255) return true
  return false
}
// -- changing pixels ------------------------------------------------------------------------------
// Light, contrast, saturation, warmth and shadows, each -100 to 100, inside the mask if there is one.
export function adjustPixels(src,p,mask=null){
  const out=new Uint8ClampedArray(src.length)
  const light=(p.light||0)*.9, c=clamp(p.contrast||0,-100,100)*1.6, push=(259*(c+255))/(255*(259-c))
  const grey=1+(p.saturation||0)/100, warm=(p.warmth||0)*.3, lift=(p.shadows||0)*.6
  for(let i=0;i<src.length;i+=4){
    const m=mask?mask[i>>2]/255:1
    if(m===0){
      out[i]=src[i];out[i+1]=src[i+1];out[i+2]=src[i+2];out[i+3]=src[i+3]
      continue
    }
    const sr=src[i], sg=src[i+1], sb=src[i+2]
    const dark=1-(.2126*sr+.7152*sg+.0722*sb)/255, up=lift*dark*dark+light
    let r=sr+up, g=sg+up, b=sb+up
    r=(r-128)*push+128
    g=(g-128)*push+128
    b=(b-128)*push+128
    const y=.2126*r+.7152*g+.0722*b
    r=y+(r-y)*grey+warm
    g=y+(g-y)*grey+warm*.1
    b=y+(b-y)*grey-warm
    out[i]=sr+(clamp(r,0,255)-sr)*m
    out[i+1]=sg+(clamp(g,0,255)-sg)*m
    out[i+2]=sb+(clamp(b,0,255)-sb)*m
    out[i+3]=src[i+3]
  }
  return out
}
// Mirror left to right ('x') or top to bottom ('y'). `ch` is the numbers per pixel: 4 for colour, 1 for a mask.
export function flip(data,w,h,ch,axis){
  const out=new data.constructor(data.length)
  for(let y=0;y<h;y++) for(let x=0;x<w;x++){
    const from=(y*w+x)*ch, to=((axis==='y'?h-1-y:y)*w+(axis==='y'?x:w-1-x))*ch
    for(let k=0;k<ch;k++) out[to+k]=data[from+k]
  }
  return out
}
// A quarter turn clockwise; the result is h wide and w tall.
export function turn(data,w,h,ch){
  const out=new data.constructor(data.length)
  for(let y=0;y<h;y++) for(let x=0;x<w;x++){
    const from=(y*w+x)*ch, to=(x*h+(h-1-y))*ch
    for(let k=0;k<ch;k++) out[to+k]=data[from+k]
  }
  return out
}
// A dragged box (two corners, picture pixels) as whole pixels inside the picture; null when nothing is left.
export function cropBounds(a,b,w,h){
  const x0=clamp(Math.floor(Math.min(a[0],b[0])),0,w), x1=clamp(Math.ceil(Math.max(a[0],b[0])),0,w)
  const y0=clamp(Math.floor(Math.min(a[1],b[1])),0,h), y1=clamp(Math.ceil(Math.max(a[1],b[1])),0,h)
  return x1>x0&&y1>y0?{x:x0,y:y0,w:x1-x0,h:y1-y0}:null
}
// The part of the picture or mask inside `box`.
export function cropData(data,w,h,ch,box){
  const out=new data.constructor(box.w*box.h*ch)
  for(let y=0;y<box.h;y++){
    const from=((box.y+y)*w+box.x)*ch
    out.set(data.subarray(from,from+box.w*ch),y*box.w*ch)
  }
  return out
}
export const fitScale=(boxW,boxH,w,h)=>Math.max(.01,Math.min(3,boxW/w,boxH/h))
// -- undo steps and words -------------------------------------------------------------------------
// The bytes undo steps hold, counting pixels they share once.
export function bytesOf(steps){
  const seen=new Set()
  let total=0
  for(const s of steps) for(const buffer of [s.data?.buffer,s.mask?.buffer]) if(buffer&&!seen.has(buffer)){seen.add(buffer);total+=buffer.byteLength}
  return total
}
// Drops the oldest steps past the count or the budget.
export function trim(state,steps=STEPS,budget=BUDGET){
  while(state.past.length&&(state.past.length>steps||bytesOf([...state.past,state.cur,...state.future])>budget)) state.past.shift()
  while(state.future.length>steps) state.future.pop()
}
// A colour change in words.
export function adjustWords(p){
  const words=[]
  if(p.light) words.push(p.light>0?'lighter':'darker')
  if(p.contrast) words.push(p.contrast>0?'more contrast':'less contrast')
  if(p.saturation) words.push(p.saturation>0?'richer color':'less color')
  if(p.warmth) words.push(p.warmth>0?'warmer':'cooler')
  if(p.shadows) words.push(p.shadows>0?'lifted shadows':'deeper shadows')
  return words
}
// Every change in one line: "Mirrored, erased an area, warmer".
export function summarize(notes){
  const words=[...new Set(notes)].join(', ')
  return words?words[0].toUpperCase()+words.slice(1):'Edited'
}

// -- the editor -----------------------------------------------------------------------------------
const TOOLS=[['select','Select'],['lasso','Lasso'],['brush','Brush'],['erase','Erase'],['crop','Crop']]
const HINT={select:'Click to pick an area of similar color. Shift adds to it, Alt takes away.',
  lasso:'Draw around what you want. Shift adds to the area, Alt takes away.',
  brush:'Paint. If an area is picked, paint stays inside it.',erase:'Rub out to see-through. If an area is picked, it stays inside it.',
  crop:'Drag the part to keep.'}
const SLIDERS=[['light','Light'],['contrast','Contrast'],['saturation','Color'],['warmth','Warmth'],['shadows','Shadows']]
const MAX_PIXELS=120e6
const drafts=new Map()
export const unsavedPicture=path=>Boolean(drafts.get(path)?.cur.notes.length)

const canvasOf=(w,h)=>Object.assign(document.createElement('canvas'),{width:w,height:h})
const toBase64=blob=>new Promise((go,fail)=>{
  const reader=new FileReader()
  reader.onload=()=>go(String(reader.result).split(',')[1])
  reader.onerror=()=>fail(new Error('This picture could not be read.'))
  reader.readAsDataURL(blob)
})

// Edits a picture inside the open file sheet. Edits stay as a draft until saved or discarded.
export async function editPicture(path,{body,tools,done,saved}){
  body.replaceChildren(el('p','empty-file','Opening…'))
  const file=await api.picture(path)
  const image=await createImageBitmap(new Blob([Uint8Array.from(atob(file.data),c=>c.charCodeAt(0))],{type:file.type}))
  if(image.width*image.height>MAX_PIXELS) throw new Error('This picture is too large to edit here.')
  const base=canvasOf(image.width,image.height), bctx=base.getContext('2d')
  let state=drafts.get(path)
  if(state&&state.hash!==file.hash){
    toast('This picture changed since you started editing, so the earlier edits were set aside.')
    state=null
  }
  if(!state){
    bctx.drawImage(image,0,0)
    const first={w:base.width,h:base.height,data:bctx.getImageData(0,0,base.width,base.height).data,mask:null,notes:[]}
    state={hash:file.hash,past:[],cur:first,future:[]}
  }
  image.close?.()
  drafts.set(path,state)

  let tool='select', tolerance=26, color='#ff5a4f', soft=40, zoom=1, sliders={...NEUTRAL}
  let stroke=null, lasso=null, cropBox=null, cropFrom=null, small=null, pending=null, maskCanvas=null, tint=null
  const w=()=>state.cur.w, h=()=>state.cur.h
  let size=Math.max(4,Math.round(Math.max(w(),h())/60))

  const view=canvasOf(1,1), vctx=view.getContext('2d'), shade=canvasOf(1,1), sctx=shade.getContext('2d')
  const mark=canvasOf(1,1), mctx=mark.getContext('2d')
  view.className='pic-view'
  mark.className='pic-mark'
  const board=el('div','pic-board'), ring=el('div','pic-ring'), crop=el('div','pic-crop'), stage=el('div','pic-stage')
  const hint=el('p','pic-hint glass'), side=el('div','pic-side glass')
  ring.hidden=crop.hidden=true
  board.append(view,mark,crop,ring)
  stage.append(board)
  stage.tabIndex=0
  stage.setAttribute('aria-label','Picture')
  const desk=el('div','pic-desk')
  desk.append(stage,side,hint)
  board.style.touchAction='none'

  const scale=()=>view.getBoundingClientRect().width/w()||1
  const fit=()=>fitScale(stage.clientWidth-28,stage.clientHeight-28,w(),h())
  function layout(){
    const s=fit()*zoom
    board.style.width=Math.round(w()*s)+'px'
    board.style.height=Math.round(h()*s)+'px'
    ring.hidden=true
  }
  // -- drawing it ---------------------------------------------------------------------------------
  // Draws the picture on screen with the stroke in progress, which stays inside the picked area.
  function render(){
    if(view.width!==w()||view.height!==h()){view.width=w();view.height=h()}
    vctx.globalCompositeOperation='source-over'
    vctx.clearRect(0,0,w(),h())
    vctx.drawImage(pending?pending.canvas:base,0,0,w(),h())
    if(stroke) putStroke(vctx,stroke.canvas)
  }
  // Paints or erases with a stroke, inside the picked area when there is one.
  function putStroke(ctx,layer){
    if(state.cur.mask){
      if(shade.width!==w()||shade.height!==h()){shade.width=w();shade.height=h()}
      sctx.clearRect(0,0,w(),h())
      sctx.drawImage(layer,0,0)
      sctx.globalCompositeOperation='destination-in'
      sctx.drawImage(maskFor(),0,0)
      sctx.globalCompositeOperation='source-over'
      layer=shade
    }
    ctx.globalCompositeOperation=tool==='erase'?'destination-out':'source-over'
    ctx.drawImage(layer,0,0)
    ctx.globalCompositeOperation='source-over'
  }
  // The picked area as a canvas, made once for each mask.
  function maskFor(){
    if(maskCanvas?.of===state.cur.mask) return maskCanvas
    const c=canvasOf(w(),h()), data=new Uint8ClampedArray(w()*h()*4), m=state.cur.mask
    for(let i=0;i<m.length;i++) data[i*4+3]=m[i]
    c.getContext('2d').putImageData(new ImageData(data,w(),h()),0,0)
    c.of=state.cur.mask
    return maskCanvas=c
  }
  // The tint and edge of an area, `k` times its size, made once for each mask.
  function tinted(m,ow,oh,k){
    if(tint?.of===m&&tint.width===ow&&tint.height===oh) return tint
    const inside=(x,y)=>x>=0&&y>=0&&x<ow&&y<oh&&m[Math.min(h()-1,Math.floor(y/k))*w()+Math.min(w()-1,Math.floor(x/k))]>127
    const img=mctx.createImageData(ow,oh), d=img.data
    for(let y=0;y<oh;y++) for(let x=0;x<ow;x++) if(inside(x,y)){
      const edge=!inside(x-1,y)||!inside(x+1,y)||!inside(x,y-1)||!inside(x,y+1), i=(y*ow+x)*4
      d[i]=184;d[i+1]=220;d[i+2]=252;d[i+3]=edge?255:46
    }
    img.of=m
    return tint=img
  }
  // Draws the picked area and the lasso, small and stretched to fit.
  function outline(){
    const m=state.cur.mask, k=Math.min(1,1200/Math.max(w(),h())), ow=Math.max(1,Math.round(w()*k)), oh=Math.max(1,Math.round(h()*k))
    mark.width=ow
    mark.height=oh
    mark.hidden=!m&&!lasso
    if(m) mctx.putImageData(tinted(m,ow,oh,k),0,0)
    if(lasso){
      mctx.strokeStyle='#b8dcfc'
      mctx.lineWidth=Math.max(1,1.5/Math.max(.2,scale()*(1/k)))
      mctx.beginPath()
      lasso.forEach(([x,y],i)=>i?mctx.lineTo(x*k,y*k):mctx.moveTo(x*k,y*k))
      mctx.stroke()
    }
  }
  const shown=()=>{layout();render();outline()}

  // -- steps --------------------------------------------------------------------------------------
  // Adds an undo step. Never change pixels in place: steps share what they did not touch.
  function commit(next,note){
    const was=state.cur
    state.past.push(was)
    state.cur={...was,...next,notes:note?[...was.notes,...[].concat(note)]:was.notes}
    state.future=[]
    trim(state)
    small=null
    bar()
    panel()
  }
  // Puts a step's pixels on the base canvas.
  function load(snap){
    if(base.width!==snap.w||base.height!==snap.h){base.width=snap.w;base.height=snap.h}
    bctx.putImageData(new ImageData(snap.data,snap.w,snap.h),0,0)
    small=null
  }
  // Takes the last step of one list and leaves the present one on the other.
  function step(from,to){
    settle(true)
    const next=from.pop()
    if(!next) return
    to.push(state.cur)
    state.cur=next
    load(next)
    shown()
    bar()
    panel()
  }
  const undo=()=>step(state.past,state.future)
  const redo=()=>step(state.future,state.past)
  const pixels=()=>bctx.getImageData(0,0,base.width,base.height).data
  const dirty=()=>state.cur.notes.length>0||!isNeutral(sliders)

  // -- changes ------------------------------------------------------------------------------------
  // Shows the colour sliders on a small copy; applyColour() changes the whole picture.
  function preview(){
    if(isNeutral(sliders)){pending=null;return render()}
    if(!small||small.of!==state.cur){
      const k=Math.min(1,1200/Math.max(w(),h())), sw=Math.max(1,Math.round(w()*k)), sh=Math.max(1,Math.round(h()*k))
      const c=canvasOf(sw,sh), cx=c.getContext('2d',{willReadFrequently:true})
      cx.drawImage(base,0,0,sw,sh)
      let mask=null
      if(state.cur.mask){
        mask=new Uint8Array(sw*sh)
        for(let y=0;y<sh;y++) for(let x=0;x<sw;x++) mask[y*sw+x]=state.cur.mask[Math.min(h()-1,Math.floor(y/k))*w()+Math.min(w()-1,Math.floor(x/k))]
      }
      small={of:state.cur,c,cx,sw,sh,mask,data:cx.getImageData(0,0,sw,sh).data}
    }
    const out=adjustPixels(small.data,sliders,small.mask)
    small.cx.putImageData(new ImageData(out,small.sw,small.sh),0,0)
    pending={canvas:small.c}
    render()
  }
  function applyColour(){
    if(isNeutral(sliders)) return
    const words=adjustWords(sliders), next=adjustPixels(state.cur.data,sliders,state.cur.mask)
    sliders={...NEUTRAL}
    pending=null
    load({...state.cur,data:next})
    commit({data:next},words)
    render()
  }
  // Applies waiting colour changes, or drops them. Call it before any other change.
  function settle(drop){
    if(isNeutral(sliders)) return
    if(drop){sliders={...NEUTRAL};pending=null;render();return}
    applyColour()
  }

  function select(mask,mode){
    settle()
    const next=combine(state.cur.mask,mask,mode)
    commit({mask:next})
    outline()
  }
  const clearArea=keep=>{
    settle()
    const m=state.cur.mask
    if(!m) return
    const data=clearWhere(state.cur.data,m,keep)
    load({...state.cur,data})
    commit({data,mask:null},keep?'kept one area':'deleted an area')
    shown()
  }
  function transform(kind){
    settle()
    const c=state.cur
    let data,mask=c.mask,nw=c.w,nh=c.h
    if(kind==='turn'){
      data=turn(c.data,c.w,c.h,4)
      mask=mask&&turn(mask,c.w,c.h,1)
      nw=c.h
      nh=c.w
    }else{
      const axis=kind==='mirror'?'x':'y'
      data=flip(c.data,c.w,c.h,4,axis)
      mask=mask&&flip(mask,c.w,c.h,1,axis)
    }
    const snap={...c,w:nw,h:nh,data,mask}
    load(snap)
    commit({w:nw,h:nh,data,mask},{mirror:'mirrored',flip:'flipped',turn:'turned'}[kind])
    shown()
  }
  function cropNow(){
    if(!cropBox) return
    settle()
    const c=state.cur, box=cropBox
    const data=cropData(c.data,c.w,c.h,4,box), mask=c.mask&&cropData(c.mask,c.w,c.h,1,box)
    load({...c,w:box.w,h:box.h,data})
    cropBox=null
    crop.hidden=true
    commit({w:box.w,h:box.h,data,mask:maskEmpty(mask)?null:mask},'cropped')
    shown()
  }

  // -- tools and options --------------------------------------------------------------------------
  // The tool row above the picture.
  function bar(){
    const pick=el('div','line wrap pic-tools')
    pick.append(...TOOLS.map(([key,name])=>{
      const b=btn(name,()=>{settle();tool=key;cropBox=null;crop.hidden=true;lasso=null;board.dataset.tool=key;outline();bar();panel()},null,'tab')
      b.setAttribute('aria-pressed',String(tool===key))
      return b
    }),btn('Mirror',()=>transform('mirror'),null,'tab'),btn('Flip',()=>transform('flip'),null,'tab'),btn('Turn',()=>transform('turn'),null,'tab'))
    const back=action('Undo','undo',undo), again=action('Redo','undo',redo), send=btn('Save new version',save,'check','pill primary')
    again.classList.add('pic-redo')
    back.disabled=!state.past.length
    again.disabled=!state.future.length
    send.disabled=!dirty()
    hint.textContent=HINT[tool]
    const held=tools.contains(document.activeElement)
    tools.replaceChildren(pick,grow(),back,again,btn(dirty()?'Discard':'Done',()=>{
      if(dirty()&&!confirm('Discard these edits?')) return
      drafts.delete(path)
      keys.onkeydown=null
      return done()
    }),send)
    if(held) stage.focus({preventScroll:true})
  }
  const slider=(name,min,max,value,set)=>{
    const input=el('input','range'), out=el('output','muted',String(value)), line=el('label','pic-slide')
    Object.assign(input,{type:'range',min,max,value})
    input.setAttribute('aria-label',name)
    const paint=()=>{input.style.setProperty('--at',(input.value-min)/(max-min)*100+'%');out.textContent=input.value}
    input.oninput=()=>{set(Number(input.value));paint()}
    paint()
    line.append(el('span','',name),input,out)
    return line
  }
  // The options beside the picture.
  function panel(){
    const parts=[]
    if(tool==='select') parts.push(el('h3','','Select'),slider('Match',0,100,tolerance,n=>{tolerance=n}))
    if(tool==='brush'||tool==='erase'){
      parts.push(el('h3','',tool==='brush'?'Brush':'Erase'))
      if(tool==='brush'){
        const pick=el('input','pic-color')
        Object.assign(pick,{type:'color',value:color})
        pick.setAttribute('aria-label','Color')
        pick.oninput=()=>{color=pick.value}
        parts.push(row(label('Color'),grow(),pick))
      }
      parts.push(slider('Size',1,Math.max(40,Math.max(w(),h())>>3),size,n=>{size=n;ring.style.setProperty('--d',size*scale()+'px')}),
        slider('Soft edge',0,100,soft,n=>{soft=n}))
    }
    if(tool==='crop'){
      parts.push(el('h3','','Crop'),btn('Crop to this',cropNow,'check','pill primary'))
      parts[parts.length-1].disabled=!cropBox
    }
    if(state.cur.mask){
      const area=el('div','pic-actions')
      area.append(el('h3','','This area'),btn('Delete area',()=>clearArea(false),'close'),btn('Keep only this',()=>clearArea(true),'check'),
        btn('Invert',()=>select(invertMask(state.cur.mask,w()*h()),'replace'),null),btn('Clear selection',()=>select(null,'replace'),null))
      parts.push(area)
    }
    const colour=el('div','pic-colour')
    colour.append(el('h3','',state.cur.mask?'Color, this area':'Color'))
    for(const [key,name] of SLIDERS) colour.append(slider(name,-100,100,sliders[key],n=>{sliders[key]=n;preview();bar();more.hidden=false}))
    const more=row(btn('Apply',()=>{applyColour();panel()},'check'),btn('Reset',()=>{sliders={...NEUTRAL};pending=null;render();bar();panel()},'undo'))
    more.hidden=isNeutral(sliders)
    colour.append(more)
    parts.push(colour)
    const held=side.contains(document.activeElement)
    side.replaceChildren(...parts)
    if(held) stage.focus({preventScroll:true})
  }

  async function save(){
    settle()
    const blobType=hasTransparency(pixels())?'image/png':file.type
    const blob=await new Promise(go=>base.toBlob(go,blobType,.95))
    if(!blob) throw new Error('This picture could not be saved.')
    const result=await api.savePicture(path,state.hash,await toBase64(blob))
    drafts.delete(path)
    keys.onkeydown=null
    await saved({...result,summary:summarize(state.cur.notes)})
  }

  // -- pointer and keys ---------------------------------------------------------------------------
  // Where the pointer is, in picture pixels.
  const where=e=>{
    const r=view.getBoundingClientRect()
    return [(e.clientX-r.left)/r.width*w(),(e.clientY-r.top)/r.height*h()]
  }
  const mode=e=>e.shiftKey?'add':e.altKey?'sub':'replace'
  // One dab of the brush.
  function stamp(x,y){
    const r=Math.max(.5,size/2), g=stroke.cx
    g.fillStyle=tool==='erase'?'#000':color
    if(soft>0){
      const grad=g.createRadialGradient(x,y,r*(1-soft/100),x,y,r), rgb=tool==='erase'?'0,0,0':hexRgb(color)
      grad.addColorStop(0,`rgba(${rgb},1)`)
      grad.addColorStop(1,`rgba(${rgb},0)`)
      g.fillStyle=grad
    }
    g.beginPath()
    g.arc(x,y,r,0,Math.PI*2)
    g.fill()
  }
  // Dabs from the last point to this one.
  function drag(to){
    const from=stroke.last, gap=Math.max(1,size*.18), far=Math.hypot(to[0]-from[0],to[1]-from[1]), steps=Math.max(1,Math.ceil(far/gap))
    for(let i=1;i<=steps;i++) stamp(from[0]+(to[0]-from[0])*i/steps,from[1]+(to[1]-from[1])*i/steps)
    stroke.last=to
    render()
  }
  function markRing(e){
    const hit=tool==='brush'||tool==='erase'
    ring.hidden=!hit
    if(!hit) return
    const r=board.getBoundingClientRect()
    ring.style.setProperty('--d',size*scale()+'px')
    ring.style.left=e.clientX-r.left+'px'
    ring.style.top=e.clientY-r.top+'px'
  }
  board.addEventListener('pointerdown',e=>{
    if(e.button) return
    stage.focus({preventScroll:true})
    const at=where(e)
    if(tool==='select'){
      settle()
      select(floodFill(state.cur.data,w(),h(),at[0],at[1],tolerance),mode(e))
    }else if(tool==='lasso'){
      settle()
      board.setPointerCapture(e.pointerId)
      lasso=[at]
      lasso.how=mode(e)
    }else if(tool==='brush'||tool==='erase'){
      settle()
      board.setPointerCapture(e.pointerId)
      const canvas=canvasOf(w(),h())
      stroke={canvas,cx:canvas.getContext('2d'),last:at}
      stamp(at[0],at[1])
      render()
    }else if(tool==='crop'){
      board.setPointerCapture(e.pointerId)
      cropFrom=at
      cropBox=null
      showCrop()
      panel()
    }
  })
  board.addEventListener('pointermove',e=>{
    markRing(e)
    const at=where(e)
    if(lasso){
      const last=lasso.at(-1)
      if(Math.hypot(at[0]-last[0],at[1]-last[1])*scale()<2) return
      lasso.push(at)
      outline()
    }else if(stroke) drag(at)
    else if(cropFrom){
      cropBox=cropBounds(cropFrom,at,w(),h())
      showCrop()
    }
  })
  function showCrop(){
    crop.hidden=!cropBox
    if(cropBox) Object.assign(crop.style,{left:cropBox.x/w()*100+'%',top:cropBox.y/h()*100+'%',width:cropBox.w/w()*100+'%',height:cropBox.h/h()*100+'%'})
  }
  const lift=e=>{
    if(lasso){
      const loop=lasso, how=loop.how
      lasso=null
      if(e.type==='pointerup'&&loop.length>2) select(polygonMask(loop,w(),h()),how)
      else outline()
    }else if(stroke){
      const made=stroke
      stroke=null
      if(e.type==='pointerup'){
        putStroke(bctx,made.canvas)
        commit({data:pixels()},tool==='erase'?'erased an area':'painted')
      }
      render()
    }else if(cropFrom){
      cropFrom=null
      if(e.type==='pointercancel') cropBox=null
      showCrop()
      panel()
    }
  }
  board.addEventListener('pointerup',lift)
  board.addEventListener('pointercancel',lift)
  board.addEventListener('pointerleave',()=>{ring.hidden=true})

  // zoom around the pointer
  stage.addEventListener('wheel',e=>{
    if(!(e.ctrlKey||e.metaKey)) return
    e.preventDefault()
    const r=board.getBoundingClientRect(), ux=(e.clientX-r.left)/r.width, uy=(e.clientY-r.top)/r.height
    zoom=clamp(zoom*Math.exp(-e.deltaY*.0025),.25,16)
    layout()
    const s=board.getBoundingClientRect()
    stage.scrollLeft+=s.left+ux*s.width-e.clientX
    stage.scrollTop+=s.top+uy*s.height-e.clientY
  },{passive:false})
  // keys, wherever focus is in the sheet
  const keys=body.parentElement||desk
  keys.onkeydown=e=>{
    const key=e.key.toLowerCase()
    if((e.metaKey||e.ctrlKey)&&key==='z'){e.preventDefault();e.shiftKey?redo():undo()}
    else if(key==='escape'&&state.cur.mask){e.preventDefault();e.stopPropagation();select(null,'replace')}
    else if((key==='['||key===']')&&(tool==='brush'||tool==='erase')&&e.target.type!=='color'){
      size=clamp(Math.round(size*(key===']'?1.2:1/1.2)+(key===']'?1:-1)),1,Math.max(40,Math.max(w(),h())>>3))
      ring.style.setProperty('--d',size*scale()+'px')
      panel()
    }
  }
  new ResizeObserver(()=>{layout();outline()}).observe(stage)

  board.dataset.tool=tool
  body.replaceChildren(desk)
  load(state.cur)
  shown()
  bar()
  panel()
  stage.focus({preventScroll:true})
}
const hexRgb=hex=>[1,3,5].map(i=>parseInt(hex.slice(i,i+2),16)).join(',')
