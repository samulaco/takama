// A project's overview: blocks its agents and the owner compose together.
import {api,el,btn,action,row,grow,input,modal,sheet,fail,when,basename,safeColor} from './surface.js'
import {thumbnail,openFile,kindOf} from './files.js'
import {drawObject,toneOf} from './objects.js'
import {agreedLines,waitingOn,writeLine} from './agreed.js'
import {wear} from './mood.js'
import {foremost,openPoints} from './views-model.js'
import {doing,ties} from './crew-model.js'
import {asking,keyOf} from './waiting-model.js'
import {earlierOf,listEarlier} from './earlier.js'

const heading=words=>el('h2','',words)
const orb=color=>{const i=el('i','orb-dot');i.style.setProperty('--who',color);return i}
// One entry per kind of block. It gets the block and what is known about the project, and returns what to show, or null.
const BLOCKS={
  words(b){
    const box=el('div','')
    if(b.title)box.append(heading(b.title))
    box.append(el('p','said-large'+(b.text.length>110?' long':''),b.text))
    return box
  },
  picture(b,p){
    const box=btn(b.title||basename(b.path),()=>openFile(b.path,{place:p.place}),null,'cover')
    box.prepend(thumbnail(b.path,b.title||''))
    if(!b.title)box.lastChild.classList.add('sr-only')
    return box
  },
  colors(b){
    const box=el('div','swatch-field')
    for(const c of b.items){const s=el('i','');s.style.background=safeColor(c);s.title=c;box.append(s)}
    if(b.title)box.append(heading(b.title))
    return box
  },
  drawing(b,p,at){
    const box=el('div',''), art=el('div','overview-art commons-show '+b.show.kind)
    if(b.show.title)box.append(heading(b.show.title))
    box.append(art)
    at.later.push(()=>{if(art.isConnected)drawObject(art,{...b.show,id:b.id,w:art.clientWidth,h:art.clientHeight},{board:()=>null,say:()=>{}})})
    return box
  },
  needs(b,p){
    if(!p.waiting.length)return null
    const box=el('div',''), all=el('div','overview-open'), most=b.size==='wide'?6:3
    for(const n of p.waiting.slice(0,most)){
      const item=btn(n.title||'A question for you',()=>p.answer(n),null,''), who=n.agent==='takama'?{name:'TAKAMA'}:p.who(n.agent)
      item.prepend(orb(who.color||'#ffd9a0'))
      item.append(el('small','',asking(n,who.name)))
      all.append(item)
    }
    box.append(heading(p.waiting.length===1?'Waiting for you':p.waiting.length+' things wait for you'),all)
    if(p.waiting.length>most)box.append(btn('All of them',p.inbox,null,'more'))
    return box
  },
  crew(b,p){
    if(!p.crew.length)return null
    const box=el('div',''), list=el('div','overview-crew')
    for(const a of p.crew){
      const now=doing(a,p.needs), item=btn(a.name,()=>p.person(a),null,'')
      item.prepend(orb(toneOf(a.id,p.profiles)))
      item.append(el('small','',now.text))
      item.dataset.tone=now.tone
      list.append(item)
    }
    box.append(heading('Who is here'),list)
    return box
  },
  agreed(b,p){
    if(!p.agreed.length)return null
    const box=el('div','')
    box.append(heading('What we agreed'),agreedLines(p.agreed,{world:p.world,name:p.name,most:b.size==='wide'?6:4,all:p.all,unfold:p.unfold,changed:p.again}))
    return box
  },
  views(b,p){
    const said=p.crew.map(a=>[a,foremost(p.views,a.id)]).filter(([,v])=>v)
    if(!said.length)return null
    const box=el('div',''), all=el('div','overview-open overview-views')
    for(const [a,v] of said.slice(0,b.size==='wide'?6:4)){
      const item=btn('“'+v.text+'”',()=>p.sees(a),null,''), n=openPoints(v)
      item.prepend(orb(toneOf(a.id,p.profiles)))
      item.append(el('small','',a.name+(n.length?' · '+n.map(d=>d.name).join(' and ')+(n.length===1?' sees':' see')+' it differently':'')))
      all.append(item)
    }
    box.append(heading('How we see it'),all)
    return box
  },
  open(b,p){
    const points=p.nodes.filter(n=>n.kind==='callout'&&n.by&&!n.settled&&['differs','asks'].includes(n.stance))
    if(!points.length)return null
    const box=el('div',''), all=el('div','overview-open')
    for(const n of points.slice(0,b.size==='wide'?4:3)){
      const who=p.who(n.by), item=btn(n.text,()=>p.canvas(n.id),null,'')
      item.prepend(orb(who.color))
      item.append(el('small','',who.name+(n.stance==='asks'?' asks':' sees it differently')))
      all.append(item)
    }
    box.append(heading(points.length===1?'One open question':points.length+' open questions'),all)
    return box
  },
  shared(b,p){
    const met=ties(p.pieces,x=>x.world).filter(t=>t.a===p.world||t.b===p.world), ours=p.pieces.filter(x=>x.world===p.world)
    if(!ours.length)return null
    const box=el('div',''), names=met.map(t=>p.title(t.a===p.world?t.b:t.a))
    box.append(heading('With other projects'))
    if(names.length)box.append(el('p','',names.join(' and ')+' answered what this project shared.'))
    const all=el('div','overview-open')
    for(const x of ours.slice(0,3)){
      const item=btn(x.title,()=>p.piece(x.id),null,'')
      item.prepend(orb(toneOf(x.by,p.profiles)))
      item.append(el('small','',x.name+(x.replies.length?' · '+x.replies.length+(x.replies.length===1?' answer':' answers'):'')))
      all.append(item)
    }
    box.append(all)
    return box
  },
  latest(b,p){
    const shown=p.files.filter(f=>!f.dir&&kindOf(f.path)==='image').slice(0,b.size==='wide'?4:b.size==='half'?2:1)
    if(!shown.length)return null
    const box=el('div','overview-latest')
    for(const f of shown){
      const item=btn(f.name||basename(f.path),()=>openFile(f.path,{place:p.place}),null,'cover')
      item.prepend(thumbnail(f.path))
      item.append(el('small','',when(f.modified)))
      box.append(item)
    }
    return box
  },
}
// How many of the six columns each block takes. A row that would end early is shared out, the narrowest growing first.
export function spans(sizes){
  const want={small:2,half:3,wide:6}, rows=[[]]
  let used=0
  for(const s of sizes){
    const w=want[s]||3
    if(used+w>6){rows.push([]);used=0}
    rows.at(-1).push(w)
    used+=w
  }
  return rows.flatMap(row=>{
    let left=6-row.reduce((a,b)=>a+b,0)
    const out=[...row]
    while(left-->0&&out.length)out[out.lastIndexOf(Math.min(...out))]++
    return out
  })
}

export function overview(wrap,{scope,project,files,place,show=null}){
  const world=scope.id, page=el('div','overview'), grid=el('div','overview-grid'), foot=el('footer','overview-foot')
  let ended=false, drawn='', data, all=false
  page.append(grid,foot)
  wrap.replaceChildren(page)
  const title=id=>scope.state.worlds.find(w=>w.id===id)?.name||id
  async function load(){
    const [view,space,agreed,commons,views]=await Promise.all([api.explore({overview:{world}}),api.space(world),
      api.explore({agreed:{world}}),api.explore({commons:{}}),api.explore({views:{}})])
    if(ended||!scope.current())return
    const state=scope.state, who=id=>{const a=state.agents.find(x=>x.id===id);return {name:a?.name||'An agent',color:toneOf(id,space.profiles)}}
    data={view,known:{world,name:project.name,nodes:space.nodes,profiles:space.profiles,agreed:agreed.items,pieces:commons.pieces,
      views:views.views||[],files:files(),
      crew:state.agents.filter(a=>a.world===world&&!a.retired&&a.state!=='stopped'),needs:new Set(state.needs.map(n=>n.agent)),who,title,place,
      waiting:state.needs.filter(n=>n.world===world),answer:n=>scope.answer(n).catch(fail),inbox:()=>scope.review(),
      person:a=>scope.person(a.id),sees:a=>scope.views(a.id),canvas:id=>scope.go('canvas',world,{focus:[id]}),
      piece:id=>scope.go('explore','desk',{side:'commons',piece:id}),again:()=>load().catch(fail),
      unfold:()=>{all=!all;draw()}}}
    draw()
  }
  const act=async change=>{
    const view=await api.explore({overview:{world,...change}})
    if(ended)return
    data.view=view
    draw()
  }
  function draw(){
    // what waits shows even without its own block
    const blocks=[...data.view.blocks], here=blocks.some(b=>b.kind==='agreed')
    if(!here&&(waitingOn(data.known.agreed)||show==='agreed'))blocks.push({id:'waiting-agreed',kind:'agreed',size:'half',visiting:true})
    data.known.all=all
    const sig=JSON.stringify([data.view,all,data.known.nodes.filter(n=>n.stance),data.known.agreed,data.known.views,
      data.known.pieces.map(p=>[p.id,p.replies.length]),
      data.known.waiting.map(n=>[keyOf(n),n.title]),data.known.crew.map(a=>doing(a,data.known.needs)),data.known.files.slice(0,6).map(f=>f.path)])
    if(sig===drawn)return
    drawn=sig
    const at={later:[]}, cards=[], sizes=[]
    grid.replaceChildren()
    for(const b of blocks){
      const inside=BLOCKS[b.kind]?.(b,data.known,at)
      if(!inside)continue
      const card=el('section','block '+b.kind+' '+b.size+(b.kept?' kept':''))
      inside.classList.add('inside')
      card.append(inside)
      if(b.by){
        const by=el('span','by',b.by==='robin'?'You':b.name)
        by.style.setProperty('--who',b.by==='robin'?'#eef3fa':data.known.who(b.by).color)
        card.append(by)
      }
      if(!b.visiting)card.append(tools(b))
      grid.append(card)
      cards.push(card)
      sizes.push(b.size)
    }
    if(!grid.childElementCount)grid.append(el('p','empty','Nothing here yet'))
    const v=data.view
    wear(world,v.mood||null)
    const air=v.mood?.sky?
      [action(v.mood.kept?'Let agents change the mood':'Keep this mood','pin',()=>act({mood:{keep:!v.mood.kept}})),
        action('Clear the mood','close',()=>act({mood:{clear:true}}))]:[]
    air[0]?.setAttribute('aria-pressed',String(Boolean(v.mood?.kept)))
    foot.replaceChildren(...(air.length?[el('span','','Mood by '+v.mood.name),...air]:[]),
      ...(v.back&&v.note?[el('span','',(v.by==='robin'?'You':v.name)+': '+v.note+(v.at?' · '+when(v.at):'')),
      btn('Undo',()=>act({undo:v.step}),'back','pill')]:[]),
      ...(earlierOf(scope.state,world).length?[btn('Earlier conversations',()=>listEarlier(scope,world),'comms','pill')]:[]),btn('Write',write,'plus','pill'))
    const cols=spans(sizes)
    cards.forEach((c,i)=>{c.style.setProperty('--span',cols[i]);c.classList.toggle('broad',cols[i]===6)})
    requestAnimationFrame(()=>{
      at.later.forEach(fn=>fn())
      if(show)grid.querySelector('.block.'+show)?.scrollIntoView({block:'center'})
      show=null
    })
  }
  function tools(b){
    const bar=el('div','block-tools'), shown=data.view.blocks, i=shown.findIndex(x=>x.id===b.id), next={small:'half',half:'wide',wide:'small'}[b.size]
    const keep=action(b.kept?'Let agents move and change it':'Keep it as it is','pin',()=>act({keep:{id:b.id,on:!b.kept}}))
    keep.setAttribute('aria-pressed',String(Boolean(b.kept)))
    bar.append(keep)
    if(i>0)bar.append(action('Move it earlier','back',()=>act({move:{id:b.id,before:shown[i-1].id}})))
    bar.append(action('Change its size','expand',()=>act({move:{id:b.id,size:next}})),action('Take it off the page','close',()=>act({remove:{id:b.id}})))
    return bar
  }
  function write(){
    const box=modal('Write on the page'), text=input('What is this project about now?','textarea')
    text.rows=4
    text.maxLength=400
    const agree=btn('Agree on it',()=>writeLine(world,project.name,{draft:{text:text.value.trim()},changed:()=>load().catch(fail)}))
    agree.title='Keep it as a line every agent here reads before it works'
    box.append(text,row(grow(),agree,btn('Put it first',async()=>{
      if(!text.value.trim()){text.focus();return}
      await act({write:{text:text.value.trim(),size:'wide'}})
      sheet.close()
    },'check','pill primary')))
    text.focus()
  }
  load().catch(fail)
  return {refresh:()=>page.contains(document.activeElement)&&document.activeElement.closest('.block')?null:load().catch(()=>{}),destroy(){ended=true}}
}
