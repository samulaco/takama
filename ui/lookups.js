// Whether a lead or a worker may look things up online, and what it asked.
// Its questions go through a helper that sees no files.
import {api,el,fail,when} from './surface.js'

// The switch and the questions, hidden until the host answers.
export function online(agent){
  const box=el('section','pace'), toggle=el('button','switch')
  box.hidden=true
  toggle.type='button'
  toggle.setAttribute('role','switch')
  toggle.append(el('span','','May look things up online'),el('i',''))
  toggle.title='A helper that sees none of your files searches for it. Project names never leave with a question.'
  let view={on:true,asked:[]}
  const asked=el('div','stack')
  function draw(){
    toggle.setAttribute('aria-checked',String(view.on))
    asked.replaceChildren(...view.asked.slice(0,8).map(a=>{
      const one=el('details','looked-up')
      one.append(el('summary','',a.question),el('small','',when(new Date(a.at*1000).toISOString())),el('p','',a.found))
      for(const address of a.sources||[]){
        if(!/^https?:\/\//.test(address))continue
        const link=el('a','',address.replace(/^https?:\/\/(www\.)?/,'').slice(0,80))
        Object.assign(link,{href:address,target:'_blank',rel:'noopener noreferrer'})
        one.append(link)
      }
      return one
    }))
  }
  const ask=body=>api.explore({lookups:{agent:agent.id,...body}}).then(v=>{view=v;box.hidden=false;draw()})
  toggle.onclick=()=>ask({on:!view.on}).catch(fail)
  box.append(toggle,asked)
  ask({}).catch(()=>{})
  return box
}
