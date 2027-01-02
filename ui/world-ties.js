// Projects whose agents answered each other in the Commons are joined. The point between them opens the last piece.
import {api,el,btn} from './surface.js'
import {ties} from './crew-model.js'

const NS='http://www.w3.org/2000/svg'
export function worldTies(wrap,{targets,title,open,sync}){
  const web=document.createElementNS(NS,'svg')
  let met=[], drawn='', ended=false
  web.setAttribute('class','world-ties')
  web.setAttribute('aria-hidden','true')
  function draw(){
    if(!met.length)return
    const at=new Map(), base=wrap.getBoundingClientRect()
    for(const item of targets.keys()){
      const r=item.firstChild.getBoundingClientRect()
      at.set(item.dataset.id,{x:r.left-base.left+r.width/2,y:r.top-base.top+wrap.scrollTop+r.height/2,r:r.width*.5})
    }
    const now=JSON.stringify([met,[...at].map(([k,p])=>[k,Math.round(p.x),Math.round(p.y),Math.round(p.r)])])
    if(now===drawn&&web.isConnected)return
    drawn=now
    web.replaceChildren()
    wrap.querySelectorAll('.world-tie').forEach(n=>n.remove())
    if(!web.isConnected)wrap.prepend(web)
    web.style.height=wrap.scrollHeight+'px'
    for(const t of met){
      const a=at.get(t.a), b=at.get(t.b)
      if(!a||!b)continue
      const len=Math.hypot(b.x-a.x,b.y-a.y)||1, ux=(b.x-a.x)/len, uy=(b.y-a.y)/len
      if(len-a.r-b.r<16)continue
      // from shoulder to shoulder, over the gap
      const side=ux>0||ux===0&&uy>0?-1:1, cos=Math.cos(.8), sin=Math.sin(.8)*side
      const from=[a.x+(ux*cos-uy*sin)*(a.r+8),a.y+(uy*cos+ux*sin)*(a.r+8)], to=[b.x+(-ux*cos-uy*sin)*(b.r+8),b.y+(-uy*cos+ux*sin)*(b.r+8)]
      const bend=Math.hypot(to[0]-from[0],to[1]-from[1])*.36
      const mid=[(from[0]+to[0])/2-uy*side*bend,(from[1]+to[1])/2+ux*side*bend], line=document.createElementNS(NS,'path')
      line.setAttribute('d',`M${from}Q${mid} ${to}`)
      web.append(line)
      const words=title(t.a)+' and '+title(t.b)+' answered each other '+(t.count===1?'once':t.count+' times')
      const dot=btn('',()=>open(t.piece),null,'world-tie')
      dot.replaceChildren(el('i',''),el('span','',words+'. Last, “'+t.title+'”'))
      dot.setAttribute('aria-label',words+', open the last piece')
      Object.assign(dot.style,{left:(from[0]+2*mid[0]+to[0])/4+'px',top:(from[1]+2*mid[1]+to[1])/4+'px'})
      wrap.append(dot)
    }
  }
  api.explore({commons:{}}).then(({pieces})=>{
    if(ended)return
    met=ties(pieces,p=>p.world)
    sync()
  }).catch(()=>{})
  return {draw,destroy(){ended=true}}
}
