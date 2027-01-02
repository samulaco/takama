// One message in Main Group: a bubble from a project or from Main, a bubble of the owner's own, and the answers one press gives.
import {api,el,btn,row,icon,basename,safeColor,hash} from './surface.js'
import {planetImage,mainFace} from './planets.js'
import {thumbnail,address,followLinks,openFile,kindOf} from './files.js'
import {says,answerable,picking,clock,marked,mentions} from './group-model.js'
import {drawFlowcharts} from './diagram.js'

const md=window.TAKAMA_MARKDOWN, model=window.TAKAMA_MODEL
const LONG=420        // characters after which a message folds
const SWIPE=56        // px a finger moves a bubble to reply to it

// A project's planet, or Main's mark.
export function face(id,state){
  const world=state.worlds.find(w=>w.id===id)
  return world?planetImage(world):mainFace(state)
}
// The color of a project's name and bubble: its own, or one picked from its id while it has none.
function tint(id,state){
  const world=state.worlds.find(w=>w.id===id)
  if(!world)return ''
  const hues=Object.values(model.WORLD_COLORS)
  return safeColor('hsl('+(world.color in model.WORLD_COLORS?model.WORLD_COLORS[world.color]:hues[hash(world.id)%hues.length])+' 72% 78%)')
}
// A picture or a film, small: a press opens it large.
function picture(p){
  const film=kindOf(p.path)==='video', b=btn(p.label||'Open '+basename(p.page||p.path),()=>openFile(p.page||p.path),null,'group-picture')
  if(film){
    const still=el('video','thumb')
    still.muted=true
    still.preload='metadata'
    still.playsInline=true
    address(p.path).then(url=>{still.src=url+'#t=0.1'},()=>b.remove())
    b.replaceChildren(still,icon('play',22))
  }else b.replaceChildren(thumbnail(p.path,''))
  b.setAttribute('aria-label',b.title)
  return b
}
// An agent's whole words. Only messageHtml may fill innerHTML: it escapes every character.
function whole(text){
  const box=el('div','said')
  box.innerHTML=md.messageHtml(text)
  drawFlowcharts(box)
  followLinks(box,'',path=>openFile(path))
  return box
}
function points(list){
  const ul=el('ul','group-points')
  ul.append(...list.map(p=>el('li','',p)))
  return ul
}
// The message a bubble answers: whose it was, and its first words.
function quote(name,text){
  const box=el('div','group-quote')
  box.append(el('b','',name),el('span','',text))
  return box
}
// The answers one press gives: what to pick from, or what else can be done. `send(fn)` runs one and brings the chat up to date.
function quick(scope,card,item,send){
  const box=el('div','group-quick'), seen=picking(item), picks=el('div',seen?'group-pictures':'picks'), rest=row()
  if(item.kind==='question'&&item.need==='decision')item.options.forEach((o,i)=>{
    const b=btn(o,()=>send(item,()=>api.decide(item.entry,i)),null,'group-answer')
    if(seen)b.prepend(thumbnail(item.pictures[i].path,''))
    picks.append(b)
  })
  picks.style.setProperty('--n',Math.min(item.options.length,3))
  if(item.need==='failed'&&card.world!=='desk')rest.append(btn('Start it again',()=>send(item,()=>api.startAgain(item.agent),item.name+' is starting again.')))
  if(item.kind==='question'&&!answerable(item))rest.append(btn('Look at it',()=>scope.answer({entry:item.entry,kind:item.need,agent:item.agent})))
  if(item.kind==='idea')rest.append(btn('Try it',()=>send(item,()=>api.reportAnswer(item.entry,'Yes, try it.'))),
    btn('Not now',()=>send(item,()=>api.reportDismiss(item.entry))))
  rest.classList.add('answers')
  box.append(...[picks,rest].filter(part=>part.childElementCount))
  return box.childElementCount?box:null
}
// A finger that drags a bubble to the right replies to it.
function swipes(bubble,reply){
  let from=null
  bubble.onpointerdown=e=>{from=e.pointerType==='touch'?{x:e.clientX,y:e.clientY}:null}
  bubble.onpointermove=e=>{
    if(!from)return
    const dx=e.clientX-from.x
    if(Math.abs(e.clientY-from.y)>28){from=null;bubble.style.transform='';return}
    bubble.style.transform=dx>8?'translateX('+Math.min(dx,SWIPE+12)+'px)':''
    if(dx>SWIPE){from=null;bubble.style.transform='';reply()}
  }
  bubble.onpointerup=bubble.onpointercancel=()=>{from=null;bubble.style.transform=''}
  bubble.ondblclick=()=>reply()
}

// A message from a project or from Main. `x` is its place in the chat; `full` its whole words once asked for.
// `on.reply()` starts a reply to it, `on.more()` asks for its whole words, `on.send(item,fn)` runs a pressed answer.
export function theirs(scope,x,full,on){
  const {card,item,settled}=x, node=el('article','group-msg theirs'+(x.first?' first':'')+(settled?'':' open')), bubble=el('div','group-bubble')
  if(tint(card.world,scope.state))node.style.setProperty('--tone',tint(card.world,scope.state))
  if(x.first){
    const name=btn(card.name,()=>scope.talk(card.world),null,'group-from'), top=el('header','group-top')
    name.style.color=tint(card.world,scope.state)
    name.title='Open '+card.name
    top.append(name)
    if(item.agent&&card.lead&&item.agent!==card.lead&&item.name)top.append(el('small','',item.name))
    bubble.append(top)
    node.append(face(card.world,scope.state))
  }
  const state=!settled&&(item.kind==='question'||item.kind==='idea')?says(item):''
  if(state)bubble.append(el('small','group-says',state))
  if(item.asked&&!x.echo)bubble.append(quote('You',item.asked))
  const long=item.more||item.text.length>LONG
  if(full!=null){
    bubble.append(whole(full))
    if(item.need==='report_need')bubble.append(el('p','group-text',item.text))
  }else{
    if(item.said)bubble.append(el('p','group-context',item.said))
    const words=el('p','group-text'+(long?' folded':''),item.text)
    bubble.append(words)
    if(item.points.length)bubble.append(points(item.points))
  }
  if(item.idea)bubble.append(el('p','group-idea',item.idea))
  const seen=picking(item)?[]:item.pictures.filter(p=>!p.earlier).slice(0,4)
  if(seen.length){
    const look=el('div','group-look'+(seen.length>1?' many':''))
    look.append(...seen.map(picture))
    bubble.append(look)
  }
  const files=item.open.filter(p=>!item.pictures.some(s=>s.path===p||s.page===p)).slice(0,4)
  if(files.length){
    const list=el('div','group-files')
    list.append(...files.map(p=>btn(basename(p),()=>openFile(p),'file','group-file')))
    bubble.append(list)
  }
  const foot=el('footer','group-meta')
  if(long&&full==null)foot.append(btn('Read more',()=>on.more(),null,'group-more'))
  if(clock(item.at))foot.append(el('time','',clock(item.at)))
  if(!settled&&(item.kind==='result'||item.kind==='reply'))foot.append(el('i','group-new'))
  if(foot.childElementCount)bubble.append(foot)
  const back=btn('Reply to '+card.name,()=>on.reply(),'undo','icon-only group-reply')
  const line=el('div','group-row')
  line.append(bubble,back)
  swipes(bubble,on.reply)
  const answers=settled?null:quick(scope,card,item,on.send)
  const col=el('div','group-col')
  col.append(...[line,answers].filter(Boolean))
  node.append(col)
  return node
}
// A line the owner wrote here. `people` are those a line can tag; `name(world)` is a project's name.
export function mine(x,people,name){
  const line=x.line, node=el('article','group-msg mine'+(x.first?' first':'')), bubble=el('div','group-bubble'), words=el('p','group-text')
  if(line.quote)bubble.append(quote(name(line.quote.world),line.quote.text))
  const named=new Set(mentions(line.text,people))
  words.append(...marked(line.text,people).map(p=>p.at?el('b','group-tagged',p.text):p.text))
  const unsaid=line.quote?[]:line.to.filter(id=>!named.has(id)), foot=el('footer','group-meta')
  foot.append(el('span','',!line.to.length?'Only you':unsaid.length?'To '+unsaid.map(name).join(', '):''),el('time','',clock(line.at)))
  bubble.append(words,foot)
  node.append(bubble)
  return node
}
