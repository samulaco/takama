// The tools a selected document adds to the canvas bar.
// Light and mirror change only how it looks here; editing makes a new version beside the original.
import {el,row,grow,btn} from './surface.js'
import {openFile,kindOf} from './files.js'

// [setting, label, lowest, highest, normal]
const LIGHT=[['brightness','Light',.2,2,1],['contrast','Contrast',.3,2,1],['saturation','Color',0,2.5,1],['warmth','Warmth',-1,1,0],['blur','Blur',0,20,0]]
const EDITS=[[/\.(png|jpe?g|webp)$/i,'Brush, mask and select'],[/\.pdf$/i,'Write, highlight and draw on it'],[/\.(docx|md|markdown|txt)$/i,'Edit the words']]

export function docTools(bar,node,button,{board,place}){
  if(node.kind!=='file') return
  const kind=kindOf(node.path), seen=['image','video'].includes(kind)
  const live=()=>board().getNodes().find(n=>n.id===node.id)
  const show=(change,done)=>{
    const look={...live()?.look,...change}
    for(const [prop,,,,normal] of [...LIGHT,['flip',,,,0]]) if(look[prop]===normal) delete look[prop]
    board().tune(node.id,{[node.id]:{look:Object.keys(look).length?look:undefined}},done)
  }
  const edit=EDITS.find(([ext])=>ext.test(node.path))
  if(edit) button(bar,'brush',edit[1],()=>openFile(node.path,{place,edit:true}),'Edit')
  if(!seen) return
  button(bar,'mirror','Mirror',()=>show({flip:live()?.look?.flip?0:1},true))
  const toggle=button(bar,'light','Light and color',()=>{
    sheet.hidden=!sheet.hidden
    // beside the picture
    const item=document.querySelector(`.tb-item[data-id="${node.id}"]`)?.getBoundingClientRect(), from=bar.getBoundingClientRect()
    if(!item||sheet.hidden) return toggle.setAttribute('aria-expanded',String(!sheet.hidden))
    const right=item.right+14+sheet.offsetWidth<innerWidth-12, left=item.left-14-sheet.offsetWidth>12
    sheet.style.left=(right?item.right+14:left?item.left-14-sheet.offsetWidth:Math.max(12,Math.min(innerWidth-sheet.offsetWidth-12,from.left)))-from.left+'px'
    sheet.style.top=(right||left?Math.max(120,Math.min(innerHeight-sheet.offsetHeight-90,item.top)):from.bottom+6)-from.top+'px'
    toggle.setAttribute('aria-expanded',String(!sheet.hidden))
  })
  toggle.setAttribute('aria-expanded','false')
  const sheet=el('div','tb-glass tb-light')
  sheet.hidden=true
  const tracks=LIGHT.map(([prop,name,min,max,normal])=>{
    const track=el('input','range')
    Object.assign(track,{type:'range',min,max,step:.01})
    track.setAttribute('aria-label',name)
    const paint=()=>track.style.setProperty('--at',(track.value-min)/(max-min)*100+'%')
    const set=done=>{paint();show({[prop]:+track.value},done)}
    track.oninput=()=>set(false)
    track.onchange=()=>set(true)
    track.ondblclick=()=>{track.value=normal;set(true)}
    const read=()=>{track.value=live()?.look?.[prop]??normal;paint()}
    read()
    const line=row(el('span','',name),track)
    sheet.append(line)
    return read
  })
  sheet.append(row(btn('Reset',()=>{
    show(Object.fromEntries(LIGHT.map(([prop,,,,normal])=>[prop,normal])),true)
    tracks.forEach(read=>read())
  }),grow(),el('span','muted','The file stays as it is')))
  bar.append(sheet)
}
