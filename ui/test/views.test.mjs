// Tests of ui/views-model.js: the views agents hold, and which is shown first.
import test from 'node:test'
import assert from 'node:assert/strict'
import {held,openPoints,foremost} from '../views-model.js'

const v=(id,agent,at,more={})=>({id,agent,at,state:'held',differ:[],versions:[],...more})
test('a view that is argued over is shown before a newer one',()=>{
  const all=[v('a','x','1',{differ:[{id:'p',name:'W'}]}),v('b','x','2'),v('c','y','3')]
  assert.equal(foremost(all,'x').id,'a')
  all[0].differ[0].answer='kept'
  assert.equal(openPoints(all[0]).length,0)
  assert.equal(foremost(all,'x').id,'b')
  assert.equal(foremost(all,'z'),null)
})
test('what was let go is not shown as held',()=>{
  assert.deepEqual(held([v('a','x','1',{state:'gone'}),v('b','x','2')],'x').map(x=>x.id),['b'])
})
