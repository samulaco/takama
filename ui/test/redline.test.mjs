// Tests of ui/redline.js: two versions of a text, compared.
import test from 'node:test'
import assert from 'node:assert/strict'
import {redline} from '../redline.js'

const side=(runs,drop)=>runs.filter(r=>r[0]!==drop).map(r=>r[1]).join('')
const both=(a,b)=>{
  const runs=redline(a,b)
  assert.equal(side(runs,'+'),a)
  assert.equal(side(runs,'-'),b)
  return runs
}
test('one changed word is one change',()=>{
  assert.deepEqual(both('leaves at two in the morning','leaves at three in the morning'),
    [[' ','leaves at '],['-','two'],['+','three'],[' ',' in the morning']])
})
test('a rewritten phrase reads as one change',()=>{
  assert.deepEqual(both('keep a small lamp lit','keep one warm lamp lit'),[[' ','keep '],['-','a small'],['+','one warm'],[' ',' lamp lit']])
})
test('both versions can always be rebuilt',()=>{
  for(const [a,b] of [['',''],['','new\n'],['old',''],['a\n\nb\nc','a\nb\n\nd'],['x y x y x','y x y']]) both(a,b)
  assert.deepEqual(both('same','same'),[[' ','same']])
})
test('a very long rewrite still compares, by line',()=>{
  const long=word=>Array.from({length:2500},(_,i)=>word+' '+i+' of a line').join('\n')
  const a='start\n'+long('old')+'\nkeep me\nend', b='begin\n'+long('new')+'\nkeep me\nfinish'
  both(a,b)
})
