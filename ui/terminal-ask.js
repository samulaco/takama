// The notice that an agent's terminal waits for the owner's choice. It shows on every place of the page, also over an open window.
import {el,btn,row,label,grow,sheet} from './surface.js'
import {terminals,terminalOpen} from './terminals.js'
import {markOf,nextAsk} from './waiting-model.js'

const later=new Set()
let notice=null, shown=''
// Takes each fresh state. The notice goes away once the question is answered, and "Later" leaves it under Waiting for you.
export function terminalAsks(state){
  const queue=sheet.open&&sheet.classList.contains('waiting')
  const need=queue?null:nextAsk(state.needs,later,terminalOpen())
  if(!need){notice?.remove();notice=null;shown='';return}
  // Only what is inside an open window can be pressed.
  const place=sheet.open?sheet:document.body, mark=markOf(need)
  if(shown===mark&&notice?.parentNode===place)return
  notice?.remove()
  shown=mark
  notice=el('section','glass terminal-ask')
  notice.setAttribute('role','status')
  notice.popover='manual'
  notice.append(el('h3','',need.title),el('p','',need.asked))
  if(need.options.length)notice.append(label(need.options.join(' · ')))
  notice.append(row(grow(),btn('Later',()=>{later.add(mark);terminalAsks(state)},null,'pill plain'),
    btn('Open terminal',()=>{notice?.remove();notice=null;shown='';return terminals(need.agent)},'panel','pill primary')))
  place.append(notice)
  notice.showPopover()
}
