// What is on Hotaru's mind: his needs, boredom, interests and thoughts, and what sleep did (resident_mind.py).
import {el,when} from './surface.js'
import {NEED,lately,returning,slept,titleOf} from './hotaru-model.js'

const since=day=>{
  const d=new Date(day+'T12:00:00')
  return d.toDateString()===new Date().toDateString()?'Since today':'Since '+d.toLocaleDateString(undefined,{month:'short',day:'numeric'})
}
function meter(name,level,small,{title='',low=false,of=''}={}){
  const line=el('div','moon-need'), track=el('span','moon-bar'), fill=el('i')
  Object.assign(line.dataset,{low,of})
  line.title=title
  track.setAttribute('role','meter')
  track.setAttribute('aria-label',name)
  track.setAttribute('aria-valuemin','0');track.setAttribute('aria-valuemax','100');track.setAttribute('aria-valuenow',level)
  fill.style.width=level+'%'
  track.append(fill)
  line.append(el('b','',name),track,el('small','',small))
  return line
}
const often=n=>n===2?'twice':n+' times'

export function mindRows(m){
  const out=[], needs=el('div','moon-needs')
  needs.append(...m.needs.map(n=>meter(NEED[n.id],n.level,lately(n),{low:n.low,title:n.by+(n.last?'. Last: '+n.last.what:'')})))
  if(m.bored)needs.append(meter('Boredom',m.bored.level,m.bored.level?'Falls when he sleeps':'None',
    {of:'boredom',low:m.bored.level>=60,title:'Going back to the same thing within a day'}))
  out.push(needs)
  const thought=t=>{
    const a=el('article','moon-question')
    a.append(el('b','',t.what))
    if(t.id===m.going?.id)a.append(el('p','','Because '+m.going.because))
    a.append(el('small','',since(t.day)+(t.also?.length?' · joined with '+t.also.length+' like it':'')))
    return a
  }
  const small=text=>el('p','moon-line small',text)
  const part=(title,rows)=>{if(rows.length)out.push(el('h3','',title),...rows)}
  part('Went back to today',(m.bored?.of||[]).map(x=>small((x.kind==='source'?titleOf(x.what):x.what)+' · '+often(x.times))))
  part('Interests, by the days he came back',(m.interests||[]).map(i=>{
    const line=meter(i.what,i.level,i.days+' days',{of:'interest',title:i.faded?'Not for a while':'Last on '+i.last})
    line.dataset.faded=i.faded
    return line
  }))
  out.push(el('h3','','On his mind, with room for '+m.room))
  out.push(...m.held.length?m.held.map(thought):[el('p','moon-quiet','Nothing right now.')])
  part('Waiting',m.waiting.map(thought))
  part('What keeps coming back',returning(m.returns).map(small))
  part('How he slept',m.nights.map(n=>{
    const a=el('article','moon-question')
    a.append(el('b','',slept(n)))
    if(n.pair)a.append(el('p','',n.pair.map(p=>p.includes('/')&&/\.\w+$/.test(p)?titleOf(p):p).join(' + ')))
    a.append(el('small','',when(new Date(n.at*1000).toISOString())))
    return a
  }))
  part('Faded, still kept',m.faded.slice(0,12).map(thought))
  part('Finished',m.done.slice(0,12).map(thought))
  return out
}
