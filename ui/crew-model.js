// What each agent is doing, in words, and who answered whom.

// At work right now. Starting counts: a Codex seat runs its whole first task before it has a session.
export const working=a=>Boolean(a&&!a.retired&&!['failed','stopped','held'].includes(a.state)&&(a.busy||['running','working','launching'].includes(a.state)))
const file=t=>t.split('/').filter(Boolean).pop()||t
const quoted=t=>'“'+(t.length>48?t.slice(0,47).trimEnd()+'…':t)+'”'
const STEPS={Read:t=>'Reading '+file(t),NotebookRead:t=>'Reading '+file(t),
  Write:t=>'Writing '+file(t),Edit:t=>'Writing '+file(t),MultiEdit:t=>'Writing '+file(t),
  Grep:()=>'Looking through files',Glob:()=>'Looking through files',LS:()=>'Looking through files',WebSearch:t=>'Looking up '+quoted(t),
  WebFetch:t=>{try{return 'Reading '+new URL(t).hostname.replace(/^www\./,'')}catch{return 'Reading a page'}},
  Bash:t=>t||'Running a command',Task:t=>t||'Planning',Agent:t=>t||'Planning',TodoWrite:()=>'Planning',ToolSearch:()=>'Getting ready',Skill:()=>'Getting ready'}
const TOOLS={post:'Writing a message',read:'Reading messages',ask:'Asking a colleague',report:'Writing a report',
  assign:'Handing out work',peers:'Seeing who is here',
  designos:'Looking over TAKAMA OS',project_status:'Checking a project',read_space:'Looking at the canvas',
  edit_space:'Working on the canvas',look:'Looking at a picture',
  commons:'In the Open Studio',screenshot:'Looking at a page',preview_media:'Looking at pictures',
  media_notes:'Noting what a picture shows',practice:'Following a question',
  research:'Looking something up',collect:'Picking up a piece',taste:'Thinking about what is good',
  about_me:'Looking back',thoughts:'Sorting thoughts',
  wake_me:'Getting ready to rest',propose_space:'Showing a study',evolve_identity:'Changing looks',
  agreements:'Reading what was agreed',ledger:'Updating the plan',status:'Saying where it is'}
// A step as the tools name it ("Read · Projects/Film/Plan.md", or "Using read space" from Codex), said as a person would.
export function said(step){
  const text=String(step||'').trim(), [tool,...rest]=text.split(' · '), target=rest.join(' · ').trim()
  const plain=text.match(/^Using ([a-z ]+)$/), known=plain&&plain[1].replaceAll(' ','_')
  if(known&&Object.hasOwn(TOOLS,known))return TOOLS[known]
  if(tool.startsWith('takama ')){const name=tool.slice(7);return TOOLS[name]||'Using '+name.replaceAll('_',' ')}
  if(Object.hasOwn(STEPS,tool)&&(target||/^(Grep|Glob|LS|Bash|Task|Agent|TodoWrite|ToolSearch|Skill)$/.test(tool)))return STEPS[tool](target)
  return text
}
// How long it has been going: nothing for the first minute, then 4 min, 1 h 20 min.
export function lasting(since,now=Date.now()){
  const min=Math.floor((now-Date.parse(since))/6e4)
  return !(min>=1)?'':min<60?min+' min':Math.floor(min/60)+' h'+(min%60?' '+min%60+' min':'')
}
export const clock=at=>at&&!Number.isNaN(new Date(at).getTime())?new Date(at).toLocaleTimeString(undefined,{hour:'numeric',minute:'2-digit'}):''
// Why an agent has not started or gone on yet: its plan's limit, or no free place.
export const held=a=>a?.limit?'Plan limit until '+clock(a.limit):a?.queued?'Starts when a place is free':''
// What an agent is doing, as {text, tone}.
export function doing(a,needs){
  if(a.state==='failed')return {text:'Needs your help',tone:'needs'}
  if(['robin','pm'].includes(a.hold))return {text:a.busy?'Pausing after this turn':'Paused',tone:'quiet'}
  if(a.limit)return {text:held(a),tone:'quiet'}
  if(needs?.has(a.id))return {text:'Waiting for you',tone:'needs'}
  if(a.waiting_on)return {text:'Waiting for '+a.waiting_on,tone:'busy'}
  if(working(a))return {text:said(a.doing?.text)||(a.state==='launching'?'Getting started':'Working'),tone:'busy'}
  if(a.hold||a.state==='held')return {text:'Paused',tone:'quiet'}
  if(a.queued)return {text:held(a),tone:'quiet'}
  if(a.asleep||a.state==='resting')return {text:'Asleep',tone:'quiet'}
  return {text:'Ready',tone:'ready'}
}
// Who has answered whom in the Commons: one tie for each pair, with the piece they last met on.
export function ties(pieces,of=x=>x.by){
  const out=new Map(), by=new Map(pieces.map(p=>[p.id,p]))
  const meet=(x,y,title,at,piece)=>{
    const a=of(x), b=of(y)
    if(a===b||x.by==='robin'||y.by==='robin'||!a||!b)return
    const key=[a,b].sort().join('|'), old=out.get(key)
    out.set(key,{a,b,count:(old?.count||0)+1,piece:!old||at>old.at?piece:old.piece,title:!old||at>old.at?title:old.title,at:!old||at>old.at?at:old.at})
  }
  for(const p of pieces){
    for(const r of p.replies)meet(r,p,p.title,r.at,p.id)
    for(const f of p.from)if(by.has(f))meet(p,by.get(f),p.title,p.at,p.id)
  }
  return [...out.values()]
}
