// How much of a brand's plan is left, from what the host reports. No page needed, so the tests run it alone.

const WINDOWS=[['five_hour','5-hour limit'],['seven_day','This week']]
export const LOW=10       // percent left; from here it shows as a warning
const WEEK_LOW=20         // percent left of the week; from here it counts more than the 5-hour limit

// The plan's limits as [{key, name, left, resets}], `left` in percent and `resets` in milliseconds or null. A limit past its reset is left out.
export function limits(reading,now=Date.now()){
  const each=[...WINDOWS.map(([key,name])=>[key,name,reading?.[key]]),
    ...(reading?.models||[]).map(m=>['model','This week, '+m.name+' only',m])]
  return each.flatMap(([key,name,w])=>{
    const resets=Number.isFinite(w?.resets_at)?w.resets_at*1000:null
    if(!Number.isFinite(w?.used)||resets&&resets<=now)return []
    const left=Math.max(0,Math.min(100,100-w.used))
    return [{key,name,left:left>0?Math.max(1,Math.round(left)):0,resets,...(key==='model'?{model:w.name}:{})}]
  })
}
// The limits that count for an agent: all of the plan's, and a single model's only when it runs on that model.
export const forModel=(all,model)=>all.filter(l=>!l.model||String(model||'').toLowerCase().includes(l.model.toLowerCase()))
// The one limit to show where there is room for one: the 5-hour limit, or the week once little of it is left. Null when none is reported.
export function toShow(all){
  const now=all.find(l=>l.key==='five_hour'), week=all.filter(l=>l!==now).sort((a,b)=>a.left-b.left)[0]
  return week&&(!now||week.left<=WEEK_LOW&&week.left<now.left)?week:now||null
}
// "88% left · resets 11:10 PM", or "15% left this week · resets Saturday, 9:00 AM".
export const inWords=(limit,when)=>limit.left+'% left'+(limit.model?' of '+limit.model:'')+(limit.key==='five_hour'?'':' this week')+(limit.resets?' · resets '+lower(when(limit.resets)):'')
// Each limit in a sentence, for a tooltip.
export const inFull=(all,when)=>all.map(l=>l.name+': '+l.left+'% left'+(l.resets?', resets '+lower(when(l.resets)):'')).join('. ')
// When a limit starts over: "Resets in 2 h 24 min (tomorrow, 12:00 AM)." within a day, "Resets Sunday, 12:00 AM." later.
export function resetWords(limit,when,now=Date.now()){
  if(!limit.resets)return 'Reset time not reported.'
  const minutes=Math.max(1,Math.round((limit.resets-now)/6e4)), hours=Math.floor(minutes/60), at=lower(when(limit.resets))
  return minutes<1440?'Resets in '+(hours?hours+' h ':'')+minutes%60+' min ('+at+').':'Resets '+at+'.'
}
const lower=text=>text.replace(/^(Tomorrow|Yesterday)/,w=>w.toLowerCase())
