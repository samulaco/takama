// Hotaru's state in words, and where his things stand, with no DOM.
// Says only what the host reports (resident.py); never make up what he is doing.
import {said} from './crew-model.js'

export const HOME='Projects/Hotaru'
export const PLACE=HOME+'/moon.html'      // his own moon, once he makes it
export const TASTE=HOME+'/taste.md'
// Spots on the moon's top face, in its 640 by 560 frame. The first is for the newest thing.
export const SPOTS=[[320,158],[196,206],[444,206],[256,170],[384,170],[250,262],[392,262],[320,284]]

const clock=t=>new Date(t*1000).toLocaleTimeString([],{hour:'2-digit',minute:'2-digit',hourCycle:'h23'})
const times=v=>v?.until?clock(v.until):''

// {text, asleep, wake}: one sentence, whether he sleeps, and what the button offers ('wake', 'rest' or null).
// While he answers the owner he counts as awake, even when his own time is over.
export function saying(v){
  if(!v)return {text:'',asleep:true,wake:null}
  const name=v.name
  if(v.old)return {text:name+' can wake after Aki restarts.',asleep:true,wake:null}
  if(v.talking&&['resting','resting by choice','out of energy','taking a breath'].includes(v.why))
    return {text:v.talking.doing?.text?name+' · '+said(v.talking.doing.text):name+' is awake',asleep:false,wake:v.why==='resting'?'wake':'rest'}
  const due=v.energy?.until?clock(v.energy.until):''
  switch(v.why){
    case 'busy':if(v.quiet)return {text:name+' is looking back',asleep:false,wake:'rest'}
      return {text:v.doing?name+' · '+said(v.doing):name+' is awake',asleep:false,wake:'rest'}
    case 'taking a breath':case null:case undefined:return {text:name+' is awake, between two things',asleep:false,wake:'rest'}
    case 'hearing Robin':return {text:name+' is reading what you wrote',asleep:false,wake:'rest'}
    case 'waking':return {text:name+' is waking up',asleep:true,wake:'rest'}
    case 'resting by choice':return {text:name+' chose to rest'+(times(v)?' until '+times(v):''),asleep:true,wake:'rest'}
    case 'out of energy':return {text:name+' is out of energy'+(due?' until '+due:''),asleep:true,wake:'rest'}
    case 'could not start':return {text:v.problem||name+' could not wake',asleep:true,wake:'wake'}
    case 'not answering':return {text:name+' isn’t answering',asleep:true,wake:'wake'}
    case 'on hold':return {text:name+' is waiting for '+(v.label||'room'),asleep:true,wake:'rest'}
    default:return {text:v.agent?name+' is resting':name+' hasn’t woken up yet',asleep:true,wake:'wake'}
  }
}

export const dollars=n=>'$'+n.toFixed(2)
// What being awake uses, in one line beside the button.
export function costs(v){
  if(!v?.label)return ''
  if(v.cost==='pay-per-use')return v.money?'You pay for '+v.label+' as it is used: '+dollars(v.money.spent)+' of '+dollars(v.money.limit)+' today':
    'Uses '+v.label+', which you pay for as it is used'
  return v.energy?.known?'Uses your '+v.label+' plan and stops at half of its five-hour limit':
    'Uses your '+v.label+' plan, up to 6 times awake in five hours'
}

// The spot each thing stands on. It keeps its spot; a new one takes a free one, clear of what the owner left.
export function settle(before,paths,left=[]){
  const here=paths.slice(0,SPOTS.length), out=new Map()
  for(const p of here)if(before.has(p))out.set(p,before.get(p))
  const used=new Set(out.values()), free=SPOTS.map((_,i)=>i).filter(i=>!used.has(i))
  const covers=i=>left.some(g=>hides(SPOTS[i],g))
  free.sort((a,b)=>covers(a)-covers(b)||a-b)
  for(const p of here)if(!out.has(p))out.set(p,free.shift())
  return out
}

// The top face, and the places for what the owner leaves without dropping it somewhere.
const MIDDLE=[320,211], HALF=[220*.9,108*.9]
export const LEFT=[[150,213],[490,213],[286,294],[354,294],[200,240],[440,240]]
// Whether the newest thing, the largest, would hide what the owner left if it stood on this spot.
export const hides=([x,y],[gx,gy])=>y>=gy&&Math.abs(x-gx)<76&&y-gy<82
// A dropped point on the top face; outside it, the nearest edge.
export function onto([x,y]){
  const dx=x-MIDDLE[0], dy=y-MIDDLE[1], far=Math.abs(dx)/HALF[0]+Math.abs(dy)/HALF[1]
  return far<=1?[Math.round(x),Math.round(y)]:[Math.round(MIDDLE[0]+dx/far),Math.round(MIDDLE[1]+dy/far)]
}
// Where each gift lies. The oldest keeps its place when something new arrives.
export function lay(gifts){
  const here=gifts.slice(0,LEFT.length), taken=new Set(), out=new Map()
  for(const g of [...here].reverse()){
    if(g.place){out.set(g.id,onto(g.place));continue}
    const i=LEFT.findIndex((_,n)=>!taken.has(n))
    taken.add(i)
    out.set(g.id,LEFT[i])
  }
  return out
}

// His project and conversation, which Comms and Worlds leave out: he lives in Explore.
const HOTARU='agt_hotaru'
export function hisPlace(state){
  const world=state.agents.find(a=>a.id===HOTARU)?.world||'hotaru'
  return {world,room:state.rooms.find(r=>r.world===world&&r.kind==='direct'&&r.members?.includes(HOTARU))}
}
// A note under words just sent, only when he can't read them at once.
export function heard(name,{busy,asleep}){
  return asleep?name+' was asleep when you sent this':busy?name+' is busy and reads this next':''
}
// How long a bubble stays, in milliseconds, by its length.
export const lingers=text=>Math.min(90e3,9000+(text||'').length*75)

// Counts in words, of only what TAKAMA saw.
const often=n=>n===1?'once':n===2?'twice':n+' times'
export function stands(like){
  if(like.feel==='dislike')return ''
  if(!like.times)return 'No sign of it yet'
  return 'Went to it '+often(like.times)+(like.times>1?', on '+like.days+(like.days===1?' day':' days'):'')
}
export function became(gift){
  if(gift.used.length)return 'Used in '+gift.used.map(titleOf).join(', ')
  return gift.looked?'Opened '+often(gift.looked):'No sign yet that it was opened'
}
// How far something he likes has come (resident_mind.py). A new interest gets no words.
export const grown=like=>({hobby:'A hobby: made in more than one form',out:'Out in the world: on a project’s canvas'})[like.stage]||''

// The line under his name: what drew him to what he is doing, how he woke, or what his last sleep did.
export function within(v,asleep){
  const m=v?.mind
  if(!m)return ''
  if(asleep)return m.nights[0]&&m.nights[0].n===m.n?slept(m.nights[0]):''
  if(m.going)return '“'+m.going.what+'”, because '+m.going.because
  return m.mood?({tired:'Tired',bored:'Bored'}[m.mood.is]||'Woke up '+m.mood.is)+': '+about(m.mood.why):''
}
// The host's reasons speak to him; here "you" becomes "he".
const about=why=>why.replace(/\byou have\b/g,'he has').replace(/\byou were\b/g,'he was').replace(/\byour\b/g,'his').replace(/\byou\b/g,'he')
const count=(n,one,many)=>n+' '+(n===1?one:many)
export function slept(night){
  const did=[]
  if(night.cleared)did.push(count(night.cleared,'thought','thoughts')+' put down')
  if(night.joined)did.push(night.joined+' joined with one like it')
  if(night.faded)did.push(night.faded+' faded')
  if(night.aside?.length)did.push(count(night.aside.length,'old question','old questions')+' resting')
  if(night.bored?.[0]>night.bored?.[1])did.push('boredom down from '+night.bored[0]+' to '+night.bored[1])
  if(night.pair)did.push('two things came together')
  return (night.kind==='sleep'?'A long sleep':'A nap')+(did.length?': '+did.join(', '):'')
}
// `company` is an older name of `social`.
export const NEED={discovery:'Discovery',surprise:'Surprise',range:'Range',social:'Social',company:'Social'}
export function lately(need){
  if(need.ago==null)return 'Not seen yet'
  return need.ago<=0?'This time awake':need.ago===1?'One time awake ago':need.ago+' times awake ago'
}
export function returning(r){
  const out=r.words.map(([w,n])=>'“'+w+'” in '+n+' of '+r.of+' titles, questions and thoughts')
  if(r.form)out.push(r.form[1]+' of the last '+r.files+' things are '+r.form[0])
  return out
}

// The bars beside the moon: {id, name, level, said, why, warn}. `warn` marks one that is low, or boredom that is high.
export function barsOf(v){
  const out=[], left=v.energy?.left
  if(left!=null)out.push({id:'energy',name:'Energy',level:left,said:(v.energy.known||left===0||left===100?'':'about ')+left+'%',
    why:v.cost==='pay-per-use'&&v.money?'What is left of the '+dollars(v.money.limit)+' a day '+v.name+' may use':
      'What is left of the part of your '+v.label+' plan '+v.name+' may use',warn:left<=20})
  for(const n of v.mind?.needs||[])out.push({id:n.id,name:NEED[n.id],level:n.level,said:n.level+' of 100',warn:n.low,
    why:n.by+(n.last?'. Last: '+n.last.what:'')})
  const bored=v.mind?.bored
  if(bored)out.push({id:'boredom',name:'Boredom',level:bored.level,said:bored.level+' of 100',warn:bored.level>=BORED,
    why:bored.of[0]?'Went back today to '+bored.of.slice(0,3).map(x=>x.kind==='source'?titleOf(x.what):x.what).join(', '):
      'Rises when he goes back to the same thing within a day'})
  return out
}
const BORED=60

// -- his line of thought ------------------------------------------------------------------------
// Versions of one file saved soon after one another stand as one line.
export function joined(lines){
  const out=[]
  for(const x of lines){
    const last=out[out.length-1]
    if(x.kind==='made'&&last?.kind==='made'&&last.path===x.path&&x.at-last.at<900)out[out.length-1]={...x,what:last.what,times:(last.times||1)+1}
    else out.push(x)
  }
  return out
}
export function dayOf(at,now=new Date()){
  const d=new Date(at*1000), days=Math.round((new Date(now).setHours(0,0,0,0)-new Date(d).setHours(0,0,0,0))/864e5)
  return days===0?'Today':days===1?'Yesterday':d.toLocaleDateString(undefined,{weekday:'long',month:'long',day:'numeric'})
}
// One line in words: {own, verb, text, more, found, paths}. `own` marks words he wrote himself.
export function stepOf(x){
  const s={own:x.kind==='said'||x.kind==='thinking',verb:'',text:x.what||'',more:[],found:x.found||'',paths:x.paths||(x.path?[x.path]:[])}
  if(x.because)s.more.push('Because '+x.because)
  switch(x.kind){
    case 'thinking':s.more.push('Thinking');break
    case 'woke':s.verb='Woke up'+(x.quiet?' to look back':'');s.text=x.mood?x.mood.is+': '+about(x.mood.why):'';break
    case 'kept':s.verb='Keeps in mind:';break
    case 'took':s.verb='Went to:';break
    case 'waits':s.verb='Let wait:';break
    case 'done':s.verb='Finished:';break
    case 'surprised':s.verb='Did not expect:';break
    case 'wondered':s.verb='Began to wonder:';break
    case 'reflected':s.verb='Noted:';s.more.push('On “'+x.about+'”');break
    case 'liked':s.verb=x.feel==='dislike'?'Does not like:':'Likes:';break
    case 'looked':s.verb='Looked at';s.text=s.paths.slice(0,3).map(titleOf).join(', ')+(s.paths.length>3?' and '+(s.paths.length-3)+' more':'');break
    case 'made':s.verb=x.what==='new'?'Made':'Changed';s.text=titleOf(x.path)+(x.times>1?', '+x.times+' versions':'');break
    case 'asked':s.verb='Asked the web:';if(x.expected)s.more.push('Expected: '+x.expected);break
    case 'slept':s.text=slept(x.night);break
    case 'changed':s.verb=x.what==null?'Let go of a line about himself:':x.before?'Rewrote a line about himself:':'Wrote about himself:'
      s.text=x.what??x.before;if(x.undone)s.more.push('You took this back');break
    case 'note':s.verb='Left you a note:';break
    case 'rests':s.verb='Rests for '+count(x.minutes,'minute','minutes')+(s.text?':':'');break
  }
  return s
}

// -- his taste ----------------------------------------------------------------------------------
// What he said he likes, then each paragraph of his notes, newest first: {id, title, why, facts, paths, faded}.
export function tilesOf(v){
  const likes=(v.likes||[]).map(l=>({id:'like '+l.what,title:(l.feel==='dislike'?'Not for '+v.name+': ':'')+l.what,why:l.because,
    facts:[stands(l),grown(l),l.faded?'Not for a while':''].filter(Boolean),paths:l.signs,faded:Boolean(l.faded)}))
  const notes=[], made=new Map((v.made||[]).map(m=>[m.path.split('/').pop(),m.path]))
  let under=''
  for(const part of v.taste.split(/\n\s*\n/).map(p=>p.trim()).filter(Boolean)){
    const lines=part.split('\n')
    if(/^#{1,6} /.test(lines[0])){under=/^# /.test(lines[0])?'':lines[0].replace(/^#+ /,'');lines.shift()}
    const why=lines.join('\n').replace(/`([^`]*)`/g,'$1').replace(/\*\*?([^*]+)\*\*?/g,'$1').trim()
    if(!why)continue
    const names=[...new Set(part.match(/[\w][\w-]*\.[a-z0-9]{2,4}\b/gi)||[])]
    const title=why.match(/^.*?[.!?](?=\s|$)/s)?.[0]||why
    notes.push({id:'note '+why.slice(0,80),title,why:why.slice(title.length).trim(),facts:under?[under]:[],
      paths:names.map(n=>made.get(n)).filter(Boolean),faded:false})
  }
  return [...likes.filter(l=>!l.faded),...notes.reverse(),...likes.filter(l=>l.faded)]
}

// A change can be taken back while the line still reads the way that change left it.
export function reversible(change,lines){
  return !change.undone&&(lines.find(l=>l.id===change.line)?.line??null)===change.after
}

export const titleOf=path=>path.split('/').pop().replace(/\.[^.]+$/,'').replace(/[-_]+/g,' ')
