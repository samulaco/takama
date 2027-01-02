// Shared controls: elements, buttons, fields, icons, the sheet and toasts.
// All user, file and agent content goes through textContent.
export const api = window.TAKAMA_SOURCE.host({token:window.TAKAMA_SOURCE.readToken(window)})
export const $ = (query, root=document) => root.querySelector(query)
export function el(tag, cls='', text) {
  const out=document.createElement(tag)
  out.className=cls
  if (text!=null) out.textContent=text
  return out
}
export function svgEl(tag,attrs={},parent){
  const out=document.createElementNS('http://www.w3.org/2000/svg',tag)
  for(const [k,v] of Object.entries(attrs)) out.setAttribute(k,v)
  parent?.append(out)
  return out
}
export function row(...items) {
  const out=el('div','line')
  out.append(...items.filter(Boolean))
  return out
}
export const grow = () => el('span','grow')
export const label = text => el('span','muted',text)
export const basename = path => path?.split('/').pop() || ''
// A time as someone would say it: 3:48 PM · Yesterday, 3:48 PM · Friday, 3:48 PM · Dec 3 · Dec 3, 2025
export function when(at,now=new Date()) {
  if (!at) return ''
  const d=new Date(at), midnight=t=>new Date(t.getFullYear(),t.getMonth(),t.getDate()).getTime()
  if (Number.isNaN(d.getTime())) return ''
  const days=Math.round((midnight(d)-midnight(now))/864e5), time=d.toLocaleTimeString(undefined,{hour:'numeric',minute:'2-digit'})
  if (days===0) return time
  if (days===-1) return 'Yesterday, '+time
  if (days===1) return 'Tomorrow, '+time
  if (days>-7&&days<7) return d.toLocaleDateString(undefined,{weekday:'long'})+', '+time
  return d.toLocaleDateString(undefined,{month:'short',day:'numeric',...(d.getFullYear()===now.getFullYear()?{}:{year:'numeric'})})
}
const paths={
  comms:'M5 18 3 21l6-1a10 9 0 1 0-4-2Z M8 10h8m-8 4h5',
  worlds:'M20 12a8 8 0 1 1-16 0 8 8 0 1 1 16 0M4 12c-9 9 7 4 14 0s5-7 1-6',
  canvas:'M3 3h7v10H3zM14 3h7v6h-7zM3 17h7v4H3zM14 13h7v8h-7z',
  explore:'M12 2C12 8 8 12 2 12c6 0 10 4 10 10 0-6 4-10 10-10-6 0-10-4-10-10ZM20 2v4m-2-2h4',
  takes:'M3 6h5v12H3zM10 4h5v16h-5zM17 6h4v12h-4z',
  inbox:'M3 14 6 4h12l3 10v6H3zM3 14h6l1 2h4l1-2h6',
  menu:'M3 6h18M3 12h18M3 18h18',
  info:'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18ZM12 11v6M12 7.5v.01',
  plus:'M12 4v16M4 12h16',close:'M6 6l12 12M6 18 18 6',back:'M20 12H4m7-7-7 7 7 7',
  next:'m9 6 6 6-6 6',less:'m15 6-6 6 6 6',send:'M12 20V4m-7 7 7-7 7 7',
  folder:'M2 19V5h7l2 2h11v12z',file:'M5 3h9l5 5v13H5z M14 3v6h5M9 13h6m-6 4h4',
  boards:'M4 8h16v12H4zM4 4h9',
  history:'M3 11a9 9 0 1 1 2 7M3 5v6h6M12 7v6l4 2',
  search:'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0Zm-2 5 6 6',
  panel:'M3 4h18v16H3zM9 4v16',pin:'M7 3h10l-1 7 4 5H4l4-5zM12 15v7',
  play:'M8 5v14l11-7Z',pause:'M8 5v14M16 5v14',
  expand:'M9 3H3v6M15 3h6v6M3 15v6h6M15 21h6v-6',
  image:'M4 4h16v16H4zM4 16l5-5 5 5 2-2 4 4M15 8.500h.1',film:'M3 5h18v14H3zM7 5v14M17 5v14M3 9.500h4m-4 5h4m10-5h4m-4 5h4',
  sound:'M4 10v4m4-7v10m4-13v16m4-12v8m4-5v2',cube:'m12 3 8 4.500v9L12 21l-8-4.500v-9ZM4 7.500l8 4.500 8-4.500M12 12v9',
  upload:'M3 16v5h18v-5M12 16V3m-6 6 6-6 6 6',check:'m4 12 5 5L20 6',
  undo:'M8 4 3 9l5 5M3 9h11a6 6 0 0 1 0 12h-4',trash:'M4 7h16M9 7V4h6v3M6 7l1 14h10l1-14M10 11v6m4-6v6',
  thought:'M8 16a4.500 4.500 0 1 1 .8-8.900 5 5 0 0 1 9.400 1.100A4 4 0 0 1 17.500 16ZM7 19.500h.1M4 22h.1',
  note:'M5 4h14v10l-5 6H5zM14 20v-6h5M9 9h6',chip:'M7 7h10v10H7zM10 3v4m4-4v4m-4 10v4m4-4v4M3 10h4m-4 4h4m10-4h4m-4 4h4',
  edit:'m4 16 13-13 4 4-13 13-5 1zM14 6l4 4',more:'M4 12h.5M12 12h.5M20 12h.5'
}
export function icon(name,size=17){
  const svg=document.createElementNS('http://www.w3.org/2000/svg','svg')
  svg.setAttribute('width',size)
  svg.setAttribute('height',size)
  svg.setAttribute('aria-hidden','true')
  svg.innerHTML=`<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.55" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[name]}"/></svg>`
  return svg
}
let tid
// A short message at the bottom, as a popover so it stays above an open sheet.
export function toast(message){
  const bar=$('#toast')
  bar.popover='manual'
  bar.style.cssText='inset:auto auto 84px 50%;margin:0;border:0'
  if(bar.matches(':popover-open')) bar.hidePopover()
  bar.textContent=message
  bar.showPopover()
  clearTimeout(tid)
  tid=setTimeout(()=>{bar.textContent='';bar.hidePopover()},4600)
}
export function fail(err){ toast(err.message || String(err)) }
// A button that runs `fn` one press at a time and shows its error as a toast.
export function btn(title,fn,symbol,cls='pill'){
  const b=el('button',cls)
  b.type='button'
  b.title=title
  if(symbol) b.append(icon(symbol))
  if(cls.includes('icon-only')) b.setAttribute('aria-label',title)
  else b.append(el('span','',title))
  b.onclick=async e=>{
    if(b.dataset.busy) return
    b.dataset.busy='1'
    try {await fn(e,b)} catch(err){fail(err)} finally{delete b.dataset.busy}
  }
  return b
}
export const action=(title,symbol,fn)=>btn(title,fn,symbol,'icon-only')
export function input(hint,tag='input'){
  const box=el(tag,'field')
  box.placeholder=hint
  box.setAttribute('aria-label',hint)
  return box
}
// A menu of `[value,text]`, or `[value,text,heading]` for one that stands under a heading.
export function select(items,value,fn,title){
  const s=el('select','field'), under=new Map()
  s.setAttribute('aria-label',title)
  for(const [key,text,heading] of items){
    if(heading&&!under.has(heading)){
      const group=el('optgroup','')
      group.label=heading
      under.set(heading,group)
      s.append(group)
    }
    (under.get(heading)||s).append(new Option(text,key))
  }
  if(value!=null) s.value=value
  s.onchange=()=>Promise.resolve(fn(s.value)).catch(fail)
  return s
}
export const sheet=$('#sheet')
// Opens the sheet with a title and returns the box to fill.
export function modal(title,cls=''){
  sheet.className='glass '+cls
  const name=el('h2','',title)
  name.id='sheet-title'
  sheet.setAttribute('aria-labelledby',name.id)
  const inner=el('div','sheet-content')
  sheet.replaceChildren(row(name,grow(),action('Close','close',()=>sheet.close())),inner)
  if(!sheet.open) sheet.showModal()
  return inner
}
sheet.addEventListener('close',()=>{if(!sheet.open)sheet.replaceChildren()})
// A project's name, or Main for work outside projects.
export const projectName=(state,world)=>state.worlds.find(w=>w.id===world)?.name||'Main'
// The same number for the same text, to pick a color or a shape.
export function hash(seed){
  let result=5381
  for(const c of seed) result=(result*33+c.charCodeAt(0))>>>0
  return result
}
export function safeColor(value,fallback='#bbd6ff'){
  return /^#[0-9a-f]{6}$/i.test(value)?value:fallback
}
