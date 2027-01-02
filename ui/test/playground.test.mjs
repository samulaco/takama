// Tests of the Playground, ui/playground.js, on a made-up page.
import test from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'

const source=(await readFile(new URL('../playground.js',import.meta.url),'utf8')).replace(/^import .*$/gm,'')

class Node {
  constructor(tag,className='',textContent=''){
    Object.assign(this,{tag,className,textContent,children:[],dataset:{},value:'',isConnected:true})
  }
  append(...nodes){this.children.push(...nodes)}
  replaceChildren(...nodes){this.children=nodes}
  setAttribute(name,value){this[name]=value}
  find(predicate){
    if(predicate(this)) return this
    return this.children.map(child=>child.find(predicate)).find(Boolean)
  }
}

let instance=0
async function fixture(){
  const dom=new Node('div'), requests=[]
  const state={on:false,busy:null,why:null,used:320,limit:25000,day:'2026-12-14',seed:'',
    hermes:{service:'DeepSeek',model:'deepseek-flash',key_name:'DEEPSEEK_API_KEY',profile:'aki-explorer'},
    balance:{currency:'USD',total:20.79,granted:7.9,topped_up:12.89,available:true},agents:[
    {id:'hermes',name:'Hermes',ready:true,today:1,question:'How can a fold feel lighter?',next:'Compare two silhouettes',steps:[
      {note:'One fold',at:'2026-12-14T08:00:00Z'},
      {note:'Add a second fold',reply:'That negative space carries the rhythm.',at:'2026-12-14T09:00:00Z'}
    ]},
    {id:'codex',name:'Codex',ready:true,today:2,question:'What makes a pause legible?',steps:[]}
  ]}
  let time=0
  const api={explore:async payload=>{
    requests.push(payload)
    if('on' in payload) state.on=payload.on
    if('seed' in payload) state.seed=payload.seed
    if(payload.run){state.busy=payload.run;state.used+=900}
    return structuredClone(state)
  }}
  const document={activeElement:null}
  globalThis.playgroundFixture={Node,api,document,performance:{now:()=>time}}
  const helpers=`
const {Node,api,document,performance}=globalThis.playgroundFixture;
const el=(...args)=>new Node(...args),when=value=>value||'';
const studyScene=()=>({show(){},destroy(){}});
const input=(placeholder,tag)=>Object.assign(el(tag,'field'),{placeholder});
const btn=(title,onclick)=>Object.assign(el('button','',title),{onclick});
`
  const module=await import('data:text/javascript,'+encodeURIComponent(helpers+source+'\n// '+instance++))
  const controller=module.playground(dom,{scope:{current:()=>true}})
  await new Promise(resolve=>setImmediate(resolve))
  return {controller,dom,requests,state,api,document,advance(ms){time+=ms}}
}
const byClass=(root,cls)=>root.find(node=>node.className.split(' ').includes(cls))
const byAttribute=(root,k,v)=>root.find(node=>node[k]===v)
const idleSwitch=root=>root.find(node=>node.role==='switch'&&node.children[0]?.textContent==='Explore while idle')

test('opens on the latest study and scrubs back through the real revisions',async()=>{
  const f=await fixture()
  assert.deepEqual(f.requests,[{playground:true}])
  const stage=byClass(f.dom,'playground-stage')
  const caption=byClass(f.dom,'playground-caption')
  const version=byAttribute(f.dom,'aria-label','Study revision')
  assert.equal(f.dom.find(node=>node.tag==='h1').textContent,'How can a fold feel lighter?')
  assert.equal(byClass(stage,'playground-empty').textContent,'Add a second fold')
  assert(caption.find(node=>node.textContent==='Reply to Codex'))
  assert.equal(byClass(f.dom,'playground-usage').textContent,'320 shared tokens today · pauses at 25,000')
  assert.match(byClass(f.dom,'playground-wallet').textContent,/DeepSeek API balance: .*20\.79 left/)
  version.value=0
  version.oninput()
  assert.equal(byClass(stage,'playground-empty').textContent,'One fold')
  f.state.agents[0].steps.push({at:'2026-12-14T10:00:00Z',note:'Try an extra fold'})
  f.advance(14000)
  await f.controller.refresh()
  assert.equal(byClass(stage,'playground-empty').textContent,'One fold')
  version.value=2
  version.oninput()
  assert.equal(byClass(stage,'playground-empty').textContent,'Try an extra fold')
})

test('owner enables idle runs or explicitly runs a ready explorer, with no request at a seat cap',async()=>{
  const f=await fixture()
  const toggle=idleSwitch(f.dom)
  await toggle.onclick()
  assert.equal(toggle['aria-checked'],'true')
  assert.deepEqual(f.requests.at(-1),{playground:true,on:true})
  const codex=byAttribute(f.dom,'aria-label','Explore now with Codex')
  assert.equal(codex['aria-disabled'],'true')
  await codex.onclick()
  assert.equal(f.requests.length,2)
  const hermes=byAttribute(f.dom,'aria-label','Explore now with Hermes')
  await hermes.onclick()
  assert.deepEqual(f.requests.at(-1),{playground:true,run:'hermes'})
  assert.equal(hermes['aria-disabled'],'true')
  assert.match(byAttribute(f.dom,'role','status').textContent,/Hermes is exploring/)
})

test('refresh is throttled and retains focus, open history and unsaved inspiration',async()=>{
  const f=await fixture()
  await f.controller.refresh()
  assert.equal(f.requests.length,1)
  const seed=f.dom.find(node=>node.tag==='textarea')
  const history=byClass(f.dom,'playground-settings')
  history.open=true
  seed.value='  Ribbon folds  '
  seed.oninput()
  f.document.activeElement=seed
  f.state.used=500
  f.state.seed='An older idea'
  f.advance(14000)
  await f.controller.refresh()
  assert.equal(f.requests.length,2)
  assert.equal(byClass(f.dom,'playground-usage').textContent,'500 shared tokens today · pauses at 25,000')
  assert.equal(f.document.activeElement,seed)
  assert.equal(seed.value,'  Ribbon folds  ')
  assert.equal(seed.maxLength,300)
  assert.equal(byClass(f.dom,'playground-settings'),history)
  assert(history.open)
  await byAttribute(f.dom,'textContent','Save inspiration').onclick()
  assert.deepEqual(f.requests.at(-1),{playground:true,seed:'Ribbon folds'})
  assert.equal(seed.value,'Ribbon folds')
})

test('late poll cannot overwrite an owner action or update a destroyed panel',async()=>{
  const f=await fixture()
  const normal=f.api.explore
  let resolve
  f.api.explore=payload=>'on' in payload?normal(payload):new Promise(r=>{resolve=r})
  const toggle=idleSwitch(f.dom)
  f.advance(14000)
  const stale=f.controller.refresh()
  await toggle.onclick()
  resolve({...f.state,on:false})
  await stale
  assert.equal(toggle['aria-checked'],'true')
  f.advance(14000)
  const afterDestroy=f.controller.refresh()
  f.controller.destroy()
  resolve({...f.state,on:false})
  await afterDestroy
  assert.equal(toggle['aria-checked'],'true')
})

test('Hermes sign-in instructions are scoped to the Playground profile',async()=>{
  const f=await fixture()
  f.state.agents[0].ready=false
  f.state.agents[0].why='Sign in to your subscription'
  f.advance(14000)
  await f.controller.refresh()
  const hermes=f.dom.find(node=>node.dataset.explorer==='hermes')
  const codex=f.dom.find(node=>node.dataset.explorer==='codex')
  assert.equal(byClass(hermes,'playground-sign-in').hidden,false)
  assert.equal(byClass(codex,'playground-sign-in').hidden,true)
  assert.match(byClass(hermes,'playground-sign-in').textContent,/DEEPSEEK_API_KEY/)
})
