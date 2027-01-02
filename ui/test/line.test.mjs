// Tests of ui/line-model.js: what a piece grew from, and what came of it.
import test from 'node:test'
import assert from 'node:assert/strict'
import {edgesOf,hasLine,lineOf,named} from '../line-model.js'

const n=(id,more={})=>({id,kind:'note',text:id,...more})
test('a line runs back through what a piece grew from and on to what came of it',()=>{
  const nodes=[n('late',{grew:['mid','gone']}),n('root'),n('mid',{grew:['root']}),n('sister',{grew:['root']}),n('alone'),
    {id:'a1',kind:'arrow',from:{id:'other'},to:{id:'mid'}},n('other'),{id:'c',kind:'callout',text:'hm',anchor:{id:'mid'}}]
  const line=lineOf(nodes,'mid')
  assert.deepEqual([...line.ids].sort(),['c','late','mid','other','root'])
  assert.deepEqual(line.steps.map(s=>s.id).slice(0,3),['root','other','mid'])
  assert.equal(line.edges.length,4)
  assert.equal(hasLine(nodes,'alone'),false)
  assert.equal(hasLine(nodes,'sister'),true)
  assert.equal(hasLine([n('x',{piece:'p'})],'x'),true)
})
test('arrows in a circle and loose arrows end the walk',()=>{
  const nodes=[n('a'),n('b'),{id:'1',kind:'arrow',from:{id:'a'},to:{id:'b'}},{id:'2',kind:'arrow',from:{id:'b'},to:{id:'a'}},
    {id:'3',kind:'arrow',from:{id:'a'},to:{u:1,v:1}}]
  assert.equal(edgesOf(nodes).length,2)
  assert.equal(lineOf(nodes,'a').steps.length,2)
})
test('names are short and come from what is there',()=>{
  assert.equal(named({kind:'file',path:'a/b/lamp.png'}),'lamp.png')
  assert.equal(named({kind:'note',text:'One\nTwo'}),'One')
  assert.ok(named({kind:'note',text:'x'.repeat(80)}).length<=38)
})
