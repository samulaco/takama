// Puts a project's pictures and video in order: the film or study each belongs to, and the floor it hangs on.
import {floors as byAge} from './floors.js'

// Folders that say how something was kept, not what it is.
const PLAIN=/^(wip|final|finals|archive|output|outputs|exports?|media|images?|videos?|visual production|takes|exploration|references?|input)$/i
// Frames made to check a render. They hang after everything else.
const CHECKS=/(^|[-_ ])(qa|thumbs?|thumbnails)([-_ ]|$)|^plan-assets$/i
const DATED=/^\d{4}-\d{2}-\d{2}\s*[-–—·]?\s*/
const DULL=new Set('the a an and of to in on at by for with before after shot take clip video final edit cut picture frame scene test draft render export new old version ending opening'.split(' '))

const parts=(path,root)=>{const p=path.startsWith(root+'/')?path.slice(root.length+1):path;return p.split('/').slice(0,-1)}
export const checking=(path,root)=>parts(path,root).some(p=>CHECKS.test(p))
export const LOOSE='.'
// The first folder that names something: "WIP/2026-12-01 - Night Ferry/Edit Tests" belongs to "Night Ferry".
export const folderOf=(path,root)=>parts(path,root).find(p=>!PLAIN.test(p.replace(DATED,'')||p)&&!CHECKS.test(p))||LOOSE

const title=s=>s.replace(/(^|\s)\S/g,c=>c.toUpperCase())
// The name most of a folder's videos share, like "No Signal" for "no-signal-v13.mp4".
function spoken(files){
  const seen=new Map(), videos=files.filter(f=>/\.(mp4|mov|webm|m4v)$/i.test(f.path))
  for(const f of videos){
    const words=f.path.split('/').pop().replace(/\.\w+$/,'').toLowerCase().replace(DATED,'').split(/[-_\s]+/)
    if(words.length<3||!words.slice(0,2).every(w=>/^[a-zà-ÿ']{2,}$/.test(w))||words.slice(0,2).some(w=>DULL.has(w)))continue
    const said=words[0]+' '+words[1]
    seen.set(said,(seen.get(said)||0)+1)
  }
  const [best,n]=[...seen].sort((a,b)=>b[1]-a[1])[0]||[]
  return n>=5&&n>=videos.length*.4?title(best):''
}

// [{key, label, folder, count, at}], the one touched last first, or none when there are fewer than two.
export function groups(files,root){
  const by=new Map()
  for(const f of files){
    const key=folderOf(f.path,root)
    if(!by.has(key))by.set(key,[])
    by.get(key).push(f)
  }
  if(by.size<2)return []
  const time=f=>typeof f.modified==='number'?f.modified:Date.parse(f.modified)||0
  return [...by].map(([key,list])=>({key,label:key===LOOSE?'Loose files':spoken(list)||key.replace(DATED,''),
    folder:key===LOOSE?'':key.replace(DATED,''),count:list.length,at:Math.max(...list.map(time))}))
    .sort((a,b)=>(a.key===LOOSE)-(b.key===LOOSE)||b.at-a.at)
}

export const ORDERS=[['newest','Newest'],['oldest','Oldest'],['type','Type']]
// Files as labelled floors in the chosen order, `cap` at most on each, and check frames last.
export function arrange(files,order,now,{root='',cap=24,kind}={}){
  const made=[], checks=[]
  for(const f of files)(checking(f.path,root)?checks:made).push(f)
  const split=(list,label)=>{
    const n=Math.ceil(list.length/cap), size=Math.ceil(list.length/n)
    return Array.from({length:n||0},(_,i)=>({label:n>1?label+' · '+(i+1):label,items:list.slice(i*size,(i+1)*size)}))
  }
  const newest=list=>byAge(list,now,{cap,least:1}).flatMap(f=>f.items)
  let out
  if(order==='type'){
    const names={video:'Video',image:'Pictures'}
    out=['video','image'].flatMap(k=>split(newest(made.filter(f=>kind(f.path)===k)),names[k]))
  }else{
    out=byAge(made,now,{cap})
    if(order==='oldest'){
      const dated=out.filter(f=>!f.label.startsWith('Undated')), rest=out.filter(f=>f.label.startsWith('Undated'))
      out=[...dated.reverse().map(f=>({...f,items:[...f.items].reverse()})),...rest]
    }
  }
  return [...out,...split(newest(checks),'Check frames')]
}
