// Tests of the list of Main Group, Main and the projects, ui/thread-list.js.
import test from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
const source=await readFile(new URL('../thread-list.js',import.meta.url),'utf8')
const code=source.replace(/^import .*$/gm,'')
const {threadsOf,cleanupLine}=await import('data:text/javascript,'+encodeURIComponent("const hisPlace=s=>({world:s.his});"+code))
const names=s=>threadsOf(s).map(w=>w.name)

test('one list: Main Group, Main, then projects by name with what is inside them',()=>{
  const worlds=[{id:'desk',name:'Desk'},{id:'z',name:'Zed'},{id:'kid',name:'Kid',parent:'z'},{id:'a',name:'Abe'},{id:'h',name:'Hotaru'},
    {id:'old',name:'Old',closed:true}]
  const s={his:'h',worlds,needs:[{world:'kid'}]}
  assert.deepEqual(names(s),['Main Group','Main','Abe','Zed','Kid'])
  assert.deepEqual(threadsOf(s).filter(w=>w.needs).map(w=>w.id),['group','kid'])
  assert.equal(threadsOf(s).at(-1).inside,'Zed')
})
test('projects that name each other as parent still show',()=>{
  assert.deepEqual(names({worlds:[{id:'a',name:'A',parent:'b'},{id:'b',name:'B',parent:'a'}]}),['Main Group','Main','A','B'])
})
test('a project that is due for a clean-up carries it, and the line says since when',()=>{
  const due={since:'2026-12-27',after:'handoff'}
  const list=threadsOf({worlds:[{id:'a',name:'A',cleanup:due},{id:'b',name:'B',cleanup:null}]})
  assert.deepEqual(list.map(w=>w.cleanup||null),[null,null,due,null])
  assert.match(cleanupLine(due),/^Clean-up due since the handoff of .*27/)
  assert.match(cleanupLine({since:'2026-12-26',after:'marked Complete'}),/^Clean-up due since it was marked Complete on .*26/)
  assert.match(cleanupLine({since:'2026-12-26',after:'something new'}),/^Clean-up due since \D*26/)
  assert.equal(cleanupLine({since:'soon',after:'handoff'}),'Clean-up due since the handoff of soon')
})
