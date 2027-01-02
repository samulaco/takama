// Tests of editing a project, ui/project-edit.js, and of pausing a worker, ui/pause.js.
import test from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'

const read=name=>readFile(new URL(name,import.meta.url),'utf8')
const load=async name=>import('data:text/javascript,'+encodeURIComponent('const window={};'+(await read(name)).replace(/^import .*$/gm,'')))
const {homesFor,changesOf}=await load('../project-edit.js')
const {paused,pausable}=await load('../pause.js')

test('only what changed is sent, and a cleared parent goes as null',()=>{
  const world={id:'a',name:'Film',planet:'p1',color:'blue',parent:'b'}, draft={name:'Film',planet:'p1',color:'blue',parent:'b'}
  assert.equal(changesOf(world,draft),null)
  assert.deepEqual(changesOf(world,{...draft,name:'  Film   Two ',color:'red'}),{name:'Film Two',color:'red'})
  assert.deepEqual(changesOf(world,{...draft,parent:''}),{parent:null})
  assert.equal(changesOf({...world,parent:null},{...draft,parent:''}),null)
})
test('a project sits inside one at the top, and never when it holds others',()=>{
  const worlds=[{id:'a'},{id:'b'},{id:'c',parent:'b'}]
  assert.deepEqual(homesFor(worlds,'a').map(w=>w.id),['b'])
  assert.deepEqual(homesFor(worlds,'b'),[])
  assert.deepEqual(homesFor(worlds,'c').map(w=>w.id),['a','b'])
})
test('the page offers the colors and planets the host accepts',async()=>{
  const list=(text,name)=>[...text.match(new RegExp('^'+name+' = [\\[(]([\\s\\S]*?)[\\])]','m'))[1].matchAll(/"([^"]+)"/g)].map(m=>m[1]).sort()
  const {default:model}=await import('../model.js')
  assert.deepEqual(Object.keys(model.WORLD_COLORS).sort(),list(await read('../../work/worlds.py'),'COLORS'))
  assert.deepEqual([...model.PLANETS].sort(),list(await read('../../work/worlds_base.py'),'PLANETS'))
})
test('pause is for a worker that is awake, and leaves other holds to Waiting for you',()=>{
  const worker=more=>({role:'worker',state:'idle',...more})
  assert.ok(pausable(worker()))
  assert.ok(pausable(worker({state:'running'})))
  assert.ok(pausable(worker({state:'held',hold:'pm'}))&&paused(worker({state:'held',hold:'pm'})))
  for(const a of [worker({state:'resting'}),worker({state:'failed'}),worker({state:'held',hold:'review'}),worker({state:'held',hold:'budget'}),
    {role:'pm',state:'idle'},null])assert.equal(pausable(a),false)
})
