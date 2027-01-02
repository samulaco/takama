// Main Group: one group chat with Main and every PM. Their key messages as bubbles in the order they were said, the owner's own
// on the right, and one line to write on. A message reaches only who it tags, or whoever wrote the one it replies to.
import {api,el,btn,row,action,toast,fail,projectName} from './surface.js'
import {inOrder,laidOut,atWork,people,lateFor,waiting} from './group-model.js'
import {face,theirs,mine} from './group-message.js'
import {writing} from './group-write.js'
import {sinceLast} from './group-since.js'
import {threadList} from './thread-list.js'

const STILL=1500       // ms
const HERE=60000       // ms since the pointer moved
const SMALL='takama.canvas.small'
const READ=1500        // ms a new message is in sight before it counts as read

export async function group(scope){
  const {stage}=scope, box=el('section','group'), nodes=new Map(), whole=new Map(), read=new Set()
  let data=await api.group(null,true), drawn='', quietOpen=false, unfolded=null, shown=[]
  const page=el('div','group-wall'), side=el('aside','glass rail beside folded'), list=threadList('group',{state:()=>scope.state,go:scope.open})
  let moved=Date.now(), last=''
  box.append(page)
  // Small, the list is icons only. The owner's choice is the one the canvas keeps.
  const small=()=>{try{return localStorage.getItem(SMALL)!=='0'}catch{return true}}
  const fold=action('Show or hide names','panel',()=>{
    const on=!side.classList.contains('folded')
    try{localStorage.setItem(SMALL,on?'1':'0')}catch{}
    side.classList.toggle('folded',on)
  })
  side.classList.toggle('folded',small())
  side.append(row(fold,el('h2','','Main Group')),list)
  const line=writing(scope,{cards:()=>data.cards,sent:()=>load(true)})
  stage.append(side,box,line.element)

  // Brings the chat up to date and returns its cards.
  async function load(now=false){
    const next=await api.group(null,document.hasFocus()&&Date.now()-moved<HERE)
    if(!scope.current())return data.cards
    data=next
    draw(now)
    return data.cards
  }
  // Runs a pressed answer, and says so only when its reader gets it later.
  const send=async(item,fn,done)=>{
    page.inert=true
    let sent=false
    try{
      await fn()
      sent=true
    }catch(err){fail(err)}
    finally{page.inert=false}
    const cards=await load(true)
    const late=sent&&(done||lateFor([{name:item.name,...(({state,limit})=>({paused:state==='held',limit}))(scope.state.agents.find(a=>a.id===item.agent)||{}),queued:waiting(cards,item.agent)}]))
    if(late)toast(late)
  }
  // Asks for a message's whole words and unfolds it in place.
  async function more(x){
    const asked=await api.group(x.card.world), card=asked.cards.find(c=>c.world===x.card.world)
    const item=[...(card?.items||[]),...(card?.earlier||[]),...asked.heard].find(i=>i.entry===x.item.entry)
    whole.set(x.key,item?.full??x.item.text)
    draw(true)
  }
  // Everything said, oldest first: each project's and Main's messages, and the owner's own lines between them.
  function stream(){
    const lines=data.said||[], known=new Set(lines.map(l=>l.entry))
    const main=data.cards.find(c=>c.world==='desk')||{world:'desk',name:'Main',lead:scope.state.main,items:[]}
    const all=laidOut(inOrder(data.cards,[...lines,...data.notes.filter(n=>!known.has(n.entry)).map(n=>({...n,to:[]}))],data.heard,main))
    const who=people(data.cards,scope.state), name=world=>world==='desk'?'Main':data.cards.find(c=>c.world===world)?.name||projectName(scope.state,world)
    shown=all
    if(!all.length)return []
    const flow=el('div','group-stream')
    flow.append(...all.flatMap(x=>{
      const sig=JSON.stringify([x.card?.name,x.item,x.line,x.settled,x.first,x.echo,whole.get(x.key)]), had=nodes.get(x.key)
      const node=had?.sig===sig?had.node:x.line?mine(x,who,name):
        theirs(scope,x,whole.get(x.key),{reply:()=>line.reply(x),more:()=>more(x).catch(fail),send})
      nodes.set(x.key,{sig,node})
      return x.day?[el('div','group-day',x.day),node]:[node]
    }))
    return [flow]
  }
  // A result or an answer that has been in sight for a moment is read, and stays in the chat.
  function look(){
    if(!document.hasFocus())return
    const frame=box.getBoundingClientRect()
    for(const x of shown){
      if(x.line||x.settled||read.has(x.key)||!['result','reply'].includes(x.item.kind))continue
      const at=nodes.get(x.key)?.node.getBoundingClientRect()
      if(!at||at.bottom<frame.top+40||at.top>frame.bottom-40)continue
      read.add(x.key)
      setTimeout(()=>{
        if(!scope.current()||!document.hasFocus())return read.delete(x.key)
        const done=x.item.kind==='result'?api.reportRead(x.item.entry):api.seen(x.item.thread,x.item.seq,x.item.entry)
        done.then(()=>load(),()=>read.delete(x.key))
      },READ)
    }
  }
  function work(cards,quiet){
    if(!cards.length&&!quiet.length)return []
    const list=el('div','group-work')
    const small=(c,text)=>{
      const b=btn(c.name,()=>scope.talk(c.world),null,'group-at')
      b.prepend(face(c.world,scope.state))
      if(text)b.append(el('small','',text))
      return b
    }
    if(cards.length)list.append(el('h2','group-label','At work'),...cards.map(c=>small(c,atWork(c,scope.state))))
    if(quiet.length){
      const more=btn(quiet.length+(quiet.length===1?' quiet project':' quiet projects'),()=>{quietOpen=!quietOpen;draw(true)},null,'group-quiet last')
      more.setAttribute('aria-expanded',String(quietOpen))
      list.append(more)
    }
    const rest=el('div','group-work rest')
    rest.append(...quiet.map(c=>small(c)))
    return quietOpen&&quiet.length?[list,rest]:[list]
  }
  // Nothing moves under the owner's hand: news waits until the pointer is still.
  page.onpointermove=()=>{moved=Date.now()}
  box.onscroll=()=>look()
  const held=()=>Date.now()-moved<STILL&&page.matches(':hover')
  function draw(now=false){
    const sig=JSON.stringify([data,quietOpen,unfolded,[...whole.keys()],data.cards.filter(c=>c.section==='work').map(c=>atWork(c,scope.state))])
    line.refresh()
    list.refresh()
    if(sig===drawn||!now&&held())return look()
    drawn=sig
    const focus=page.contains(document.activeElement)?document.activeElement:null
    const of=s=>data.cards.filter(c=>c.section===s), top=box.scrollTop, low=box.scrollHeight-box.clientHeight-top<80
    const said=stream(), newest=said[0]?.lastChild
    const parts=[...said,...sinceLast(scope,data.since,unfolded,world=>{
      unfolded=unfolded===world?null:world
      draw(true)
    }),...work(of('work'),of('quiet'))]
    if(!said.length&&!data.since.projects.length){
      const calm=el('div','group-calm')
      calm.append(el('h2','',data.cards.length?'Nothing said here yet':'No projects open yet'))
      if(!data.cards.length)calm.append(btn('Open a project',()=>scope.project(),'plus'))
      parts.unshift(calm)
    }
    page.replaceChildren(...parts)
    // the newest stays in sight, unless the owner has scrolled up to read
    const key=[...nodes].find(([,n])=>n.node===newest)?.[0]||''
    box.scrollTop=low||!last||key.startsWith('robin ')&&key!==last?box.scrollHeight:top
    last=key
    if(focus?.isConnected)focus.focus({preventScroll:true})
    look()
  }
  draw(true)
  return {refresh:()=>load()}
}
