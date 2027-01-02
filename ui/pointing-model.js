// Finds the words in a message that name something.
// In quotes any name counts; without them, only a file's name or one of two words or more.
const KINDS=new Set(['arrow','stroke','chat','callout','study'])
export function nameOf(n){
  if(KINDS.has(n.kind))return ''
  const words=String(n.title||(n.path?n.path.split('/').pop():String(n.text||'').trim().split('\n')[0])).trim().replace(/[.:]$/,'')
  return words.length>=3&&words.length<=60?words:''
}
const bare=name=>name.length>=8&&/\S\s+\S/.test(name)||/\.\w{2,5}$/.test(name)
const word=/[\p{L}\p{N}]/u
export function findNames(text,things){
  const low=text.toLowerCase(), out=[], free=(a,b)=>out.every(f=>b<=f.start||a>=f.end)
  if(low.length!==text.length)return out
  for(const thing of [...things].sort((a,b)=>b.name.length-a.name.length)){
    const name=thing.name.toLowerCase()
    for(let at=low.indexOf(name);at>=0;at=low.indexOf(name,at+name.length)){
      const end=at+name.length, before=text[at-1]||'', after=text[end]||''
      const quoted=/["“‘'«]/.test(before)&&/["”’'».,:]/.test(after)
      if(!quoted&&(thing.quotedOnly||!bare(name)||word.test(before)||word.test(after))||!free(at,end))continue
      out.push({start:at,end,thing})
    }
  }
  return out.sort((a,b)=>a.start-b.start)
}
