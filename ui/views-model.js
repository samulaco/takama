// Which of an agent's lines to show, and which of them someone still sees differently.
export const held=(views,agent)=>views.filter(v=>v.state==='held'&&(!agent||v.agent===agent))
export const openPoints=v=>(v.differ||[]).filter(d=>!d.answer)
// The line that says most about someone now: one that is being argued over, then the newest.
export const foremost=(views,agent)=>held(views,agent).sort((a,b)=>openPoints(b).length-openPoints(a).length||(a.at<b.at?1:-1))[0]||null
