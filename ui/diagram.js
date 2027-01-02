// Diagrams: one look for those agents draw on a board or on a card, and for Mermaid flowcharts in their reports.
import {el,btn,action,row,grow,svgEl} from './surface.js'
import {KINDS,itemsOf,steps,wrapWords,fromMermaid} from './diagram-model.js'

let names=0

// Lays a diagram out across or down, whichever reads larger. Returns its SVG, spots, links, reading order and items.
function plotDiagram(node,links){
  const items=itemsOf(node.items,links), rank=steps(items.length,links)
  const cell=items.map(({title,line,kind})=>[...wrapWords(title,kind==='choice'?18:21).map(words=>({words,high:19})),
    ...(line?wrapWords(line,kind==='choice'?21:25,3).map(words=>({words,high:16,line:true})):[])])
  const highs=cell.map(c=>c.reduce((sum,l)=>sum+l.high,0))
  const bw=190, bh=Math.max(...highs)+28, gap=links.some(l=>l.text)?104:62, side=26
  const ranks=[]
  rank.forEach((r,i)=>(ranks[r]||=[]).push(i))
  const broad=Math.max(...ranks.map(r=>r?.length||0)), n=ranks.length
  const fits=(w,h)=>Math.min(node.w/w,node.h/h)
  const across=fits(n*(bw+gap),broad*(bh+side))>=fits(broad*(bw+side),n*(bh+46))
  const stepBy=across?bw+gap:bh+46, laneBy=(across?bh:bw)+side
  const at=[]
  ranks.forEach((list,r)=>list.forEach((i,k)=>{
    const along=r*stepBy, lane=(k+(broad-list.length)/2)*laneBy
    at[i]=across?{x:along,y:lane}:{x:lane,y:along}
  }))
  const W=Math.max(...at.map(p=>p.x))+bw, H=Math.max(...at.map(p=>p.y))+bh
  const svg=svgEl('svg',{class:'drawn-diagram',role:'group','aria-label':node.title||'Diagram'})
  const edges=[]
  const order=ranks.flat()

  const tip='tip'+(++names), defs=svgEl('defs',{},svg)
  const marker=svgEl('marker',{id:tip,viewBox:'0 0 8 8',refX:7,refY:4,markerWidth:8,markerHeight:8,orient:'auto-start-reverse'},defs)
  svgEl('path',{d:'M1 1 7 4 1 7',class:'tip'},marker)
  // A link to the next step crosses the gap. Any other goes around the outside, each on a line of its own.
  const end={before:0,after:across?H:W}, lanes={before:0,after:0}
  const first=i=>ranks[rank[i]][0]===i, last=i=>ranks[rank[i]].at(-1)===i
  for(const l of links){
    const a=at[l.from], b=at[l.to]
    let d, mid
    if(rank[l.to]===rank[l.from]+1){
      const [p,q]=across?[[a.x+bw,a.y+bh/2],[b.x-3,b.y+bh/2]]:[[a.x+bw/2,a.y+bh],[b.x+bw/2,b.y-3]]
      const m=across?(p[0]+q[0])/2:(p[1]+q[1])/2
      d=across?`M${p}C${m} ${p[1]} ${m} ${q[1]} ${q}`:`M${p}C${p[0]} ${m} ${q[0]} ${m} ${q}`
      mid=[(p[0]+q[0])/2,(p[1]+q[1])/2]
    }else{
      const side=first(l.from)&&first(l.to)&&!(last(l.from)&&last(l.to))?'before':'after', out=side==='after'?1:-1
      const lane=(side==='after'?(across?H:W):0)+out*(20+16*lanes[side]++), room=l.text&&!across?l.text.length*3.5+4:12
      end[side]=out*Math.max(out*end[side],out*lane+room)
      const near=i=>out>0?(across?at[i].y+bh:at[i].x+bw):across?at[i].y:at[i].x
      const [from,to]=[l.from,l.to].map(i=>across?at[i].x+bw/2:at[i].y+bh/2), r=Math.sign(to-from)*10
      const point=(along,off)=>across?`${along} ${off}`:`${off} ${along}`
      d=`M${point(from,near(l.from))}L${point(from,lane-out*10)}Q${point(from,lane)} ${point(from+r,lane)}L${point(to-r,lane)}Q${point(to,lane)} ${point(to,lane-out*10)}L${point(to,near(l.to)+out*3)}`
      mid=across?[(from+to)/2,lane+4]:[lane,(from+to)/2+10]
    }
    const edge=svgEl('g',{'aria-hidden':'true'},svg)
    svgEl('path',{d,class:'way',...(!l.open&&{'marker-end':`url(#${tip})`})},edge)
    if(l.text) svgEl('text',{x:mid[0],y:mid[1]-6,class:'way-words'},edge).textContent=l.text
    edges.push(edge)
  }
  const spots=[]
  order.forEach((i,pos)=>{
    const {title,line,kind}=items[i], said=[title,line,KINDS[kind]].filter(Boolean).join('. ')
    const g=svgEl('g',{transform:`translate(${at[i].x} ${at[i].y})`,class:'spot is-'+kind,
      role:'button','aria-label':`Step ${pos+1} of ${order.length}. ${said}`,tabindex:-1},svg)
    spots[i]=g
    svgEl('title',{},g).textContent=said
    if(kind==='choice') svgEl('path',{class:'item-box',d:`M20 0H${bw-20}L${bw} ${bh/2}L${bw-20} ${bh}H20L0 ${bh/2}Z`},g)
    else svgEl('rect',{class:'item-box',width:bw,height:bh,rx:kind==='start'?bh/2:15},g)
    let y=(bh-highs[i])/2
    for(const l of cell[i]){
      svgEl('text',{x:bw/2,y:y+l.high-5,...(l.line&&{class:'line-words'})},g).textContent=l.words
      y+=l.high
    }
  })
  const width=(across?W:end.after-end.before)+24, height=(across?end.after-end.before:H)+24
  svg.setAttribute('viewBox',`${(across?0:end.before)-12} ${(across?end.before:0)-12} ${width} ${height}`)
  return {svg,spots,edges,order,items,width,height}
}

// A diagram on the board. An item opens it large, where the arrow keys go step by step. Returns its cleanup.
export function diagram(box,node,{say}={}){
  const links=node.links||node.items.slice(1).map((_,i)=>({from:i,to:i+1}))
  const title=node.title||'Diagram'
  const preview=plotDiagram(node,links)
  const view=el('div','diagram-preview')
  let selected=preview.order[0], dialog

  function paint(plot){
    plot.spots.forEach((spot,i)=>{
      spot.setAttribute('tabindex',i===selected?0:-1)
      spot.classList.toggle('current',i===selected)
    })
    plot.edges.forEach((edge,i)=>{
      const {from,to}=links[i]
      edge.classList.toggle('connected',from===selected||to===selected)
    })
  }
  function bind(plot,choose,activate){
    plot.spots.forEach((spot,i)=>{
      spot.onpointerdown=e=>{if(e.button===0) e.stopPropagation()}
      spot.onclick=()=>activate(i)
      spot.onkeydown=e=>{
        if(e.altKey||e.ctrlKey||e.metaKey) return
        const here=plot.order.indexOf(i), last=plot.order.length-1
        const to={ArrowLeft:here-1,ArrowUp:here-1,ArrowRight:here+1,ArrowDown:here+1,Home:0,End:last}[e.key]
        if(to===undefined&&e.key!=='Enter'&&e.key!==' ') return
        e.preventDefault()
        e.stopPropagation()
        if(to===undefined) activate(i)
        else choose(plot.order[Math.max(0,Math.min(last,to))],true)
      }
    })
  }
  function open(i,back){
    if(dialog) return
    dialog=el('dialog','diagram-reader')
    const plot=plotDiagram(node,links)
    const heading=el('h2','',title), stage=el('div','diagram-stage')
    const summary=el('div','diagram-summary'), count=el('span','muted'), text=el('p',''), more=el('p','muted'), relations=el('ul','diagram-relations')
    const foot=el('div','diagram-footer')
    const close=action('Close diagram','close',()=>dialog.close())
    close.autofocus=true
    summary.setAttribute('aria-live','polite')
    summary.setAttribute('aria-atomic','true')
    summary.append(count,text,more,relations)
    const position=()=>plot.order.indexOf(selected)
    const prev=action('Previous step','back',()=>choose(plot.order[position()-1]))
    const next=action('Next step','next',()=>choose(plot.order[position()+1]))
    const zoom=el('div','diagram-zoom')
    const sizes=[['Fit',0],['100%',1],['150%',1.5]]
    const buttons=sizes.map(([name,scale])=>btn(name,()=>resize(scale)))
    zoom.setAttribute('role','group')
    zoom.setAttribute('aria-label','Diagram zoom')
    zoom.append(...buttons)
    const reveal=()=>{
      const spot=plot.spots[selected].getBoundingClientRect(), bounds=stage.getBoundingClientRect()
      if(spot.left>=bounds.left&&spot.right<=bounds.right&&spot.top>=bounds.top&&spot.bottom<=bounds.bottom)return
      stage.scrollBy({left:(spot.left+spot.right-bounds.left-bounds.right)/2,top:(spot.top+spot.bottom-bounds.top-bounds.bottom)/2})
    }
    function resize(scale){
      plot.svg.style.width=scale?plot.width*scale+'px':''
      plot.svg.style.height=scale?plot.height*scale+'px':''
      buttons.forEach((b,k)=>b.setAttribute('aria-pressed',String(scale===sizes[k][1])))
      if(scale) reveal()
      else stage.scrollTo(0,0)
    }
    function choose(to,focus=false){
      if(to===undefined) return
      selected=to
      paint(plot)
      paint(preview)
      const {title,line,kind}=plot.items[to]
      count.textContent=[`Step ${position()+1} of ${plot.order.length}`,KINDS[kind]].filter(Boolean).join(' · ')
      text.textContent=title
      more.textContent=line
      const connected=links.filter(l=>l.from===to||l.to===to)
      relations.replaceChildren(...connected.map(l=>{
        const outgoing=l.from===to, other=outgoing?l.to:l.from
        return el('li','',`${outgoing?'Leads to':'From'} ${plot.items[other].title}${l.text?' · '+l.text:''}`)
      }))
      if(focus) plot.spots[to].focus({preventScroll:true})
      reveal()
      const was=document.activeElement
      prev.disabled=position()===0
      next.disabled=position()===plot.order.length-1
      if(was===prev&&prev.disabled) next.focus()
      if(was===next&&next.disabled) prev.focus()
    }
    bind(plot,choose,to=>choose(to,true))
    stage.append(plot.svg)
    foot.append(summary,row(prev,next,grow()))
    if(say) foot.lastChild.append(btn('Ask about this step',()=>{
      const draft=`> ${plot.items[selected].title.replace(/\n/g,'\n> ')}\n\nAbout step ${position()+1} in “${title}”, `
      // closes first, so the composer can take focus
      dialog.addEventListener('close',()=>say(draft,[node.id]),{once:true})
      dialog.close()
    }))
    const reader=dialog
    reader.setAttribute('aria-label',title)
    reader.append(row(heading,grow(),zoom,close),stage,foot)
    reader.onclose=()=>{
      reader.remove()
      dialog=undefined
      const target=preview.spots.includes(back)?preview.spots[selected]:back
      if(target?.isConnected) target.focus({preventScroll:true})
    }
    document.body.append(reader)
    reader.showModal()
    choose(i)
    resize(0)
  }
  const choosePreview=(to,focus)=>{
    selected=to
    paint(preview)
    if(focus) preview.spots[to].focus({preventScroll:true})
  }
  bind(preview,choosePreview,i=>open(i,preview.spots[i]))
  const expand=action('Open diagram','expand',()=>open(selected,expand))
  expand.classList.add('diagram-expand')
  view.append(preview.svg,expand)
  box.append(view)
  paint(preview)
  return ()=>{
    if(!dialog) return
    dialog.onclose=null
    dialog.close()
    dialog.remove()
    dialog=undefined
  }
}

// Draws the Mermaid flowcharts in an agent's words or in a document. One that can't be drawn whole stays text.
export function drawFlowcharts(root){
  for(const code of root.querySelectorAll('code[data-lang=mermaid]')){
    const flow=fromMermaid(code.textContent)
    if(!flow) continue
    const box=el('div','md-diagram')
    diagram(box,{...flow,w:640,h:720})
    const svg=box.querySelector('svg')
    svg.style.width=svg.viewBox.baseVal.width+'px'
    code.parentElement.replaceWith(box)
  }
}
