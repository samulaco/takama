// Tests of the unread count and the read mark in ui/chat.js.
const {test}=require('node:test')
const assert=require('node:assert/strict')
const fs=require('node:fs')
const vm=require('node:vm')
function setup(){
  const data=new Map(),context={localStorage:{getItem:k=>data.get(k)||null,setItem:(k,v)=>data.set(k,v)}}
  vm.createContext(context)
  const source=fs.readFileSync(__dirname+'/../chat.js','utf8')
  vm.runInContext(source.slice(source.indexOf('const forRobin='),source.indexOf('export function chat('))
    .replaceAll('export function','function')+'\nglobalThis.fns={unreadCount,markConversationRead};',context)
  return {data,...context.fns}
}
const yes={enabled:true,visible:true,current:true,newest:true,connected:true}
const entries=[{seq:1,from:'robin'},{seq:2,from:'takama'},{seq:3,from:'a',to:['b']},{seq:4,from:'a',to:['robin']},{seq:5,from:'a'}]
test('counts genuine incoming messages, excludes own/host/agent-only, isolates threads',()=>{
  const {unreadCount,markConversationRead}=setup()
  assert.equal(unreadCount('x',{incoming_count:2}),2)
  assert.equal(markConversationRead('x',entries,yes),true)
  assert.equal(unreadCount('x',{incoming_count:2}),0)
  assert.equal(unreadCount('x',{incoming_count:3}),1)
  assert.equal(unreadCount('y',{incoming_count:3}),3)
  assert.equal(unreadCount('x',{last_seq:200}),0)
  assert.equal(markConversationRead('x',entries,yes),false)
})
test('background, canvas, unloaded, scrolled-up, detached, obsolete chats never advance cursor',()=>{
  const {unreadCount,markConversationRead,data}=setup()
  for(const key of Object.keys(yes))assert.equal(markConversationRead('x',entries,{...yes,[key]:false}),false)
  assert.equal(markConversationRead('x',undefined,yes),false)
  assert.equal(data.size,0)
  assert.equal(unreadCount('x',{incoming_count:2}),2)
})
test('cursor survives reopening and ignores older load races',()=>{
  const {data,unreadCount,markConversationRead}=setup()
  markConversationRead('x',entries,yes)
  assert.equal(markConversationRead('x',entries.slice(0,2),yes),false)
  assert.deepEqual(JSON.parse([...data.values()][0]),{seq:5,count:2})
  assert.equal(unreadCount('x',{incoming_count:1}),0)
})
