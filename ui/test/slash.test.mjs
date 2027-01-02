import test from 'node:test'
import assert from 'node:assert/strict'
import {typedAfterSlash,fitting} from '../slash-model.js'

const items=[{name:'Model and effort',also:'change switch'},{name:'Compact',also:'summarize'},{name:'Start fresh',also:'clear new'},
  {name:'How full it is',also:'context tokens'},{name:'Usage left',also:'limits cost plan status'},
  {name:'Weekly review',skill:true},{name:'Watch media',skill:true}]
const names=words=>fitting(items,words).map(i=>i.name)

test('only a slash at the very start opens the list, and a path or a second line closes it',()=>{
  assert.equal(typedAfterSlash('/'),'')
  assert.equal(typedAfterSlash('/Start fr'),'start fr')
  for(const text of ['','hello','see /model','/Users/owner/a.png','/model\nplease'])assert.equal(typedAfterSlash(text),null)
})
test('a bare slash lists everything, and what a brand calls the same thing finds it',()=>{
  assert.equal(names('').length,items.length)
  for(const [typed,name] of [['effort','Model and effort'],['compact','Compact'],['usage','Usage left'],['status','Usage left'],['clear','Start fresh'],['context','How full it is'],['weekly-review','Weekly review']])
    assert.deepEqual(names(typed),[name])
  assert.deepEqual(names('w'),['Weekly review','Watch media'])
})
test('words that name nothing leave the message alone',()=>assert.deepEqual(names('please look at this'),[]))
