// Sorts a project's pictures into floors by age, newest first.

const MONTHS=['January','February','March','April','May','June','July','August','September','October','November','December']
const DAY=864e5

const stamp=f=>{
  const t=typeof f.modified==='number'?f.modified:Date.parse(f.modified)
  return Number.isFinite(t)?t:null
}
const midnight=t=>{const d=new Date(t);return new Date(d.getFullYear(),d.getMonth(),d.getDate()).getTime()}
const short=(t,now)=>{
  const d=new Date(t), year=d.getFullYear()===new Date(now).getFullYear()?'':' '+d.getFullYear()
  return MONTHS[d.getMonth()].slice(0,3)+' '+d.getDate()+year
}

// `files` need a `modified` (ISO text or epoch ms). A floor holds `cap` at most, and one under `least` joins the next older.
export function floors(files,now,{cap=24,least=6}={}){
  const today=midnight(now), here=new Date(now)
  const buckets=new Map()
  const put=(key,rank,label,f,t)=>{
    if(!buckets.has(key)) buckets.set(key,{rank,label,files:[]})
    buckets.get(key).files.push({f,t})
  }
  for(const f of files){
    const t=stamp(f)
    if(t===null){put('undated',1e9,'Undated',f,null);continue}
    const d=new Date(t), days=Math.floor((today-midnight(t))/DAY)
    if(days<=0) put('today',0,'Today',f,t)
    else if(days<7) put('week',1,'This week',f,t)
    else if(d.getFullYear()===here.getFullYear()&&d.getMonth()===here.getMonth()) put('month',2,'This month',f,t)
    else put('m'+d.getFullYear()+'-'+d.getMonth(),3+(here.getFullYear()-d.getFullYear())*12+here.getMonth()-d.getMonth(),
      MONTHS[d.getMonth()]+(d.getFullYear()===here.getFullYear()?'':' '+d.getFullYear()),f,t)
  }
  const ordered=[...buckets.values()].sort((a,b)=>a.rank-b.rank)
  const split=[]
  for(const b of ordered){
    b.files.sort((a,c)=>(c.t??0)-(a.t??0))
    if(b.files.length<=cap){split.push({label:b.label,items:b.files.map(x=>x.f)});continue}
    const days=[]
    for(const x of b.files){
      const key=x.t===null?'':midnight(x.t), last=days.at(-1)
      if(last?.key===key) last.files.push(x)
      else days.push({key,label:x.t===null?b.label:short(x.t,now),files:[x]})
    }
    for(const day of days){
      const parts=Math.ceil(day.files.length/cap), size=Math.ceil(day.files.length/parts)
      for(let p=0;p<parts;p++) split.push({label:parts>1?day.label+' · '+(p+1):day.label,items:day.files.slice(p*size,(p+1)*size).map(x=>x.f)})
    }
  }
  const out=[]
  let carry=[]
  split.forEach((fl,i)=>{
    const items=[...carry,...fl.items]
    if(items.length<least&&i<split.length-1){carry=items;return}
    carry=[]
    out.push({label:fl.label,items})
  })
  return out
}
