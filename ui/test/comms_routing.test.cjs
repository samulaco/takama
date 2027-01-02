// Tests of where a message goes in ui/chat.js when a project has no lead yet.
const {test}=require('node:test')
const assert=require('node:assert/strict')
const fs=require('node:fs')
const vm=require('node:vm')

function setup(thread='project'){
  const calls=[], element=(tag,cls='',textContent='')=>({
    tag,cls,textContent,value:'',style:{},dataset:{},children:[],classList:{add(){}},get childElementCount(){return this.children.length},
    append(...children){this.children.push(...children)},replaceChildren(...children){this.children=children},
    setAttribute(){},addEventListener(){},querySelector(){return null},focus(){},
  })
  const button=(title,fn)=>Object.assign(element('button','',title),{click:fn})
  const room={id:'project',world:'world',project:true}
  const state={rooms:[room],agents:[{id:'main',role:'main',name:'Main'}],launches:[]}
  const scope={state,current:()=>true,start:world=>calls.push(['request',world]),review:()=>calls.push(['inbox'])}
  const api={
    thread:async id=>({thread:{id,participants:[]},entries:[]}),
    post:async(...args)=>{calls.push(['send',...args])},
  }
  const context={window:{},api,getComputedStyle:()=>({visibility:"visible"}),document:{addEventListener(){}},ResizeObserver:class{observe(){}},
    working:a=>Boolean(a&&a.busy),doing:()=>({text:'Working'}),lasting:()=>'',
    el:element,input:(_,tag)=>element(tag),btn:button,action:(title,_,fn)=>button(title,fn),
    row:(...children)=>Object.assign(element('div'),{children}),followLinks(){},basename:path=>path.split('/').at(-1),
  }
  vm.createContext(context)
  const source=fs.readFileSync(__dirname+'/../chat.js','utf8')
  vm.runInContext(source.replace(/^import .*\n/gm,'').replaceAll('export function','function'),context)
  const box=element('section')
  const words=context.chat(box,thread,{scope})
  const [routing,chips,fields]=box.children.find(e=>e.cls==='composer').children
  const [routeMessage,request,review]=routing.children
  const [textarea,send]=fields.children
  return {api,box,calls,room,state,scope,words,routeMessage,request,review,chips,textarea,send,routing}
}
const pm={id:'pm',name:'Lead',role:'pm',world:'world'}

test('project draft waits through request and startup, then sends only on user action',async()=>{
  const {calls,room,state,words,routeMessage,request,review,chips,textarea,send,routing}=setup()
  words.quote('Project plan',['Projects/World/reference.md'])
  assert.equal(send.disabled,true)
  assert.match(routeMessage.textContent,/No project lead yet/)
  assert.equal(request.hidden,false)
  await send.click()
  request.click()
  assert.deepEqual(calls,[['request','world']])
  state.launches=[{status:'proposed',world:'world',role:'pm'}]
  await words.refresh()
  assert.equal(request.hidden,true)
  assert.equal(review.hidden,false)
  review.click()
  assert.deepEqual(calls.at(-1),['inbox'])
  room.lead=pm.id
  state.agents.push(pm)
  Object.assign(state.launches[0],{status:'launching',agent:pm.id})
  await words.refresh()
  assert.equal(send.disabled,true)
  assert.match(routeMessage.textContent,/starting/)
  state.launches[0].status='launched'
  await words.refresh()
  assert.equal(routing.hidden,true)
  assert.equal(send.disabled,false)
  assert.equal(textarea.value,'Project plan')
  assert.equal(chips.children[0].textContent,'reference.md')
  assert.equal(calls.length,2)
  await send.click()
  assert.deepEqual(JSON.parse(JSON.stringify(calls.at(-1))),['send','project','Project plan',null,[{path:'Projects/World/reference.md'}]])
  assert.equal(textarea.value,'')
  assert.equal(chips.children.length,0)
})

test('a failed send keeps the project draft, then surfaces the failed lead and request action',async()=>{
  const {api,room,state,scope,words,routeMessage,request,chips,textarea,send}=setup()
  state.agents.push(pm)
  room.lead=pm.id
  words.quote('Retry this',['Projects/World/reference.md'])
  api.post=async()=>{throw Error('Project lead unavailable')}
  scope.refresh=next=>{scope.state=next}
  api.state=async()=>({...state,agents:[{...pm,state:'failed'}],launches:[{status:'failed',world:'world',role:'pm'}]})
  await assert.rejects(send.click(),/Project lead unavailable/)
  assert.equal(textarea.value,'Retry this')
  assert.equal(chips.children.length,1)
  assert.match(routeMessage.textContent,/failed to start/)
  assert.equal(send.disabled,true)
  assert.equal(request.hidden,false)
})

test('Main retains deliberate direct chat when a project has no lead',async()=>{
  const {calls,words,send,routing}=setup('desk-thread')
  words.quote('Question for Main')
  assert.equal(routing.hidden,true)
  assert.equal(send.disabled,false)
  await send.click()
  assert.deepEqual(JSON.parse(JSON.stringify(calls)),[['send','desk-thread','Question for Main',null,[]]])
})
