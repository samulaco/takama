// Tests of ui/wall-order.js: a wall's groups and orders.
import test from 'node:test'
import assert from 'node:assert/strict'
import {groups,arrange,folderOf,checking,LOOSE} from '../wall-order.js'

const root='Projects/Films', now=new Date(2026,11,15,12).getTime()
const file=(rel,days=0)=>({path:root+'/'+rel,modified:now-days*864e5})
const kind=p=>/mp4$/.test(p)?'video':'image'

test('a file belongs to the first folder that names something, without its date',()=>{
  assert.equal(folderOf(root+'/WIP/2026-12-01 - Mind the Step/Edit Tests/a.mp4',root),'2026-12-01 - Mind the Step')
  assert.equal(folderOf(root+'/WIP/Takes/poster.png',root),LOOSE)
  assert.equal(folderOf(root+'/a.png',root),LOOSE)
})
test('a folder is called what most of its videos are called, and loose files go last',()=>{
  const list=[...Array.from({length:6},(_,i)=>file(`WIP/2026-09-30 - Credit Sprint/finish-v${i}/no-signal-v${i}.mp4`,9)),
    file('WIP/2026-09-30 - Credit Sprint/board.png',9),file('WIP/2026-12-01 - Mind the Step/Shot 1.mp4',1),file('now.png',0)]
  assert.deepEqual(groups(list,root).map(g=>[g.label,g.count]),[['Mind the Step',1],['No Signal',7],['Loose files',1]])
  assert.equal(groups(list,root)[1].folder,'Credit Sprint')
})
test('a few videos or plain words never rename a folder, and one group is no choice',()=>{
  const list=[...Array.from({length:8},(_,i)=>file(`Door/before-after-v${i}.mp4`)),file('Other/a.png')]
  assert.deepEqual(groups(list,root).map(g=>g.label).sort(),['Door','Other'])
  assert.deepEqual(groups([file('Door/a.png')],root),[])
})
test('every order keeps every file once, with frames made for checking at the end',()=>{
  const list=Array.from({length:130},(_,i)=>file(i%4===0?`Film/qa/f${i}.png`:`Film/s${i}.${i%3?'png':'mp4'}`,i))
  for(const order of ['newest','oldest','type']){
    const out=arrange(list,order,now,{root,kind}), all=out.flatMap(f=>f.items)
    assert.equal(new Set(all).size,130,order);assert.equal(all.length,130,order)
    const first=all.findIndex(f=>checking(f.path,root))
    assert.ok(all.slice(first).every(f=>checking(f.path,root)),order)
    assert.ok(out.every(f=>f.items.length<=30&&f.label),order)
  }
  const made=o=>arrange(list,o,now,{root,kind}).flatMap(f=>f.items).filter(f=>!checking(f.path,root))
  assert.ok(made('newest')[0].modified>made('newest').at(-1).modified)
  assert.ok(made('oldest')[0].modified<made('oldest').at(-1).modified)
  const type=made('type').map(f=>kind(f.path));assert.equal(type.lastIndexOf('video')<type.indexOf('image'),true)
})
