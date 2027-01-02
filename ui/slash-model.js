// What a message that starts with a slash asks for. No page needed, so the tests run it alone.

// The words after the slash while they may still name something in the list, or null.
export function typedAfterSlash(text){
  const found=/^\/([^\n/]{0,40})$/.exec(text)
  return found?found[1].trim().toLowerCase():null
}
// The items those words can mean: names that start with them first, then names with such a word, then `also`, the other words for an item.
export function fitting(items,words){
  if(!words)return items
  const plain=words.replace(/[-_]/g,' ')
  const rank=({name,also=''})=>{
    const n=name.toLowerCase()
    return n.startsWith(plain)?0:n.split(' ').some(w=>w.startsWith(plain))?1:also.split(' ').some(w=>w&&w.startsWith(plain))?2:9
  }
  return items.map((item,at)=>({item,at,r:rank(item)})).filter(x=>x.r<9).sort((a,b)=>Boolean(a.item.skill)-Boolean(b.item.skill)||a.r-b.r||a.at-b.at).map(x=>x.item)
}
