// Closing: one project, or all of TAKAMA. Nothing here deletes a file or a conversation.
import {api,el,btn,grow,label,modal,row,sheet,toast,fail} from './surface.js'
import {working} from './crew-model.js'

const names=list=>list.length<3?list.join(' and '):list.slice(0,-1).join(', ')+' and '+list.at(-1)

// What closing means for this project, in a few sentences.
export function closingSays(state,id){
  const team=state.agents.filter(a=>a.world===id&&!a.retired&&a.state!=='stopped'), busy=team.filter(working)
  const inside=state.worlds.filter(w=>w.parent===id&&w.id!==id)
  return [busy.length?names(busy.map(a=>a.name))+(busy.length===1?' is':' are')+' working and will stop now.':'',
    team.length?
      (team.length===1?'Its agent leaves':'Its '+team.length+' agents leave')+' and '+(team.length===1?'keeps its handoff.':'keep their handoffs.'):'',
    inside.length?names(inside.map(w=>w.name))+(inside.length===1?' stays open on its own.':' stay open on their own.'):'',
    'The folder and the conversations stay. Open project brings it back.'].filter(Boolean)
}

export function closeProject(scope,id,then=()=>{}){
  const world=scope.state.worlds.find(w=>w.id===id)
  if(!world)return
  const box=modal('Close '+world.name+'?','closing')
  const shut=btn('Close project',async()=>{
    shut.disabled=true
    try{
      const {state}=await api.closeWorld(id)
      sheet.close()
      document.activeElement?.blur()
      const now=state||await api.state()
      scope.refresh(now)
      await scope.redraw?.(now)
      await then()
      toast(world.name+' is closed. Open project brings it back.')
    }catch(e){shut.disabled=false;fail(e)}
  },null,'pill primary')
  box.append(...closingSays(scope.state,id).map(t=>el('p','',t)),row(grow(),btn('Keep it open',()=>sheet.close()),shut))
}

export function closeTakama(scope,{before,after}){
  const box=modal('Close TAKAMA Aki?','closing'), busy=scope.state?.agents.filter(working)||[]
  const end=async stop=>{
    for(const b of box.querySelectorAll('button'))b.disabled=true
    try{
      await before()
      const {result}=await api.close(stop)
      after()
      sheet.close()
      closed(result?.failed||[])
    }catch(e){for(const b of box.querySelectorAll('button'))b.disabled=false;fail(e)}
  }
  box.append(el('p','',busy.length?names(busy.map(a=>a.name))+(busy.length===1?' is':' are')+' working now.':'Nobody is working now.'),
    label('Close leaves running agent sessions open. Stop agents and close ends them first.'),
    row(grow(),btn('Stop agents and close',()=>end(true)),btn('Close TAKAMA',()=>end(false),null,'pill primary')))
}

// The last screen. A page cannot close a window it did not open, so the launcher does (close_window.js).
function closed(failed){
  const end=el('div','closed'), words=el('div','')
  words.append(el('h1','','TAKAMA Aki is closed'),
    el('p','',failed.length?'Could not stop '+names(failed.map(f=>f.name))+'.':'You can close this window. Open Aki from its launcher.'))
  end.setAttribute('role','status')
  end.append(words)
  document.body.append(end)
  document.title='TAKAMA Aki · closed'
  window.close()
}
