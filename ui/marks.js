// Marking up a PDF and editing its words. Saving writes a new version (pages.py).
// A point is [x, y] and a box [x, y, width, height], as fractions of the page.
import {api,el,btn,action,grow,toast} from './surface.js'

// -- tools and choices ----------------------------------------------------------------------------
const SVG='http://www.w3.org/2000/svg'
const COLORS=[['#ff5a4f','Red'],['#ffd35c','Yellow'],['#6db8ff','Blue'],['#101318','Black']]
const TOOLS=[['pen','Draw'],['highlight','Highlight'],['note','Note'],['replace','Edit text'],['move','Move']]
const HINT={pen:'Draw on the page.',highlight:'Drag over what matters.',note:'Drag a box where the note goes.',
  replace:'Click a word or drag across words on one line. Enter accepts, Escape cancels.',
  move:'Drag an annotation to move it. Select any mark and press Delete to remove it.'}
const drafts=new Map()
export const unsaved=path=>Boolean(drafts.get(path)?.marks.length)
const svg=(tag,attrs)=>{
  const out=document.createElementNS(SVG,tag)
  for(const [k,v] of Object.entries(attrs)) out.setAttribute(k,v)
  return out
}
// -- boxes and colours ----------------------------------------------------------------------------
const within=n=>Math.min(1,Math.max(0,n))
export const boxOf=(a,b)=>{
  const u=Math.min(a[0],b[0]), v=Math.min(a[1],b[1])
  return [u,v,Math.abs(a[0]-b[0]),Math.abs(a[1]-b[1])]
}
// The box to look for words in: the drag, or the point clicked, never thinner than a thousandth of the page.
function textSelection(a,b,click){
  const [u,v,w,h]=boxOf(a,click?a:b)
  const minimum=.001
  return [
    Math.min(1-Math.max(w,minimum),Math.max(0,u-Math.max(0,minimum-w)/2)),
    Math.min(1-Math.max(h,minimum),Math.max(0,v-Math.max(0,minimum-h)/2)),
    Math.max(w,minimum),Math.max(h,minimum),
  ]
}
const overlaps=([x,y,w,h],[u,v,a,b])=>
  Math.min(x+w,u+a)-Math.max(x,u)>1e-8 && Math.min(y+h,v+b)-Math.max(y,v)>1e-8

// A mark moved by a distance, kept on its page. An edit of the page's own words stays where it is.
export function shift(mark,du,dv){
  if(mark.kind==='replace') return mark
  const at=mark.points||[[mark.rect[0],mark.rect[1]],[mark.rect[0]+mark.rect[2],mark.rect[1]+mark.rect[3]]]
  const hold=(d,i)=>Math.min(1-Math.max(...at.map(p=>p[i])),Math.max(-Math.min(...at.map(p=>p[i])),d))
  const u=hold(du,0), v=hold(dv,1)
  return mark.points?{...mark,points:mark.points.map(p=>[within(p[0]+u),within(p[1]+v)])}:
    {...mark,rect:[within(mark.rect[0]+u),within(mark.rect[1]+v),mark.rect[2],mark.rect[3]]}
}
// The page's colors inside a box: `paper` fills it, and `ink` stands furthest from that.
export function tones(pixels){
  const seen=new Map()
  for(let i=0;i<pixels.length;i+=4){
    const key=(pixels[i]>>3<<10)|(pixels[i+1]>>3<<5)|pixels[i+2]>>3
    const hit=seen.get(key)
    if(hit) hit[0]++
    else seen.set(key,[1,pixels[i],pixels[i+1],pixels[i+2]])
  }
  const all=[...seen.values()].sort((a,b)=>b[0]-a[0]), hex=c=>'#'+c.slice(1).map(n=>n.toString(16).padStart(2,'0')).join('')
  if(!all.length) return {paper:'#ffffff',ink:'#000000'}
  const paper=all[0], least=pixels.length/4/400, far=c=>Math.hypot(c[1]-paper[1],c[2]-paper[2],c[3]-paper[3])
  const ink=all.filter(c=>c[0]>=least).sort((a,b)=>far(b)-far(a))[0]
  return {paper:hex(paper),ink:far(ink)>60?hex(ink):paper[1]+paper[2]+paper[3]>384?'#000000':'#ffffff'}
}

// -- marking up a PDF -----------------------------------------------------------------------------
// Marks up a PDF inside the open file sheet. Marks stay as a draft until saved or discarded.
export async function markUp(path,{body,tools,done,saved}){
  body.replaceChildren(el('p','empty-file','Opening…'))
  const info=await api.pdf(path)
  const draft=drafts.get(path)||{marks:[],hash:info.hash}
  if(draft.hash!==info.hash) toast('This PDF changed since you marked it up, so check that your marks still fit.')
  drafts.set(path,draft)
  let tool='pen', color=COLORS[0][0], chosen=null, writing=null, selection=0   // selection: drops late answers
  const sheets=[], list=el('div','pdf-pages'), hint=el('p','pdf-hint glass'), past=[]
  const redraw=()=>{sheets.forEach(s=>s.draw());bar()}
  const change=marks=>{
    selection++
    past.push(draft.marks)
    draft.marks=marks
    redraw()
  }
  const undo=()=>{
    selection++
    if(!past.length) return
    draft.marks=past.pop()
    chosen=null
    redraw()
  }
  const drop=()=>{
    if(!chosen) return
    const gone=chosen
    chosen=null
    change(draft.marks.filter(m=>m!==gone))
  }

  function bar(){
    const pick=el('div','line pdf-tools')
    pick.append(...TOOLS.map(([key,name])=>{
      const b=btn(name,()=>{selection++;writing?.keep();tool=key;chosen=null;list.dataset.tool=key;redraw()},null,'tab')
      b.setAttribute('aria-pressed',String(tool===key))
      return b
    }))
    const dots=el('div','line pdf-colors')
    if(tool!=='replace'&&tool!=='move') dots.append(...COLORS.map(([value,name])=>{
      const b=btn(name,()=>{color=value;bar()},null,'pdf-color icon-only')
      b.style.setProperty('--tone',value)
      b.setAttribute('aria-pressed',String(color===value))
      return b
    }))
    const back=action('Undo','undo',undo), send=btn('Save new version',async()=>{
      selection++
      writing?.keep()
      if(!draft.marks.length) return
      const result=await api.markPdf(path,draft.hash,draft.marks)
      drafts.delete(path)
      await saved(result)
    },'check','pill primary')
    back.disabled=!past.length
    send.disabled=!draft.marks.length
    hint.textContent=HINT[tool]
    tools.replaceChildren(pick,dots,grow(),back,...(chosen?[btn('Remove',drop,'close')]:[]),btn(draft.marks.length?'Discard':'Done',()=>{
      if(draft.marks.length&&!confirm('Discard these marks?')) return
      selection++
      drafts.delete(path)
      return done()
    }),send)
  }

  // -- one page -----------------------------------------------------------------------------------
  function sheetOf(page,index){
    const box=el('div','pdf-page'), canvas=el('canvas'), layer=svg('svg',{viewBox:`0 0 ${page.w} ${page.h}`})
    box.style.aspectRatio=page.w+'/'+page.h
    box.style.setProperty('--ratio',page.w/page.h)
    layer.setAttribute('role','img')
    layer.setAttribute('aria-label','Page '+(index+1)+' of '+info.pages.length)
    box.append(canvas,layer)
    let live=null, from=null, drawn=0, dragStart=null
    const editing=()=>draft.marks.filter(m=>m.page===index&&(m.kind==='replace'||m.kind==='retype'))
    const place=e=>{
      const r=layer.getBoundingClientRect()
      return [within((e.clientX-r.left)/r.width),within((e.clientY-r.top)/r.height)]
    }
    // The page's picture, fetched again when a wider one is needed.
    async function load(){
      const width=Math.min(2400,Math.round(box.clientWidth*Math.min(2,devicePixelRatio||1)))
      if(width<=drawn) return
      drawn=width
      const {png}=await api.pdfPage(path,index,width)
      const bits=Uint8Array.from(atob(png),c=>c.charCodeAt(0)), image=await createImageBitmap(new Blob([bits],{type:'image/png'}))
      canvas.width=image.width
      canvas.height=image.height
      canvas.getContext('2d',{willReadFrequently:true}).drawImage(image,0,0)
    }
    function shape(m){
      const g=svg('g',{class:'pdf-mark '+m.kind+(m===chosen?' chosen':'')})
      if(m.kind==='pen') g.append(svg('polyline',{points:m.points.map(([u,v])=>u*page.w+','+v*page.h).join(' '),fill:'none',stroke:m.color,
        'stroke-width':m.width,'stroke-linecap':'round','stroke-linejoin':'round'}))
      else{
        const [u,v,w,h]=m.rect, at={x:u*page.w,y:v*page.h,width:w*page.w,height:h*page.h}
        if(m.paper){
          const hold=svg('foreignObject',at), words=el('div','pdf-words',m.text)
          Object.assign(words.style,{background:m.kind==='note'?m.paper:'none',color:m.color,fontSize:m.size+'px'})
          if(m.kind==='retype'||m.kind==='replace') g.append(svg('rect',{...at,fill:m.paper}))
          if(m.kind==='replace'){
            words.style.fontWeight=m.bold?'bold':'normal'
            words.style.fontStyle=m.italic?'italic':'normal'
          }
          if(m.font) words.style.fontFamily=`"${m.font}",Helvetica,sans-serif`
          hold.append(words)
          g.append(hold)
        }else g.append(svg('rect',{...at,fill:m.color,'fill-opacity':.34}))
      }
      g.addEventListener('pointerdown',e=>{
        if(tool!=='move'||e.button) return
        e.stopPropagation()
        chosen=m
        if(m.kind!=='replace'){
          layer.setPointerCapture(e.pointerId)
          from=place(e)
          live=m
        }
        list.focus({preventScroll:true})
        draw()
        bar()
      })
      g.addEventListener('dblclick',()=>{if(tool==='move'&&m.paper&&m.kind!=='replace') write(m,m)})
      return g
    }
    function draw(){
      const here=draft.marks.filter(m=>m.page===index).map(m=>m===chosen&&live&&tool==='move'?live:m)
      layer.replaceChildren(...here.map(shape))
      if(live&&tool!=='move') layer.append(shape(live))
    }
    // Opens a field on the page for a mark's words. `old` is the mark it replaces.
    function write(mark,old){
      writing?.keep()
      const replacing=mark.kind==='replace', scale=box.clientWidth/page.w, [u,v,w,h]=mark.rect
      const pad=el(replacing?'input':'textarea','pdf-pad'+(replacing?' pdf-text-edit':''))
      pad.setAttribute('aria-label',replacing?'Edit selected PDF text':mark.kind==='note'?'Note':'New words')
      pad.value=mark.text||''
      Object.assign(pad.style,
        {left:u*100+'%',top:v*100+'%',width:w*100+'%',height:h*100+'%',background:mark.paper,color:mark.color,fontSize:mark.size*scale+'px'})
      if(mark.font) pad.style.fontFamily=`"${mark.font}",Helvetica,sans-serif`
      if(replacing){
        const width=Math.min(1,Math.max(w,150/box.clientWidth))
        pad.style.left=Math.min(u,1-width)*100+'%'
        pad.style.width=width*100+'%'
        pad.style.top=Math.max(0,Math.min(v,1-24/box.clientHeight))*100+'%'
        pad.style.fontWeight=mark.bold?'bold':'normal'
        pad.style.fontStyle=mark.italic?'italic':'normal'
      }
      const end=keep=>{
        if(writing!==mine) return
        writing=null
        pad.remove()
        const text=pad.value.trim()
        if(keep&&text&&text!==(old?.text||(replacing?mark.original:null))){
          const remaining=draft.marks.filter(m=>m!==old)
          change(replacing&&text===mark.original?remaining:[...remaining,{...mark,text}])
        }
        else draw()
      }
      const mine={keep:()=>end(true)}
      writing=mine
      pad.onkeydown=e=>{
        e.stopPropagation()
        if(e.isComposing) return
        if(e.key==='Escape'||e.key==='Enter'&&(replacing||e.metaKey||e.ctrlKey)){
          e.preventDefault()
          end(e.key==='Enter')
          list.focus({preventScroll:true})
        }
      }
      if(!replacing) pad.onblur=()=>end(true)
      box.append(pad)
      pad.focus()
      pad.select()
    }
    // Finds the PDF's own words in a box and opens them for editing.
    async function editText(rect,click){
      if(draft.hash!==info.hash) return toast('This PDF changed. Discard the old marks before editing it again.')
      const previous=click&&editing().find(m=>m.kind==='replace'&&overlaps(m.rect,rect))
      if(previous) return write(previous,previous)
      const request=++selection
      try{
        const {edit,reason}=await api.pdfWords(path,index,rect)
        if(request!==selection||!box.isConnected) return
        if(!edit) return toast(reason||'Select editable PDF text on one line.')
        if(editing().some(m=>overlaps(m.rect,edit.rect))) return toast('That selection overlaps a pending text edit. Click the existing edit to revise it.')
        await load()
        if(request!==selection||!box.isConnected) return
        const [x,y,w,h]=edit.rect, left=Math.floor(x*canvas.width), top=Math.floor(y*canvas.height)
        const width=Math.max(1,Math.ceil((x+w)*canvas.width)-left)
        const height=Math.max(1,Math.ceil((y+h)*canvas.height)-top)
        const {paper}=tones(canvas.getContext('2d').getImageData(left,top,width,height).data)
        write({kind:'replace',page:index,...edit,original:edit.text,paper})
      }catch(err){
        if(request===selection&&box.isConnected) toast(err.message)
      }
    }
    layer.addEventListener('pointerdown',e=>{
      if(e.button) return
      if(tool==='move'){chosen=null;redraw();return}
      if((tool==='note'||tool==='replace')&&page.rotated) return toast('Text editing is unavailable on rotated pages. You can still draw or highlight.')
      selection++
      writing?.keep()
      list.focus({preventScroll:true})
      layer.setPointerCapture(e.pointerId)
      dragStart=[e.clientX,e.clientY]
      from=place(e)
      live=tool==='pen'?{kind:'pen',page:index,color,width:Math.max(1.5,page.w/420),points:[from]}:
        {kind:'highlight',page:index,color:tool==='replace'?'#9fb6d0':color,rect:[...from,0,0]}
    })
    layer.addEventListener('pointermove',e=>{
      if(!live||!from) return
      const at=place(e)
      if(tool==='move') live=shift(chosen,at[0]-from[0],at[1]-from[1])
      else if(live.points){
        const last=live.points.at(-1)
        if(Math.hypot((at[0]-last[0])*page.w,(at[1]-last[1])*page.h)<page.w/700||live.points.length>=4000) return
        live.points.push(at)
      }else live.rect=boxOf(from,at)
      draw()
    })
    const finish=async e=>{
      if(!live) return
      const made=live
      live=null
      if(e.type==='pointercancel') return draw()
      if(tool==='move'){
        if(made!==chosen){const old=chosen;chosen=made;change(draft.marks.map(m=>m===old?made:m))}
        return
      }
      if(made.points) return made.points.length>1?change([...draft.marks,made]):draw()
      const small=made.rect[2]*page.w<6||made.rect[3]*page.h<5
      if(tool==='replace'){
        const click=Math.hypot(e.clientX-dragStart[0],e.clientY-dragStart[1])<4
        draw()
        await editText(textSelection(from,place(e),click),click)
      }else if(tool==='note'){
        const size=Math.max(7,Math.round(page.w/54))
        let rect=made.rect
        if(small||rect[2]*page.w<size*6||rect[3]*page.h<size*1.6){
          const w=Math.min(.34,size*20/page.w), h=Math.min(.5,size*4.4/page.h)
          rect=[Math.min(rect[0],1-w),Math.min(rect[1],1-h),w,h]
        }
        draw()
        write({kind:'note',page:index,rect,paper:color,color:color==='#101318'?'#ffffff':'#101318',size,font:null,text:''})
      }else if(small) draw()
      else change([...draft.marks,made])
    }
    layer.addEventListener('pointerup',finish)
    layer.addEventListener('pointercancel',finish)
    return {box,draw,load}
  }
  // -- the pages together -------------------------------------------------------------------------
  info.pages.forEach((page,i)=>sheets.push(sheetOf(page,i)))
  list.append(...sheets.map(s=>s.box))
  list.dataset.tool=tool
  list.tabIndex=0
  list.setAttribute('aria-label','Pages')
  list.addEventListener('keydown',e=>{
    if((e.metaKey||e.ctrlKey)&&e.key.toLowerCase()==='z'){e.preventDefault();undo()}
    else if((e.key==='Delete'||e.key==='Backspace')&&chosen){e.preventDefault();drop()}
  })
  const desk=el('div','pdf-desk')
  desk.append(list,hint)
  body.replaceChildren(desk)
  const near=new IntersectionObserver(seen=>{
    for(const s of seen) if(s.isIntersecting) sheets.find(x=>x.box===s.target).load().catch(err=>toast(err.message))
  },{root:list,rootMargin:'60% 0px'})
  sheets.forEach(s=>{near.observe(s.box);s.draw()})
  bar()
}
