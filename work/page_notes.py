"""A small script the viewer adds to an HTML page while the owner puts notes on it: where the page is scrolled, and its words
under a point.

It is TAKAMA's own and runs under a nonce made for one response, so the page's own scripts stay blocked. It reads nothing
else and sends only numbers and up to 160 characters to the window around it.
"""
from __future__ import annotations

SCRIPT = """(()=>{
const root=document.scrollingElement||document.documentElement
const scrolls=e=>e.scrollHeight>e.clientHeight+40&&/auto|scroll/.test(getComputedStyle(e).overflowY)
let box=root
const find=()=>{
  box=root
  if(root.scrollHeight>innerHeight+40)return
  let most=innerWidth*innerHeight*.4
  for(const e of document.querySelectorAll('body *')){
    const area=e.clientWidth*e.clientHeight
    if(area>most&&scrolls(e)){most=area;box=e}
  }
}
const place=()=>{
  const at=box===root?{left:0,top:0}:box.getBoundingClientRect()
  return {x:box.scrollLeft-at.left,y:box.scrollTop-at.top,w:Math.max(box.scrollWidth,1),h:Math.max(box.scrollHeight,1)}
}
const tell=()=>parent.postMessage({takama:'place',...place()},'*')
const again=()=>{find();tell()}
const words=(x,y)=>{
  let e=document.elementFromPoint(x,y)
  for(;e&&e!==document.body;e=e.parentElement){
    const said=(e.getAttribute('alt')||e.getAttribute('aria-label')||e.innerText||'').replace(/\\s+/g,' ').trim()
    if(said)return said.slice(0,160)
  }
  return ''
}
addEventListener('message',e=>{
  if(e.source!==parent||!e.data)return
  if(e.data.takama==='words')parent.postMessage({takama:'words',id:e.data.id,words:words(e.data.x,e.data.y)},'*')
  if(e.data.takama==='show')box.scrollTo({top:e.data.y*box.scrollHeight-innerHeight/2,behavior:'instant'})
  if(e.data.takama==='where')tell()
  if(e.data.takama==='wheel')box.scrollBy(e.data.x,e.data.y)
})
addEventListener('scroll',tell,{capture:true,passive:true})
addEventListener('resize',again)
addEventListener('load',again)
new ResizeObserver(again).observe(document.documentElement)
again()
})()"""


def add(text, nonce=None):
    """The cleaned page with the script at its end. No ``nonce``: the page's own scripts already run."""
    return text + "\n<script" + (' nonce="' + nonce + '"' if nonce else "") + ">" + SCRIPT + "</script>\n"
