// Tests of the blocks on a project's overview, ui/overview.js.
import test from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'

const source=await readFile(new URL('../overview.js',import.meta.url),'utf8')
const at=source.indexOf('export function spans'),
  {spans}=await import('data:text/javascript,'+encodeURIComponent(source.slice(at,source.indexOf('\nexport function overview'))))
test('every row fills the page, whatever sizes were chosen',()=>{
  assert.deepEqual(spans(['wide','half','half']),[6,3,3])
  assert.deepEqual(spans(['half','wide','small','half']),[6,6,3,3])
  assert.deepEqual(spans(['small','small','small','small']),[2,2,2,6])
  assert.deepEqual(spans(['small','small']),[3,3])
  assert.deepEqual(spans([]),[])
  for(const sizes of [['small','half','small','wide'],['half','small','small','small','half']]){
    let sum=0
    for(const n of spans(sizes)){sum+=n;assert.ok(sum%6===0||Math.floor((sum-n)/6)===Math.floor(sum/6))}
    assert.equal(sum%6,0)
  }
})
test('every kind the host allows can be drawn, and nothing else is',async()=>{
  const host=await readFile(new URL('../../tables/overview.py',import.meta.url),'utf8')
  const kinds=[...host.matchAll(/^(?:LIVE|MADE) = \((.*)\)$/gm)].flatMap(m=>[...m[1].matchAll(/"(\w+)"/g)].map(x=>x[1])).sort()
  const blocks=source.slice(source.indexOf('const BLOCKS={'),source.indexOf('\nfunction list('))
  assert.deepEqual([...blocks.matchAll(/^  (\w+)\(b[,)]/gm)].map(m=>m[1]).sort(),kinds)
})
