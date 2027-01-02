// The owner's notes without a page: where each stands, how a list is divided, and the place a press or a passage gives.
const AROUND=32, QUOTE=500, WORDS=90   // characters: beside a quote, in it, and shown of it

export const boardPath=key=>'board:'+key

// -- where a note stands --------------------------------------------------------------------------
export function stateOf(note){
  if(note.sent==null) return 'draft'
  if(note.status==='resolved') return 'done'
  const last=note.replies?.at(-1)
  return last&&last.from!=='robin'?'answered':'sent'
}
export function says(note){
  const state=stateOf(note)
  if(state==='answered') return note.replies.at(-1).name+' answered'
  if(state==='sent') return 'Waiting for '+((note.to_names||[]).join(' and ')||'the project')
  return state==='draft'?'Not sent yet':'Done'
}
// A project's notes as [title, notes], what the owner acts on first.
export function sections(notes){
  const of=state=>notes.filter(n=>stateOf(n)===state)
  return [['Answered',of('answered')],['Not sent yet',of('draft')],['Waiting',of('sent')],['Done',of('done').reverse()]].filter(([,list])=>list.length)
}
export const drafts=notes=>notes.filter(n=>stateOf(n)==='draft')
export const sendWords=n=>'Send '+(n===1?'the note':n+' notes')
// What a note is on, in a few words, or '' for the whole file.
export function on(note){
  const {quote,words,name}=note.anchor||{}, text=(quote||words||name||'').replace(/\s+/g,' ').trim()
  return text.length>WORDS?text.slice(0,WORDS).trim()+'…':text
}

// -- places ---------------------------------------------------------------------------------------
const share=(v,size)=>Math.max(0,Math.min(1,v/size))
// The part of a frame a picture fills when it is shown whole.
export function contained(w,h,pictureW,pictureH){
  if(!(pictureW>0&&pictureH>0)) return {x:0,y:0,w,h}
  const scale=Math.min(w/pictureW,h/pictureH), wide=pictureW*scale, high=pictureH*scale
  return {x:(w-wide)/2,y:(h-high)/2,w:wide,h:high}
}
// A press on a picture is a pin; a drag is a box. Null when the press missed the picture.
export function onPicture(r,from,to){
  if(from.x<r.x||from.y<r.y||from.x>r.x+r.w||from.y>r.y+r.h) return null
  const x=share(from.x-r.x,r.w), y=share(from.y-r.y,r.h)
  if(!to||Math.hypot(to.x-from.x,to.y-from.y)<8) return {kind:'pin',x,y}
  const x2=share(to.x-r.x,r.w), y2=share(to.y-r.y,r.h)
  return {kind:'region',x:Math.min(x,x2),y:Math.min(y,y2),w:Math.max(.005,Math.abs(x-x2)),h:Math.max(.005,Math.abs(y-y2))}
}
// Where a note on a picture is, in the frame's pixels.
export function onFrame(r,{x,y,w,h}){
  return {x:r.x+x*r.w,y:r.y+y*r.h,...(w?{w:w*r.w,h:h*r.h}:{})}
}
export function passage(text,start,end){
  const quote=text.slice(start,end).slice(0,QUOTE)
  return {kind:'text',quote,prefix:text.slice(Math.max(0,start-AROUND),start),suffix:text.slice(start+quote.length,start+quote.length+AROUND),position:start}
}
// Where a passage is in a text: the host's place for it, or the first one with the same words around it.
export function find(text,{quote,prefix=''},range){
  if(range&&text.slice(...range)===quote) return range
  const near=text.indexOf(prefix+quote), at=near<0?text.indexOf(quote):near+prefix.length
  return at<0?null:[at,at+quote.length]
}
