// Tests of ui/crew-model.js: what each agent is doing and who answered whom.
import test from 'node:test'
import assert from 'node:assert/strict'
import {clock,doing,ties} from '../crew-model.js'

const agent=(id,world,role='worker',more={})=>({id,name:id,world,role,state:'idle',...more})
test('what someone is doing, in words',()=>{
  const say=(a,needs)=>doing(agent('x','w','worker',a),needs).text
  assert.equal(say({busy:true,doing:{text:'Grading the harbour'}}),'Grading the harbour')
  assert.equal(say({busy:true}),'Working')
  assert.equal(say({waiting_on:'writer',busy:true}),'Waiting for writer')
  assert.equal(say({asleep:true}),'Asleep')
  assert.equal(say({state:'resting',queued:'8 agents are already running'}),'Starts when a place is free')
  const limit='2026-12-31T02:20:00+00:00'
  assert.equal(say({state:'resting',queued:'its plan’s limit has run out',limit}),'Plan limit until '+clock(limit))
  assert.equal(say({state:'held',hold:'budget',limit},new Set(['x'])),'Plan limit until '+clock(limit))
  assert.equal(say({asleep:true},new Set(['x'])),'Waiting for you')
  assert.equal(say({state:'held',hold:'robin'},new Set(['x'])),'Paused')
  assert.equal(say({state:'held',hold:'robin',busy:true}),'Pausing after this turn')
  assert.equal(say({state:'held',hold:'review'},new Set(['x'])),'Waiting for you')
})
test('a tie joins two agents who answered each other, and never Robin',()=>{
  const p=(id,by,from=[],replies=[])=>({id,by,from,replies,title:id,at:'1'})
  const t=ties([p('a','x',[],[{by:'y',at:'2'},{by:'robin',at:'3'}]),p('b','y',['a']),p('c','x',['a'])])
  assert.deepEqual(t.map(v=>[v.count,v.title]),[[2,'a']])
  const q=(id,by,world,from=[])=>({id,by,world,from,replies:[],title:id,at:id})
  const w=ties([q('1','x','north'),q('2','y','south',['1']),q('3','z','north',['1','2'])],v=>v.world)
  assert.deepEqual(w.map(v=>[[v.a,v.b].sort().join(),v.count,v.piece]),[['north,south',2,'3']])
})
