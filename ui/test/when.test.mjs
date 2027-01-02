// Tests of how ui/surface.js says a time.
import test from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
const source=fs.readFileSync(new URL('../surface.js',import.meta.url),'utf8')
const when=new Function(source.slice(source.indexOf('export function when'),source.indexOf('const paths=')).replace('export function','return function'))()
test('a time is said the way someone would say it',()=>{
  const now=new Date(2026,11,15,9,30), at=(...d)=>when(new Date(...d).toISOString(),now)
  assert.match(at(2026,11,15,3,48),/^3:48/)
  assert.match(at(2026,11,14,23,59),/^Yesterday, 11:59/)
  assert.match(at(2026,11,16,0,1),/^Tomorrow, /)
  assert.match(at(2026,11,11,8,0),/^Friday, 8:00/)
  assert.equal(at(2026,11,1),'Dec 1')
  assert.equal(at(2025,11,1),'Dec 1, 2025')
  assert.equal(when(null),'');assert.equal(when('nonsense'),'')
})
