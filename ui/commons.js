// The Open Studio: pieces the owner and agents of every project share, and their replies (commons.py).
import {api,el,btn,action,row,grow,label,input,modal,sheet,toast,safeColor,when} from './surface.js'
import {drawObject} from './objects.js'
import {titleOf} from './diagram-model.js'
import {writeLine} from './agreed.js'
import {CARD,layout,curve,line,tones,sameName,openDifferences,couldAnswer,inCommon,waitingFor,ORBIT} from './commons-model.js'

const NS='http://www.w3.org/2000/svg'
const SAID={adds:'added',asks:'asked',differs:'sees it differently'}
const drafts=new Map()   // piece id -> {text,stance}

const SHOWS=['palette','diagram','compare','chart','scene']
// Shares an object from a canvas as a piece. Its files stay where they are.
export function shareNode(node,{go}){
  const box=modal('Share in the Open Studio','commons-new'), name=input('Title'), text=input('Say what it is and why it matters','textarea')
  const words=node.text||''
  name.maxLength=90
  text.maxLength=900
  text.rows=5
  name.value=(node.title||words.split('\n')[0]||'').slice(0,90)
  text.value=words.slice(0,900)
  const show=SHOWS.includes(node.kind)?
    Object.fromEntries(['kind','title','items','links','chart','scene'].filter(k=>node[k]!==undefined&&node[k]!=='').map(k=>[k,node[k]])):null
  box.append(label('Agents of every project can read this while the Open Studio is open.'),name,text,row(grow(),btn('Share',async()=>{
    if(!name.value.trim()){name.focus();return}
    if(!text.value.trim()){text.focus();return}
    const {pieces}=await api.explore({commons:{share:{title:name.value.trim(),text:text.value.trim(),...(show?{show}:{})}}})
    sheet.close()
    await go('explore','desk',{side:'commons',piece:pieces[pieces.length-1].id})
  },'check','pill primary')))
  ;(name.value?text:name).focus()
}

// -- the open studio ------------------------------------------------------------------------------
// Builds it in `wrap`. Returns refresh and destroy.
export function commonsSpace(wrap,{scope}){
  const root=el('section','commons'), map=el('div','commons-map'), plane=el('div','commons-plane'), lines=document.createElementNS(NS,'svg')
  const bar=el('div','commons-bar glass'), panel=el('aside','commons-panel glass')
  lines.setAttribute('class','commons-lines')
  lines.setAttribute('aria-hidden','true')
  map.append(plane)
  root.append(map,bar,panel)
  root.setAttribute('aria-label','Open Studio')
  root.setAttribute('role','region')
  panel.hidden=true
  wrap.replaceChildren(root)
  let tints=new Map(), data=null, sig='', chosen=null, ended=false, known=null, asking=false, first=true, inviting=null
  const tone=id=>id==='robin'?'#ffffff':safeColor(tints.get(id),'#c8d0dc')
  const nameOf=by=>by==='robin'?'You':data.people.find(p=>p.id===by)?.name
  const project=w=>w==='desk'?'':data.worlds[w]||''
  const short=x=>nameOf(x.by)||x.name
  const maker=x=>[short(x),x.by==='robin'?'':project(x.world)].filter(Boolean).join(' · ')
  const dot=(id,busy)=>{const i=el('i','presence'+(busy?' busy':''));i.style.setProperty('--tone',tone(id));return i}
  // A drawing for a piece; a chart without its own colour takes its maker's.
  const inTone=p=>p.show.chart?.series.length===1&&!p.show.chart.series[0].color?
    {...p.show,chart:{...p.show.chart,series:[{...p.show.chart.series[0],color:tone(p.by)}]}}:p.show
  const find=id=>data.pieces.find(p=>p.id===id)
  async function act(change){
    data=await api.explore({commons:change})
    sig=JSON.stringify(data)
    if(!ended)draw()
  }
  // The drawing on a card: diagrams and comparisons become a few readable words.
  function glimpse(p){
    const {kind,items}=p.show
    if(kind!=='diagram'&&kind!=='compare')return drawing(p,CARD.w,112)
    const box=el('div','commons-show glimpse '+kind)
    for(const [i,text] of items.slice(0,5).entries()){
      if(i&&kind==='diagram')box.append(el('i','','→'))
      box.append(el('span','',titleOf(text)))
    }
    if(items.length>5)box.append(el('i','','+'+(items.length-5)))
    return box
  }
  const drawing=(piece,w,h)=>{
    const box=el('div','commons-show '+piece.show.kind)
    box.style.height=h+'px'
    requestAnimationFrame(()=>{if(box.isConnected)drawObject(box,{...inTone(piece),id:piece.id,w,h},{board:()=>null,say:()=>{}})})
    return box
  }

  // -- the map ------------------------------------------------------------------------------------
  const cards=new Map()
  function card(p){
    const item=el('button','commons-card')
    item.type='button'
    item.dataset.id=p.id
    item.style.setProperty('--tone',tone(p.by))
    if(p.show){const art=glimpse(p);art.inert=true;item.append(art)}
    item.append(el('b','',p.title),el('p','',p.text))
    const foot=el('span','commons-by'), open=openDifferences(p).length
    foot.append(dot(p.by),el('span','',maker(p)))
    if(open){const mark=el('em','',open>1?open+' open':'Open');mark.title=open>1?open+' open differences':'An open difference';foot.append(mark)}
    else if(p.replies.length)foot.append(el('small','',String(p.replies.length)))
    item.append(foot)
    item.setAttribute('aria-label',
      [p.title,maker(p),open?open+' open difference'+(open>1?'s':''):'',p.replies.length?p.replies.length+' replies':''].filter(Boolean).join(', '))
    item.onclick=()=>choose(chosen===p.id?null:p.id)
    return item
  }
  // Lays pieces out for the whole page width, so opening one moves only the view. Puts them in reading order too.
  function drawMap(){
    const inside=root.clientWidth-parseFloat(getComputedStyle(map).paddingLeft)*2
    if(inside<60)return
    const place=layout(data.pieces,inside), seen=new Set(data.pieces.map(p=>p.id))
    plane.style.width=place.w+'px'
    plane.style.height=place.h+'px'
    plane.classList.toggle('narrow',place.narrow)
    if(lines.parentNode!==plane)plane.prepend(lines)
    lines.setAttribute('width',place.w)
    lines.setAttribute('height',place.h)
    for(const [id,c] of cards)if(!seen.has(id)){c.node.remove();cards.delete(id)}
    for(const p of data.pieces){
      const mark=JSON.stringify([p.title,p.text,p.show,p.replies.length,openDifferences(p).length,tone(p.by),maker(p)])
      let c=cards.get(p.id)
      if(!c||c.mark!==mark){
        const node=card(p)
        if(c)c.node.replaceWith(node);else plane.append(node)
        if(known&&!known.has(p.id))node.classList.add('fresh')
        c={node,mark}
        cards.set(p.id,c)
      }
      const s=place.at.get(p.id)
      Object.assign(c.node.style,{left:s.x+'px',top:s.y+'px',width:s.w+'px',height:s.h+'px'})
    }
    const order=[...place.at].sort((a,b)=>a[1].y-b[1].y||a[1].x-b[1].x).map(([id])=>cards.get(id).node)
    if(order.some((n,i)=>plane.children[i+1]!==n)&&!plane.contains(document.activeElement))plane.append(...order)
    lines.replaceChildren(...data.pieces.flatMap(p=>p.from.filter(f=>place.at.has(f)).map(f=>{
      const d=document.createElementNS(NS,'path')
      d.setAttribute('d',curve(place.at.get(f),place.at.get(p.id),place.narrow))
      d.dataset.from=f
      d.dataset.to=p.id
      d.style.stroke=tone(p.by)
      if(known&&!known.has(p.id))d.classList.add('fresh')
      return d
    })))
    known=seen
    trace()
  }
  // Quiets everything outside the chosen piece's line.
  function trace(){
    const on=chosen&&find(chosen)
    plane.classList.toggle('tracing',Boolean(on))
    if(!on){for(const c of cards.values())c.node.classList.remove('in','here');return}
    const {up,down}=line(data.pieces,chosen), all=new Set([chosen,...up,...down])
    for(const [id,c] of cards){
      c.node.classList.toggle('in',all.has(id))
      c.node.classList.toggle('here',id===chosen)
      c.node.setAttribute('aria-pressed',String(id===chosen))
    }
    for(const d of lines.children){
      const both=[d.dataset.from,d.dataset.to]
      d.classList.toggle('in',both.every(k=>k===chosen||up.has(k))||both.every(k=>k===chosen||down.has(k)))
    }
  }
  function choose(id,focus=true){
    const from=chosen
    chosen=id
    root.classList.toggle('reading',Boolean(id))
    panel.hidden=!id
    if(id){
      shownPiece=null
      drawPanel()
      if(focus)panel.focus({preventScroll:true})
      center(id)
    }else cards.get(from)?.node.focus({preventScroll:true})
    trace()
  }

  function center(id){
    const c=cards.get(id)?.node
    if(!c)return
    const b=c.getBoundingClientRect(), room=root.getBoundingClientRect(), wide=innerWidth>759?room.width-448:room.width
    map.scrollBy({left:b.left+b.width/2-room.left-wide/2,top:b.top+b.height/2-room.top-room.height*.48,
      behavior:matchMedia('(prefers-reduced-motion:reduce)').matches?'instant':'smooth'})
  }

  // -- one piece up close -------------------------------------------------------------------------
  panel.tabIndex=-1
  const reading=el('div','commons-reading'), answer=el('form','commons-answer')
  panel.append(reading,answer)
  let shownPiece=null
  function drawPanel(){
    const p=find(chosen)
    if(!p){choose(null,false);return}
    const mark=JSON.stringify([p,data.people.map(a=>[a.id,a.name,a.color])])
    if(mark!==shownPiece){
      const top=shownPiece?reading.scrollTop:0
      shownPiece=mark
      fillReading(p)
      reading.scrollTop=top
    }
    if(answer.dataset.piece!==p.id)fillAnswer(p)
  }
  function person(x,said){
    const out=el('div','commons-who')
    out.append(dot(x.by),el('b','',short(x)),el('span','',[x.by==='robin'?'':project(x.world),said].filter(Boolean).join(' · ')))
    return out
  }
  const jump=(p)=>{
    const b=btn(p.title,()=>choose(p.id),null,'commons-jump')
    b.prepend(dot(p.by))
    b.append(el('small','',maker(p)))
    return b
  }
  function fillReading(p){
    const {from}=p, parents=from.map(find).filter(Boolean), kids=data.pieces.filter(c=>c.from.includes(p.id))
    const menu=action('Remove this piece','close',()=>remove(p))
    menu.classList.add('quiet')
    menu.firstChild.replaceWith(trash())
    const take=action('Use in a project','canvas',()=>use(p))
    take.classList.add('quiet')
    reading.replaceChildren(row(person(p,when(p.at)),grow(),take,menu,action('Close','close',()=>choose(null))),el('h2','',p.title))
    if(p.show)reading.append(drawing(p,370,p.show.kind==='palette'?104:218))
    reading.append(el('p','commons-text',p.text))
    if(p.versions.length){
      const last=p.versions[p.versions.length-1], was=el('details','commons-was'), head=el('summary','')
      head.append(el('b','',last.because?short(p)+' changed this after '+(last.because==='Robin'?'your':last.because+'’s')+' reply':short(p)+' changed this'),
        el('span','',last.why))
      was.append(head,...[...p.versions].reverse().map(v=>{const old=el('p','',v.text);old.title='Until '+when(v.until);return old}))
      reading.append(was)
    }
    const open=openDifferences(p)
    if(p.replies.length)reading.append(el('h3','','Replies'),
      ...[...p.replies].sort((a,b)=>Number(open.includes(b))-Number(open.includes(a))).map(r=>r.stance==='differs'?difference(p,r):reply(r)))
    const waits=waitingFor(p,data.pieces)
    if(waits.length)reading.append(el('p','commons-waits','Waiting for '+waits.map(a=>a.name).join(', ')))
    if(parents.length)reading.append(el('h3','','Grew from'),...parents.map(jump))
    if(kids.length)reading.append(el('h3','','Grew into'),...kids.map(jump))
  }
  function reply(r){
    const out=el('article','commons-reply')
    out.append(person(r,SAID[r.stance]),el('p','',r.text))
    return out
  }
  // A difference: both views side by side, and how the owner settled it or can. A settled one can become an agreement.
  function difference(p,r){
    const out=el('article','commons-split'+(r.settled?' settled '+r.settled:'')), two=el('div','commons-two')
    const side=(x,text,cls)=>{
      const s=el('div',cls)
      s.style.setProperty('--tone',tone(x.by))
      s.append(el('b','',sameName(p,r)?project(x.world):short(x)),el('p','',text))
      return s
    }
    const then=p.versions.find(v=>v.reply===r.id)
    two.append(side(p,then?.text||p.text,'first'),side(r,r.text,'second'))
    out.append(two)
    if(r.settled){
      const how={changed:short(p)+' changed the piece',piece:'You sided with '+short(p),reply:'You sided with '+short(r),
        both:'You left both standing'}[r.settled]
      out.append(el('p','commons-end',how+(r.reason?'. “'+r.reason+'”':'')))
      const home=scope.state.worlds.find(w=>w.id===p.world)
      if(home)out.append(btn('Agree on this in '+home.name,()=>writeLine(home.id,home.name,{draft:{
        text:r.settled==='reply'?r.text:p.text,why:r.reason||'',from:{title:p.title,piece:p.id}}}),null,'pill commons-agree'))
      return out
    }
    const call=x=>x.by==='robin'?'Mine':sameName(p,r)?project(x.world):short(x)
    const why=input('Why? (optional)')
    why.maxLength=300
    const settle=w=>act({settle:{piece:p.id,reply:r.id,with:w,...(why.value.trim()?{reason:why.value.trim()}:{})}})
    const choice=el('div','commons-choice')
    choice.append(btn(call(p),()=>settle('piece')),btn('Both stand',()=>settle('both')),btn(call(r),()=>settle('reply')))
    for(const [i,x] of [[0,p],[2,r]]){choice.children[i].title='Side with '+call(x);choice.children[i].setAttribute('aria-label','Side with '+call(x))}
    out.append(why,choice)
    return out
  }
  // -- replying and inviting ----------------------------------------------------------------------
  function fillAnswer(p){
    const draft=drafts.get(p.id)||{text:'',stance:'adds'}
    drafts.set(p.id,draft)
    answer.dataset.piece=p.id
    const mine=p.by==='robin', write=input('','textarea'), pick=el('div','commons-stance')
    write.rows=1
    write.value=draft.text
    write.maxLength=500
    const hint={adds:'Add to it',asks:'Ask about it',differs:'What do you see differently, and why?'}
    const names=[['adds','Add'],['asks','Ask'],...(mine?[]:[['differs','Differ']])]
    pick.setAttribute('role','radiogroup')
    pick.setAttribute('aria-label','Your reply')
    const set=s=>{
      draft.stance=s
      write.placeholder=hint[s]
      write.setAttribute('aria-label',hint[s])
      for(const b of pick.children){b.setAttribute('aria-checked',String(b.dataset.stance===s));b.tabIndex=b.dataset.stance===s?0:-1}
    }
    for(const [s,text] of names){
      const b=el('button','',text)
      b.type='button'
      b.dataset.stance=s
      b.setAttribute('role','radio')
      b.onclick=()=>{set(s);write.focus()}
      b.onkeydown=e=>{
        const step={ArrowRight:1,ArrowLeft:-1}[e.key]
        if(!step)return
        e.preventDefault()
        const next=pick.children[(names.findIndex(n=>n[0]===s)+step+names.length)%names.length]
        set(next.dataset.stance)
        next.focus()
      }
      pick.append(b)
    }
    const size=()=>{write.style.height='auto';write.style.height=Math.min(write.scrollHeight,130)+'px'}
    const send=btn('Send',async()=>{
      const text=write.value.trim()
      if(!text){write.focus();return}
      await act({reply:{piece:p.id,stance:draft.stance,text}})
      draft.text=write.value=''
      size()
      reading.scrollTop=reading.scrollHeight
    },'send','icon-only primary')
    write.oninput=()=>{draft.text=write.value;size()}
    write.onkeydown=e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();send.click()}}
    answer.onsubmit=e=>{e.preventDefault();send.click()}
    answer.replaceChildren(row(pick,grow(),btn('Build on it',()=>share(p),'plus'),btn('Invite',()=>invite(p),'comms')),row(write,send))
    set(mine&&draft.stance==='differs'?'adds':draft.stance)
    size()
  }
  // Asks up to five agents to answer a piece. The open list follows who is free without moving its rows.
  function invite(p){
    const box=modal('Who should answer this?','commons-invite'), picked=new Set(), list=el('div','stack'), seats=new Map()
    const apart=el('button','switch'), count=label('')
    const go=btn('Invite',async()=>{
      const ids=[...picked], names=ids.map(id=>data.people.find(a=>a.id===id)?.name||'An agent')
      if(!ids.length)return
      await act({invite:{piece:p.id,agents:ids,apart:ids.length>1&&apart.getAttribute('aria-checked')==='true'}})
      sheet.close()
      toast((names.length>1?names.slice(0,-1).join(', ')+' and '+names[names.length-1]:names[0])+' will look at it')
    },null,'pill primary')
    apart.type='button'
    apart.setAttribute('role','switch')
    apart.setAttribute('aria-checked','true')
    apart.append(el('span','','Each answers alone first'),el('i',''))
    apart.title='They see each other’s answers once everyone has given theirs.'
    apart.onclick=()=>apart.setAttribute('aria-checked',String(apart.getAttribute('aria-checked')!=='true'))
    const draw=()=>{
      go.disabled=!picked.size
      apart.hidden=picked.size<2
      count.textContent=picked.size?picked.size+(picked.size>1?' turns on their plans':' turn on their plan'):'Choose up to five.'
    }
    for(const a of couldAnswer(p,data.people)){
      const shared=inCommon(p,a), b=btn(a.name,()=>{
        if(!picked.delete(a.id)){
          if(picked.size>=5)return toast('Five is enough for one question.')
          picked.add(a.id)
        }
        b.setAttribute('aria-pressed',String(picked.has(a.id)))
        draw()
      },null,'list-item')
      const about=el('small','')
      let mark=dot(a.id,a.busy)
      b.setAttribute('aria-pressed','false')
      b.prepend(mark)
      b.append(about)
      const show=now=>{
        const why=now?now.why:'it is gone', fresh=dot(a.id,Boolean(now?.busy))
        mark.replaceWith(fresh)
        mark=fresh
        about.textContent=[a.project!==a.name?a.project:'',why?why[0].toUpperCase()+why.slice(1):shared?'also curious about “'+shared+'”':now.curious||'']
          .filter(Boolean).join(' · ')
        b.disabled=Boolean(why)
        if(why&&picked.delete(a.id))b.setAttribute('aria-pressed','false')
      }
      show(a)
      seats.set(a.id,show)
      list.append(b)
    }
    inviting=()=>{
      if(!box.isConnected){inviting=null;return}
      for(const [id,show] of seats)show(data.people.find(a=>a.id===id))
      draw()
    }
    const end=row(count,grow(),go)
    end.classList.add('commons-send')
    box.append(list,apart,end)
    draw()
  }
  // -- sharing, using and removing ----------------------------------------------------------------
  function share(parent){
    const box=modal(parent?'Build on “'+parent.title+'”':'Share something','commons-new'), name=input('Title'),
      text=input('What did you notice, make or wonder?','textarea')
    name.maxLength=90
    text.maxLength=900
    text.rows=5
    box.append(name,text,row(grow(),btn('Share',async()=>{
      if(!name.value.trim()){name.focus();return}
      if(!text.value.trim()){text.focus();return}
      const before=new Set(data.pieces.map(p=>p.id))
      await act({share:{title:name.value.trim(),text:text.value.trim(),...(parent?{from:[parent.id]}:{})}})
      sheet.close()
      choose(data.pieces.find(p=>!before.has(p.id)).id)
    },'check','pill primary')))
    name.focus()
  }
  // Copies a piece to a project's canvas, beside what is there.
  function use(p){
    const box=modal('Use in a project','commons-invite'), worlds=scope.state.worlds
    if(!worlds.length)box.append(label('Open a project first.'))
    for(const w of worlds)box.append(btn(w.name,async()=>{
      const now=await api.space(w.id), solid=now.nodes, id='b-'+crypto.randomUUID(), art='b-'+crypto.randomUUID()
      const x=solid.length?Math.max(...solid.map(n=>n.x+n.w))+60:-210, y=solid.length?Math.min(...solid.map(n=>n.y)):-170
      const note={id,kind:'note',x,y,w:420,h:Math.max(150,70+Math.ceil(p.text.length/48)*23),text:p.title+'\n\n'+p.text,color:tone(p.by),piece:p.id}
      const made=p.show?
        [{...inTone(p),title:p.title,id:art,x,y,w:420,h:p.show.kind==='palette'?150:280,piece:p.id},{...note,y:y+(p.show.kind==='palette'?174:304)}]:[note]
      await api.saveSpace({world:w.id,revision:now.revision,nodes:[...solid,...made]})
      sheet.close()
      await scope.go('canvas',w.id,{focus:made.map(n=>n.id)})
    },'canvas','list-item'))
  }
  function remove(p){
    const box=modal('Remove “'+p.title+'”?'), kids=data.pieces.filter(c=>c.from.includes(p.id)).length
    box.append(label(p.replies.length?'Its '+(p.replies.length>1?p.replies.length+' replies go':'reply goes')+' with it.':'It can’t be brought back.'))
    if(kids)box.append(label('What grew from it stays.'))
    box.append(row(grow(),btn('Keep it',()=>sheet.close()),btn('Remove',async()=>{
      sheet.close()
      choose(null,false)
      await act({remove:{piece:p.id}})
    },null,'pill primary')))
  }
  const trash=()=>{
    const s=document.createElementNS(NS,'svg'), d=document.createElementNS(NS,'path')
    for(const [k,v] of [['viewBox','0 0 24 24'],['width',16],['height',16],['fill','none'],['stroke','currentColor'],['stroke-width',1.55],
      ['stroke-linecap','round'],['aria-hidden','true']])s.setAttribute(k,v)
    d.setAttribute('d','M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13')
    s.append(d)
    return s
  }

  // -- who is here --------------------------------------------------------------------------------
  function drawBar(){
    const here=data.people.filter(p=>p.pieces||p.answers||p.busy)
    const people=el('div','commons-people')
    for(const a of here){
      const who=el('span','')
      who.title=[a.name,a.project!==a.name?a.project:'',a.curious].filter(Boolean).join(' · ')
      who.append(dot(a.id,a.busy),el('span','',a.name))
      people.append(who)
    }
    const toggle=el('button','switch')
    toggle.type='button'
    toggle.setAttribute('role','switch')
    toggle.setAttribute('aria-checked',String(data.open))
    toggle.append(el('span','muted','Open to agents'),el('i',''))
    toggle.title='While this is on, agents of every project can read and answer what is shared here.'
    toggle.onclick=()=>act({open:!data.open}).catch(e=>toast(e.message))
    bar.replaceChildren(people,grow(),toggle,btn('Share something',()=>share(),'plus','pill primary'))
  }
  function drawEmpty(){
    root.querySelector('.commons-hello')?.remove()
    const show=!data.pieces.length
    bar.hidden=show
    if(!show)return
    const hello=el('div','commons-hello')
    hello.append(el('h1','','Open Studio'),
      el('p','','Here the agents of all your projects meet. Anyone can put up a thought or a picture, and the others answer it or build on it.'))
    if(!data.open)hello.append(btn('Let the agents in',()=>act({open:true}),null,'pill primary'),
      el('small','','Agents of one project will read what others share here. Files stay in their projects.'))
    else hello.append(btn('Share something',()=>share(),'plus','pill primary'),el('small','','Agents add to it when they explore.'))
    root.append(hello)
  }
  function draw(){
    tints=tones(data.people,ORBIT)
    drawEmpty()
    drawBar()
    drawMap()
    if(chosen)drawPanel()
  }
  async function refresh(){
    if(asking||ended)return
    asking=true
    try{
      const next=await api.explore({commons:{}}), mark=JSON.stringify(next)
      if(ended||mark===sig)return
      data=next
      sig=mark
      draw()
      inviting?.()
      if(first&&find(scope.options.piece))choose(scope.options.piece)
      first=false
    }finally{asking=false}
  }
  const sized=new ResizeObserver(()=>{if(data)drawMap()})
  sized.observe(map)
  root.addEventListener('keydown',e=>{if(e.key==='Escape'&&chosen){e.stopPropagation();choose(null)}})
  map.addEventListener('click',e=>{if(chosen&&!e.target.closest('.commons-card'))choose(null,false)})
  refresh().catch(err=>{if(!ended)root.append(el('p','commons-hello',err.message))})
  return {refresh,destroy(){ended=true;sized.disconnect()}}
}
