// Tests of ui/floors.js: a project's files, by time.
import test from 'node:test'
import assert from 'node:assert/strict'
import {floors} from '../floors.js'

const now=new Date(2026,11,15,12).getTime() // noon
const at=(y,m,d,h=9)=>new Date(y,m,d,h).toISOString()
const many=(n,make)=>Array.from({length:n},(_,i)=>({name:'f'+i,modified:make(i)}))
const names=fl=>fl.map(f=>f.label+':'+f.items.length)

test('buckets run Today, This week, This month, months, other years, Undated',()=>{
  const files=[
    ...many(6,()=>at(2026,11,15)), ...many(6,()=>at(2026,11,12)), ...many(6,()=>at(2026,11,3)),
    ...many(6,()=>at(2026,10,20)), ...many(6,()=>at(2025,9,5)), ...many(6,()=>undefined)]
  assert.deepEqual(names(floors(files,now)),['Today:6','This week:6','This month:6','November:6','October 2025:6','Undated:6'])
})
test('each floor lists its files newest first; epoch numbers work too',()=>{
  const a={n:'old',modified:at(2026,11,15,8)}, b={n:'new',modified:new Date(2026,11,15,11).getTime()}
  const out=floors([a,b],now,{least:1})
  assert.deepEqual(out[0].items.map(f=>f.n),['new','old'])
})
test('a bucket over the cap splits by day, and an empty list gives no floors',()=>{
  const files=[...many(20,()=>at(2026,10,12)),...many(20,()=>at(2026,10,5))]
  assert.deepEqual(names(floors(files,now,{cap:24})),['Nov 12:20','Nov 5:20'])
  assert.deepEqual(floors([],now),[])
})
test('a day still over the cap splits into even parts',()=>{
  const out=floors(many(50,()=>at(2026,10,12)),now,{cap:24})
  assert.deepEqual(names(out),['Nov 12 · 1:17','Nov 12 · 2:17','Nov 12 · 3:16'])
  assert.ok(out.every(f=>f.items.length<=24))
})
test('a floor under the least merges into the next older one and takes its label',()=>{
  const files=[...many(3,()=>at(2026,11,15)),...many(8,()=>at(2026,11,12))]
  assert.deepEqual(names(floors(files,now)),['This week:11'])
  const out=floors(files,now)
  assert.equal(out[0].items[0].modified,at(2026,11,15))
})
test('the oldest floor may stay small, and small ones cascade',()=>{
  const files=[...many(2,()=>at(2026,11,15)),...many(2,()=>at(2026,11,12)),...many(2,()=>at(2026,10,2))]
  assert.deepEqual(names(floors(files,now)),['November:6'])
  assert.deepEqual(names(floors([...many(10,()=>at(2026,11,15)),...many(2,()=>at(2026,10,2))],now)),['Today:10','November:2'])
})
test('files without a usable date go to Undated, last',()=>{
  const files=[...many(7,()=>at(2026,11,15)),{name:'a'},{name:'b',modified:'nonsense'},...many(5,()=>null)]
  const out=floors(files,now)
  assert.deepEqual(names(out),['Today:7','Undated:7'])
})
test('a big Undated bucket splits into parts',()=>{
  assert.deepEqual(names(floors(many(30,()=>undefined),now,{cap:24})),['Undated:15','Undated:15'].map((s,i)=>'Undated · '+(i+1)+':15'))
})
test('another year labels months and days with the year',()=>{
  assert.deepEqual(names(floors(many(8,()=>at(2024,2,9)),now)),['March 2024:8'])
  assert.deepEqual(names(floors(many(30,()=>at(2024,2,9)),now,{cap:24})),['Mar 9 2024 · 1:15','Mar 9 2024 · 2:15'])
  assert.deepEqual(names(floors(many(8,()=>at(2026,0,9)),now)),['January:8'])
})
test('every file lands on exactly one floor',()=>{
  const files=many(137,i=>at(2026,11-(i%5),1+(i*7)%27))
  const out=floors(files,now)
  assert.equal(out.reduce((n,f)=>n+f.items.length,0),137)
  assert.equal(new Set(out.flatMap(f=>f.items)).size,137)
})
