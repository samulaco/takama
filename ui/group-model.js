// Main Group's words and choices: what a message says about itself, and who a line is for.
import {clock,doing,held} from './crew-model.js'
export {clock}

// Everything said in the chat, oldest first: each project's and Main's messages, open or settled, and the owner's own lines
// between them, an answer of his after the message it answers. `heard` is what Main said here, on `main`, its card.
export function inOrder(cards,lines,heard=[],main=null){
  const open=new Set(cards.flatMap(card=>card.items.map(item=>item.entry)))
  const answer=(card,item)=>item.answer&&item.answered?[{at:item.answered,key:'robin answer '+item.entry,
    line:{entry:'answer '+item.entry,at:item.answered,text:item.answer,to:[card.world],quote:{world:card.world,text:item.text}}}]:[]
  const settled=(card,items)=>items.filter(item=>!open.has(item.entry))
    .flatMap(item=>[{at:item.at,key:card.world+' '+item.key,card,item,settled:true},...answer(card,item)])
  return [...cards.flatMap(card=>[...card.items.map(item=>({at:item.at||'~',key:card.world+' '+item.key,card,item})),
    ...settled(card,card.earlier||[])]),...(main?settled(main,heard):[]),
    ...lines.map(line=>({at:line.at,key:'robin '+line.entry,line}))].sort((a,b)=>a.at<b.at?-1:a.at>b.at?1:0)
}
// The day a message was said, as a chat names it.
export function dayName(at,now=new Date()){
  const d=new Date(at), midnight=t=>new Date(t.getFullYear(),t.getMonth(),t.getDate()).getTime()
  if(!at||Number.isNaN(d.getTime()))return ''
  const days=Math.round((midnight(d)-midnight(now))/864e5)
  return days===0?'Today':days===-1?'Yesterday':
    d.toLocaleDateString(undefined,{month:'short',day:'numeric',...(d.getFullYear()===now.getFullYear()?{}:{year:'numeric'})})
}
// The chat laid out: `day` on the first message of each day, `first` on the first of a run by the same sender, `echo` on an
// answer that stands right under the line it answers.
export function laidOut(all,now=new Date()){
  let day='', from='', before=null
  return all.map(x=>{
    const name=dayName(x.at,now), who=x.line?'robin':x.card.world
    const out={...x,day:name&&name!==day?name:'',first:who!==from||Boolean(name&&name!==day),echo:Boolean(x.item?.asked&&before?.line?.text===x.item.asked)}
    day=name||day
    from=who
    before=x
    return out
  })
}
// How a reply to this message reaches its sender: as the answer to a question, as the answer to a report, or as a line.
export function route(item,settled){
  if(!settled&&item.kind==='question'&&item.need==='decision')return 'decide'
  if(!item.answer&&(item.kind==='result'||item.kind==='idea'||(!settled&&item.need==='report_need')))return 'report'
  return 'post'
}
// The options that are pictures: each shows its own.
export const picking=item=>item.options.length>0&&item.pictures.length===item.options.length&&Boolean(item.pictures[0]?.label)
const WAITS={launch:'asks to start someone',held:'is paused',failed:'needs your help',unanswered:'asked someone who never answered',away:'isn’t answering',
  terminal:'waits in its terminal'}
export function says(item){
  if(item.kind==='question')return picking(item)?'asks you to pick':WAITS[item.need]||(item.need==='report_need'?'needs something':'asks')
  return {idea:'has an idea',result:'ready to look at',reply:'answered you'}[item.kind]||''
}
// A question the card can take the answer to. The others are approvals, with more to read first.
export const answerable=item=>item.kind==='question'&&(item.need==='decision'||item.need==='report_need')

// What a project at work is doing, in one line.
export function atWork(card,state){
  const agents=card.busy.map(id=>state.agents.find(a=>a.id===id)).filter(Boolean)
  const who=agents.find(a=>a.id===card.lead)||agents[0]
  if(!who&&card.queued?.length)return held(state.agents.find(a=>a.id===card.queued[0]))||'Starts when a place is free'
  if(!who)return card.waits?'Answering “'+card.waits.text.slice(0,60)+(card.waits.text.length>60?'…':'')+'”':''
  return doing(who).text+(agents.length>1?' · '+agents.length+' at work':'')
}
// Whoever can be written to: the projects in the order of their cards, then Main.
export function people(cards,state){
  const told={needs:'asks something',new:'has something new',work:'at work',quiet:''}, seat=id=>state.agents.find(a=>a.id===id)
  const his=cards.filter(c=>c.world!=='desk').map(c=>({id:c.world,name:c.name,ready:Boolean(c.lead)&&c.state!=='failed',
    paused:c.state==='held',queued:Boolean(c.queued?.includes(c.lead)),limit:seat(c.lead)?.limit,lead:c.lead,
    note:!c.lead?'No lead yet':c.state==='failed'?'Needs your help':seat(c.lead)?.limit?held(seat(c.lead)):c.state==='held'?'Paused':
      c.queued?.includes(c.lead)?'Starts when a place is free':told[c.section]}))
  const main=seat(state.main)
  return [...his,{id:'desk',name:'Main',ready:Boolean(main)&&main.provider!=='hermes'&&main.state!=='failed',paused:main?.state==='held',
    queued:Boolean(cards.find(c=>c.world==='desk')?.queued?.includes(state.main)),limit:main?.limit,lead:state.main,
    note:!main?'Not started':main.provider==='hermes'?'Write in Main’s conversation':main.state==='failed'?'Needs your help':
      main.limit?held(main):main.state==='held'?'Paused':'Answers here'}]
}
// Where a line names someone with an @: `{from,to,ids}` for each, `@everyone` and `@all` as all who can read it now.
export function tags(text,list){
  const low=text.toLowerCase(), names=[...list].sort((a,b)=>b.name.length-a.name.length), out=[]
  for(let i=low.indexOf('@');i>=0;i=low.indexOf('@',i+1)){
    if(i>0&&/[\w@]/.test(low[i-1]))continue
    const rest=low.slice(i+1), ends=n=>!/\w/.test(rest[n]||' ')
    const all=['everyone','all'].find(w=>rest.startsWith(w)&&ends(w.length)), one=names.find(p=>rest.startsWith(p.name.toLowerCase())&&ends(p.name.length))
    if(all)out.push({from:i,to:i+1+all.length,ids:list.filter(p=>p.ready).map(p=>p.id)})
    else if(one)out.push({from:i,to:i+1+one.name.length,ids:[one.id]})
  }
  return out
}
// Who a line is for, in the order of the list.
export function mentions(text,list){
  const ids=new Set(tags(text,list).flatMap(t=>t.ids))
  return list.filter(p=>ids.has(p.id)).map(p=>p.id)
}
// A line in pieces, the names it tags marked `at`.
export function marked(text,list){
  const out=[]
  let at=0
  for(const t of tags(text,list)){
    if(t.from>at)out.push({text:text.slice(at,t.from)})
    out.push({text:text.slice(t.from,t.to),at:true})
    at=t.to
  }
  return at<text.length?[...out,{text:text.slice(at)}]:out
}
// Who a line goes to: those it tags; with no tag and no reply, Main when Main can read it, else nobody and it is a note.
export function goesTo(text,list,reply=false){
  const ids=mentions(text,list)
  return ids.length||reply||!list.find(p=>p.id==='desk')?.ready?ids:['desk']
}
// The name being typed after an @, at the end of what is written so far.
export const naming=text=>text.match(/(?:^|\s)@([^@\n]{0,40})$/)?.[1]??null
// The same, unless that name is already a whole tag with something after it.
export function typing(text,list){
  const name=naming(text), from=name==null?-1:text.length-name.length-1
  return name==null||tags(text,list).some(t=>t.from===from&&t.to<text.length)?null:name
}
export function found(list,name){
  const wanted=(name||'').trim().toLowerCase()
  return wanted?list.filter(p=>p.name.toLowerCase().split(/\s+/).some(w=>w.startsWith(wanted))||p.name.toLowerCase().startsWith(wanted)):list
}
// Who of these reads it later: one whose plan's limit has run out, one on hold, and one that starts when another agent has
// finished. Said after sending.
export function lateFor(people){
  const rest=people.filter(p=>!p.limit), paused=rest.filter(p=>p.paused).map(p=>p.name), queued=rest.filter(p=>p.queued&&!p.paused).map(p=>p.name)
  return [...people.filter(p=>p.limit).map(p=>p.name+' reads it after '+clock(p.limit)+', when its plan’s limit lifts.'),
    paused.length?paused.join(' and ')+(paused.length>1?' are paused and read':' is paused and reads')+' it later.':'',
    queued.length?queued.join(' and ')+(queued.length>1?' start':' starts')+' when a place is free.':''].filter(Boolean).join(' ')
}
// Whether this agent waits for a place, on the cards as they are now.
export const waiting=(cards,agent)=>cards.some(c=>c.queued?.includes(agent))
export function hint(chosen,list,reply=null){
  const who=chosen.map(id=>list.find(p=>p.id===id)).filter(Boolean), names=who.map(p=>p.name), projects=chosen.filter(id=>id!=='desk'), waits=lateFor(who)
  const away=who.find(p=>p.ready===false)
  if(away)return away.name+' can’t read it now: '+away.note.toLowerCase()+'.'
  if(reply&&names.length<2)return waits||'Only '+reply+' reads your reply.'
  if(!names.length){
    const main=list.find(p=>p.id==='desk')
    return main?.ready?'With no tag it goes to Main. @ tags a project or everyone.':'Main can’t read it now, so with no tag it stays as your note.'
  }
  if(names.length===1&&waits)return waits
  if(!projects.length)return 'Main will answer here.'
  if(names.length===1)return names[0]+' will answer here.'
  const count=['','','Two','Three','Four','Five','Six','Seven','Eight'][names.length]||String(names.length)
  return 'Each one gets its own copy. '+(waits||count+' agents will answer here.')
}
// What happened in a project, in one line.
export function changed(p){
  const many=(n,one,more)=>n?n+' '+(n===1?one:more):''
  return [many(p.answered.count,'note answered','notes answered'),many(p.done.count,'thing finished','things finished'),
    many(p.made.count,'new file','new files'),p.main?p.main.answer?'answered Main':'Main wrote':''].filter(Boolean).join(' · ')
}
