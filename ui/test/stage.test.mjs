// Tests of the plain functions in ui/draw.js, ui/diagram-model.js, ui/objects.js and ui/room.js.
import test from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'

globalThis.matchMedia??=()=>({matches:false,addEventListener(){}})
const load=async (name,given='')=>import('data:text/javascript,'+encodeURIComponent(given+(await readFile(new URL('../'+name,import.meta.url),'utf8'))
  .replace(/^import .*$/gm,'')))
const {ticks,turned}=await load('draw.js')
const {wrapWords,steps,itemsOf,fromMermaid}=await import('../diagram-model.js')
const {joined}=await load('objects.js','const diagram=0,slides=0,chart=0,scene=0,panel=0;')
const {hang}=await load('room.js')

test('words wrap whole, and a long text ends with an ellipsis',()=>{
  assert.deepEqual(wrapWords('The lamp goes out',9),['The lamp','goes out'])
  assert.deepEqual(wrapWords('abcdefghij',4),['abcd','efgh','ij'])
  assert.equal(wrapWords('a b c d e f',1,3).length,3)
  assert(wrapWords('a b c d e f',1,3).at(-1).endsWith('…'))
})
test('a diagram item comes after everything that leads to it, and a loop still ends',()=>{
  assert.deepEqual(steps(4,[{from:0,to:1},{from:1,to:2},{from:0,to:3},{from:2,to:3}]),[0,1,2,3])
  assert.deepEqual(steps(3,[{from:0,to:1},{from:1,to:2},{from:2,to:0}]),[0,1,2])
})
test('a diagram without kinds shows its first items as the start; a named kind stays',()=>{
  assert.deepEqual(itemsOf(['a','b'],[{from:0,to:1}]).map(i=>i.kind),['start','step'])
  assert.deepEqual(itemsOf(['a',{title:'b',kind:'needs',line:'by Friday'},{title:'c',kind:'odd'}],[]).map(i=>[i.kind,i.line]),
    [['step',''],['needs','by Friday'],['step','']])
})
test('a Mermaid flowchart is read with its shapes, words and links',()=>{
  const flow=fromMermaid(`flowchart TD
    A([Dusk]) --> B["The lamp<br/>goes out"]
    B -->|no dialogue| C{Which way?} %% a note
    C -- open --> D[[Landfall]] & E{{Robin picks}}
    C -.-> F((Lost)); E --- D
    classDef x fill:#fff`)
  assert.deepEqual(flow.items,[{title:'Dusk',line:'',kind:'start'},{title:'The lamp',line:'goes out',kind:'step'},{title:'Which way?',line:'',kind:'choice'},
    {title:'Landfall',line:'',kind:'result'},{title:'Robin picks',line:'',kind:'needs'},{title:'Lost',line:'',kind:'result'}])
  assert.deepEqual(flow.links,
    [{from:0,to:1},{from:1,to:2,text:'no dialogue'},{from:2,to:3,text:'open'},{from:2,to:4,text:'open'},{from:2,to:5},{from:4,to:3,open:true}])
  assert.deepEqual(fromMermaid('graph LR\n  A-->B').links,[{from:0,to:1}])
})
test('what a diagram cannot show whole stays text',()=>{
  for(const code of ['sequenceDiagram\n  A->>B: hi','graph LR\n subgraph one\n A-->B\n end','graph LR\n A[open --> B','graph TD\n A',''])
    assert.equal(fromMermaid(code),null,code)
})
test('a chart’s marks are round numbers that hold every value',()=>{
  for(const [low,high] of [[0,40],[-3,7],[.2,.9],[5,5]]){
    const t=ticks(low,high)
    assert(t[0]<=low&&t.at(-1)>=high,low+' to '+high+': '+t)
    assert(t.length>1&&t.length<9)
  }
})
test('turning a solid keeps its size',()=>{
  const m=turned([30,-70,12])
  for(let c=0;c<3;c++) assert(Math.abs(Math.hypot(m[c*3],m[c*3+1],m[c*3+2])-1)<1e-9)
})
test('only what points at the card is part of its task',()=>{
  const nodes=[{id:'a',kind:'file'},{id:'b',kind:'note'},{id:'t',kind:'study'},{id:'made',kind:'file'},
    {kind:'arrow',from:{id:'a'},to:{id:'t'}},{kind:'arrow',from:{id:'t'},to:{id:'made'}},{kind:'arrow',from:{id:'gone'},to:{id:'t'}}]
  assert.deepEqual(joined(nodes,'t').map(n=>n.id),['a'])
})
test('the room hangs everything once, in order, and turns no further than its walls',()=>{
  for(const [count,w,h] of [[1,1440,900],[4,1440,900],[26,1440,900],[120,1440,900],[26,375,812]]){
    const room=hang(count,w,h), seen=new Set(room.spots.map(s=>s.turn.toFixed(3)+','+s.tilt.toFixed(3)))
    assert.equal(seen.size,count)
    assert(room.spots.every((s,i)=>!i||s.turn>=room.spots[i-1].turn))
    assert(room.first<=0&&room.last===-room.first)
  }
  assert.equal(hang(4,1440,900).last,0,'a few files all fit in view')
})
