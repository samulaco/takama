// A diagram's data: its items and what each is, the order they are read in, and a Mermaid flowchart read into the same form.

// What an item can be, and how the page says it. The kind gives an item its shape and color.
export const KINDS={start:'Start',step:'',choice:'A choice',result:'Result',needs:'Needs you'}

// An item is words, or {title, line, kind}. In a diagram that names no kinds, the items nothing leads to are its start.
export function itemsOf(items,links){
  const plain=items.every(i=>typeof i==='string'), into=new Set(links.map(l=>l.to))
  return items.map((item,i)=>typeof item==='string'?{title:item,line:'',kind:plain&&!into.has(i)?'start':'step'}:
    {title:item.title||'',line:item.line||'',kind:item.kind in KINDS?item.kind:'step'})
}
export const titleOf=item=>typeof item==='string'?item:item.title
// Words in lines of at most `wide` characters; past `most` lines it ends in an ellipsis.
export function wrapWords(text,wide,most=6){
  const lines=['']
  for(const word of String(text).split(/\s+/).filter(Boolean)){
    const parts=word.length>wide?word.match(new RegExp('.{1,'+wide+'}','g')):[word]
    for(const part of parts){
      const last=lines[lines.length-1]
      if(last&&(last+' '+part).length>wide) lines.push(part)
      else lines[lines.length-1]=last?last+' '+part:part
    }
  }
  return lines.length>most?[...lines.slice(0,most-1),lines[most-1].slice(0,wide-1)+'…']:lines
}
// The step each item is on: one past the furthest item that leads to it. Links that loop back don't count.
export function steps(count,links){
  const out=Array(count).fill(0), next=Array.from({length:count},()=>[]), state=Array(count).fill(0), back=new Set()
  links.forEach((l,i)=>next[l.from].push([l.to,i]))
  const seek=n=>{
    state[n]=1
    for(const [to,i] of next[n]){if(state[to]===1) back.add(i);else if(!state[to]) seek(to)}
    state[n]=2
  }
  for(let n=0;n<count;n++) if(!state[n]) seek(n)
  for(let round=0;round<count;round++) for(const [i,l] of links.entries()) if(!back.has(i)) out[l.to]=Math.max(out[l.to],out[l.from]+1)
  return out
}

// -- Mermaid --------------------------------------------------------------------------------------

const MOST=24   // items; a larger one stays text
// The brackets around an item's words, longest first, and the kind each gives. `end` is a start or a result, by its links.
const SHAPES=[['([','])','end'],['((','))','end'],['[[',']]','result'],['{{','}}','needs'],['[(',')]','step'],['[/','/]','step'],
  ['{','}','choice'],['[',']','step'],['(',')','step']]
const ID=/^[\p{L}\p{N}_]+(?:[-.][\p{L}\p{N}_]+)*/u
const ARROW=/^\s*(?:--\s*([^-=>|\s][^|>]*?)\s*--+(>)?|==\s*([^-=>|\s][^|>]*?)\s*==+(>)?|-\.\s*([^-.>|\s][^|>]*?)\s*\.-+(>)?|(?:--+|==+|-\.+-)(>)?)(?:\s*\|([^|]*)\|)?\s*/
const clean=text=>text.trim().replace(/^"([^]*)"$/,'$1').replace(/#quot;/g,'"').replace(/\*\*|`/g,'').trim()

// A flowchart as {items, links}, or null when it holds something this can't draw whole.
export function fromMermaid(code){
  const lines=code.split(/[\n;]/).map(l=>l.replace(/%%.*/,'').trim()).filter(Boolean)
  if(!/^(graph|flowchart)(\s+(TD|TB|LR|RL|BT))?$/i.test(lines.shift()||'')) return null
  const items=[], links=[], known=new Map()
  let rest=''
  const skip=n=>{rest=rest.slice(n)}
  // One item: its id, and its words when they are given here.
  function item(){
    const id=ID.exec(rest)?.[0]
    if(!id) return -1
    skip(id.length)
    if(!known.has(id)){known.set(id,items.length);items.push({title:id,line:'',kind:'step'})}
    const at=known.get(id), shape=SHAPES.find(([open])=>rest.startsWith(open))
    if(shape){
      const [open,close,kind]=shape, quoted=/^\s*"[^"]*"\s*/.exec(rest.slice(open.length))
      const end=rest.indexOf(close,open.length+(quoted?.[0].length||0))
      if(end<0) return -1
      const [title,...more]=clean(rest.slice(open.length,end)).split(/<br\s*\/?>|\\n/i).map(t=>t.trim()).filter(Boolean)
      if(!title||/<\w/.test(title)) return -1
      items[at]={title,line:more.join(' '),kind}
      skip(end+close.length)
    }
    skip(/^(:::[\w-]+)?\s*/.exec(rest)[0].length)
    return at
  }
  // Items joined by &, or null.
  function several(){
    const out=[]
    for(;;){
      const at=item()
      if(at<0) return null
      out.push(at)
      if(rest[0]!=='&') return out
      skip(/^&\s*/.exec(rest)[0].length)
    }
  }
  for(const line of lines){
    if(/^(classDef|class|style|linkStyle|click|direction)\s/.test(line)) continue
    rest=line
    let from=several()
    if(!from) return null
    while(rest){
      const way=ARROW.exec(rest)
      if(!way) return null
      skip(way[0].length)
      const to=several()
      if(!to) return null
      const text=clean(way[1]||way[3]||way[5]||way[8]||''), open=!(way[2]||way[4]||way[6]||way[7])
      for(const a of from) for(const b of to) if(a!==b) links.push({from:a,to:b,...(text&&{text}),...(open&&{open})})
      from=to
    }
  }
  if(items.length<2||items.length>MOST||!links.length) return null
  const into=new Set(links.map(l=>l.to)), out=new Set(links.map(l=>l.from))
  items.forEach((i,at)=>{if(i.kind==='end') i.kind=!at||!into.has(at)?'start':!out.has(at)?'result':'step'})
  return {items,links}
}
