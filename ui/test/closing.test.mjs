// Tests of what ui/closing.js says before a project or Aki closes.
import test from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'

const source=await readFile(new URL('../closing.js',import.meta.url),'utf8')
const {closingSays}=await import('data:text/javascript,'+encodeURIComponent(
  "const working=a=>Boolean(a.busy);"+source.replace(/^import .*$/gm,'').replace(/export function close(Project|Takama)/g,'function close$1')))
const state=(agents,worlds=[])=>({agents,worlds:[{id:'w',name:'Film'},...worlds]})

test('closing a project says who stops, what is kept and how it comes back',()=>{
  const said=closingSays(state([{id:'a',name:'PM',world:'w',busy:true},{id:'b',name:'Editor',world:'w'},{id:'c',name:'Gone',world:'w',retired:true},
    {id:'d',name:'Other',world:'x',busy:true}],
    [{id:'x',name:'Trailer',parent:'w'}]),'w')
  assert.deepEqual(said,['PM is working and will stop now.','Its 2 agents leave and keep their handoffs.','Trailer stays open on its own.',
    'The folder and the conversations stay. Open project brings it back.'])
})
test('an empty project only says that nothing is lost',()=>{
  assert.equal(closingSays(state([]),'w').length,1)
})
test('the page stops asking a closed host',async()=>{
  const space=await readFile(new URL('../space.js',import.meta.url),'utf8')
  assert.match(space,/busy\|\|polling\|\|over/)
  assert.match(space,/after:\(\)=>\{over=true\}/)
})
