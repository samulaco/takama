// Tests of the plain functions in ui/writer.js, the Word and Markdown editor.
import test from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'

const source=(await readFile(new URL('../writer.js',import.meta.url),'utf8')).replace(/^import .*$/gm,'')
const w=await import('data:text/javascript,'+encodeURIComponent(source))

const run=(text,more={})=>({...w.PLAIN,text,...more})
const para=(id,runs,more={})=>({id,style:'text',align:'left',locked:false,why:'',table:null,runs,...more})
const words=paras=>paras.map(p=>w.textOf(p.runs))
const at=(i,o)=>({i,o})
const range=(a,b)=>({a,b})

test('neighbouring runs that look the same become one, and empty ones go',()=>{
  assert.deepEqual(w.mergeRuns([run('a'),run(''),run('b'),run('c',{b:true}),run('d',{b:true})]).map(r=>[r.text,r.b]),[['ab',false],['cd',true]])
})
test('painting part of a run splits it and merges what matches',()=>{
  const out=w.paintRuns([run('Leaves at two')],10,13,{b:true})
  assert.deepEqual(out.map(r=>[r.text,r.b]),[['Leaves at ',false],['two',true]])
  assert.deepEqual(w.paintRuns(out,10,13,{b:false}).map(r=>r.text),['Leaves at two'])
  assert.deepEqual(w.paintRuns([run('abc')],1,2,{size:18,mark:'yellow'}).map(r=>[r.text,r.size,r.mark]),[['a',null,null],['b',18,'yellow'],['c',null,null]])
})
test('typing takes the look of the character before it',()=>{
  const runs=[run('plain '),run('bold',{b:true})]
  assert.equal(w.lookAt(runs,10).b,true)
  assert.equal(w.lookAt(runs,3).b,false)
  assert.equal(w.lookAt(runs,0).b,false)
  assert.equal(w.lookAt(runs,6,true).b,true)
  assert.equal(w.lookAt([],0).b,false)
})
test('typing over a selection, and Enter, and joining',()=>{
  const paras=[para(1,[run('Leaves at '),run('two',{b:true})]),para(2,[run('Second')])]
  let out=w.replaceRange(paras,range(at(0,10),at(0,13)),['three'],null)
  assert.deepEqual(words(out.paras),['Leaves at three','Second'])
  assert.equal(out.paras[0].runs[0].text,'Leaves at ')
  assert.equal(out.paras[0].runs[1].b,true)
  out=w.replaceRange(paras,range(at(0,6),at(0,6)),['',''],null)
  assert.deepEqual(words(out.paras),['Leaves',' at two','Second'])
  assert.deepEqual(out.paras.map(p=>p.id),[1,null,2])
  assert.deepEqual(out.caret,at(1,0))
  out=w.replaceRange(paras,w.deletion(paras,range(at(1,0),at(1,0)),false),[''],null)
  assert.deepEqual(words(out.paras),['Leaves at twoSecond'])
  assert.deepEqual(out.paras.map(p=>p.id),[1])
  assert.deepEqual(out.caret,at(0,13))
})
test('a new paragraph after a heading is plain, after a list it is a list',()=>{
  const heading=para(1,[run('Title here')],{style:'h1'}), item=para(2,[run('one')],{style:'list',level:1})
  assert.equal(w.replaceRange([heading],range(at(0,10),at(0,10)),['',''],null).paras[1].style,'text')
  const more=w.replaceRange([item],range(at(0,3),at(0,3)),['',''],null).paras[1]
  assert.deepEqual([more.style,more.level],['list',1])
})
test('pasted lines become paragraphs, and an empty new one remembers how it was typed',()=>{
  const paras=[para(1,[run('ab',{i:true})])]
  const out=w.replaceRange(paras,range(at(0,1),at(0,1)),['X','Y','Z'],null)
  assert.deepEqual(words(out.paras),['aX','Y','Zb'])
  assert.equal(out.paras[1].runs[0].i,true)
  const end=w.replaceRange(paras,range(at(0,2),at(0,2)),['',''],null)
  assert.equal(end.paras[1].carry.i,true)
  const typed=w.replaceRange(end.paras,range(at(1,0),at(1,0)),['z'],null)
  assert.equal(typed.paras[1].runs[0].i,true)
})
test('Backspace and Delete take one character, one word or the break between paragraphs',()=>{
  const paras=[para(1,[run('one two')]),para(2,[run('three')])]
  assert.deepEqual(w.deletion(paras,range(at(0,7),at(0,7)),false),range(at(0,6),at(0,7)))
  assert.deepEqual(w.deletion(paras,range(at(0,7),at(0,7)),false,true),range(at(0,4),at(0,7)))
  assert.deepEqual(w.deletion(paras,range(at(0,7),at(0,7)),true),range(at(0,7),at(1,0)))
  assert.equal(w.deletion(paras,range(at(0,0),at(0,0)),false),null)
  assert.equal(w.deletion(paras,range(at(1,5),at(1,5)),true),null)
  const emoji=[para(1,[run('a\u{1F600}')])]
  assert.deepEqual(w.deletion(emoji,range(at(0,3),at(0,3)),false),range(at(0,1),at(0,3)))
})
test('a locked paragraph, or a table cell boundary, stops an edit',()=>{
  const paras=[para(1,[run('a')]),para(2,[run('picture')],{locked:true}),para(3,[run('c')])]
  assert.equal(w.replaceRange(paras,range(at(0,0),at(2,1)),[''],null),null)
  assert.equal(w.replaceRange(paras,range(at(1,0),at(1,2)),['x'],null),null)
  const cells=[para(1,[run('a')],{table:{id:1,row:0,cell:0}}),para(2,[run('b')],{table:{id:1,row:0,cell:1}})]
  assert.equal(w.replaceRange(cells,range(at(0,1),at(1,0)),[''],null),null)
  assert.notEqual(w.replaceRange(cells,range(at(0,0),at(0,1)),['x'],null),null)
})
test('a look is applied across paragraphs, skipping locked ones, and read back',()=>{
  const paras=[para(1,[run('abc')]),para(2,[run('lock')],{locked:true}),para(3,[run('def')])]
  const out=w.paint(paras,range(at(0,1),at(2,2)),{b:true})
  assert.deepEqual(out[0].runs.map(r=>[r.text,r.b]),[['a',false],['bc',true]])
  assert.equal(out[1],paras[1])
  assert.deepEqual(out[2].runs.map(r=>[r.text,r.b]),[['de',true],['f',false]])
  assert.equal(w.looksOf(out,range(at(0,1),at(0,3))).b,true)
  assert.equal(w.looksOf(out,range(at(0,0),at(0,3))).b,false)
  assert.equal(w.looksOf([para(1,[run('a',{size:12}),run('b',{size:14})])],range(at(0,0),at(0,2))).size,undefined)
})
test('a heading is set on text, not on a list item',()=>{
  const paras=[para(1,[run('a')]),para(2,[run('b')],{style:'list'})]
  const out=w.restyle(paras,range(at(0,0),at(1,0)),'h2')
  assert.deepEqual(out.map(p=>p.style),['h2','list'])
})
test('only what differs from the document becomes a change',()=>{
  const before=[para(1,[run('one')]),para(2,[run('two')]),para(3,[run('three')]),para(4,[run('pic')],{locked:true})]
  assert.deepEqual(w.diffChanges(before,before.map(p=>({...p}))),[])
  const after=[para(1,[run('one')]),para(2,[run('t',{b:true}),run('wo')],{style:'h1'}),para(null,[run('new')]),para(4,[run('pic')],{locked:true})]
  assert.deepEqual(w.diffChanges(before,after),[
    {id:3,remove:true},
    {id:2,runs:[run('t',{b:true}),run('wo')],style:'h1'},
    {after:2,runs:[run('new')],style:'text'}
  ])
  assert.deepEqual(w.diffChanges(before,[para(1,[run('o'),run('ne')]),before[1],before[2],before[3]]),[])
  assert.throws(()=>w.diffChanges(before,[para(null,[run('x')]),...before]))
})
test('a list item or title keeps its style, and new list items go on without one',()=>{
  const before=[para(1,[run('a')],{style:'list'}),para(2,[run('T')],{style:'title'})]
  const after=[para(1,[run('a')],{style:'h1'}),para(null,[run('b')],{style:'list'}),para(2,[run('T')],{style:'h1'})]
  assert.deepEqual(w.diffChanges(before,after),[{after:1,runs:[run('b')]}])
})
test('pasted text is plain lines without stray control characters',()=>{
  assert.deepEqual(w.pastedLines('a\r\nb\u0000c\rd\te'),['a','bc','d\te'])
})
test('dark colours are lightened for the dark page only; light ones are left alone',()=>{
  assert.equal(w.displayColor('#000000')!=='#000000',true)
  assert.ok(parseInt(w.displayColor('#000000').slice(1,3),16)>90)
  assert.equal(w.displayColor('#FFE45C'),'#ffe45c')
  assert.equal(w.displayColor('red'),null)
  assert.equal(w.displayColor(null),null)
})
test('Markdown: bold, italic and highlight wrap and unwrap',()=>{
  assert.deepEqual(w.wrapChange('say hi now',4,6,'**'),{from:4,to:6,insert:'**hi**',start:6,end:8})
  assert.deepEqual(w.wrapChange('say **hi** now',6,8,'**'),{from:4,to:10,insert:'hi',start:4,end:6})
  assert.deepEqual(w.wrapChange('say **hi** now',4,10,'**'),{from:4,to:10,insert:'hi',start:4,end:6})
  assert.deepEqual(w.wrapChange('say hi',4,4,'=='),{from:4,to:4,insert:'====',start:6,end:6})
  assert.deepEqual(w.wrapChange('a ==x== b',4,5,'=='),{from:2,to:7,insert:'x',start:2,end:3})
  assert.equal(w.wrapChange('say **hi** now',6,8,'*').insert,'*hi*')
  assert.deepEqual(w.wrapChange('a *x* b',3,4,'*'),{from:2,to:5,insert:'x',start:2,end:3})
})
test('Markdown: heading deepens then clears; a list marks or clears every line',()=>{
  const one=w.lineChange('Title\nrest',0,0,'heading')
  assert.deepEqual([one.from,one.to,one.insert],[0,5,'# Title'])
  assert.equal(w.lineChange('# Title',2,2,'heading').insert,'## Title')
  assert.equal(w.lineChange('### Title',0,0,'heading').insert,'Title')
  const list=w.lineChange('a\n\nb\nc',0,4,'list')
  assert.equal(list.insert,'- a\n\n- b')
  assert.equal(w.lineChange('- a\n- b',0,7,'list').insert,'a\nb')
  assert.equal(w.lineChange('x\ny',2,2,'list').insert,'- y')
})
test('Markdown: a link wraps the words, or the address, and unwraps again',()=>{
  assert.deepEqual(w.linkChange('see docs',4,8),{from:4,to:8,insert:'[docs](url)',start:11,end:14})
  assert.equal(w.linkChange('https://a.b/c',0,13).insert,'[link](https://a.b/c)')
  assert.equal(w.linkChange('[docs](url)',0,11).insert,'docs')
})
