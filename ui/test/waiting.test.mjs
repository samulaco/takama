// Tests of what waits for the owner, ui/waiting-model.js.
import test from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import {asking,queueOf,projectsIn,after,picturesFor,filesOf,elsewhere,keyOf,markOf,nextAsk,unanswered} from '../waiting-model.js'

const worlds=[{id:'a',name:'A'},{id:'b',name:'B'}]
const need=(entry,world,kind='decision')=>({kind,entry,world,agent:'pm-'+world,thread:'t'})
const told=(...list)=>new Map(list.map(e=>[e.id,e]))

test('one project at a time, and the one that waited longest first',()=>{
  const state={worlds,launches:[{id:'l1',created_at:'2026-12-15T09:30'}],
    needs:[need('l1','a','launch'),need('e1','a'),need('e2','b'),need('e3','a'),{kind:'held',entry:null,world:'b',agent:'w'}]}
  const line=queueOf(state,told({id:'e1',at:'2026-12-15T10:00'},{id:'e2',at:'2026-12-15T09:00'},{id:'e3',at:'2026-12-15T09:45'}))
  assert.deepEqual(line.map(x=>x.key),['e2','held:w','l1','e3','e1'])
  assert.deepEqual(projectsIn(line).map(p=>[p.world,p.items.length]),[['b',2],['a',3]])
})
test('each stands with the project the host gives it, so every place counts the same',()=>{
  const state={worlds,needs:[need('s','b'),need('m','desk'),need('gone','zzz')]}
  const line=queueOf(state,told({id:'s',at:'1',signal:{world:'a'}},{id:'m',at:'2'}))
  assert.deepEqual(line.map(x=>x.world),['b','desk','desk'])
})
test('who asks and what for is said the same way in the overview and in the window',()=>{
  assert.deepEqual(['decision','report_need','launch','held'].map(kind=>asking({kind},'PM')),
    ['PM asks','PM needs something','PM asks to start someone','PM is paused'])
  assert.equal(asking({kind:'unanswered',asked_names:'Maker'},'PM'),'PM asked Maker')
  assert.equal(asking({kind:'launch',agent:'robin'},'An agent'),'You asked to start someone')
})
test('a terminal that waits is told once, unless its owner put it off or has it open',()=>{
  const ask=(agent,at)=>({kind:'terminal',entry:null,agent,at,title:'t',asked:'Which?',options:[]})
  const needs=[need('e1','a'),ask('main','1'),ask('scout','2')]
  assert.equal(nextAsk(needs,new Set(),null).agent,'main')
  assert.equal(nextAsk(needs,new Set(),'main').agent,'scout')
  assert.equal(nextAsk(needs,new Set([markOf(needs[1]),markOf(needs[2])]),null),null)
  assert.equal(nextAsk([ask('main','9')],new Set([markOf(needs[1])]),null).at,'9')
  assert.equal(nextAsk([needs[0]],new Set(),null),null)
  assert.equal(keyOf(needs[1]),'terminal:main')
  assert.equal(asking(needs[1],'Main'),'Main waits in its terminal')
})
test('an answer brings the next one, and the last answer leaves nothing',()=>{
  const line=[{key:'x'},{key:'y'}]
  assert.equal(after(line,'y',0),'y')
  assert.equal(after(line,'gone',1),'y')
  assert.equal(after(line,'gone',5),'y')
  assert.equal(after([],'gone',0),null)
  assert.equal(keyOf({kind:'held',entry:null,agent:'w'}),'held:w')
})
test('the pictures are the takes it picks, then the files it names, then what the asker last handed in',()=>{
  const report={id:'r',kind:'report',from:'pm',at:'1',receipts:[{path:'P/w/cut.mp4',exists:true},{path:'P/w/notes.md',exists:true}]}
  const ask={id:'d',kind:'decision',from:'pm',at:'2',text:'Which?',options:['Take 1','Neither']}
  assert.deepEqual(picturesFor({...ask,option_picks:[{label:'1A',path:'P/1.png'},null]},[report]).items,[{path:'P/1.png',label:'Take 1'}])
  assert.deepEqual(picturesFor({...ask,text:'Is `P/w/a still.png` right?'},[report]).items,[{path:'P/w/a still.png'}])
  const last=picturesFor(ask,[report,{...report,id:'later',at:'3'}])
  assert.deepEqual([last.items,last.from.id],[[{path:'P/w/cut.mp4'}],'r'])
  assert.deepEqual(picturesFor(ask,[{...report,from:'someone else'}]).items,[])
  assert.deepEqual(filesOf({receipts:[{path:'P/gone.png',exists:false}]}),[])
})
test('in Main, only other projects’ questions and their answers fold away',()=>{
  const entries=[{id:'1',kind:'decision',from:'main'},{id:'2',kind:'decision',from:'pm'},{id:'3',kind:'answer',from:'robin',reply_to:'2'},
    {id:'4',kind:'answer',from:'robin',reply_to:'1'},{id:'5',kind:'message',from:'robin'}]
  assert.deepEqual(entries.filter(elsewhere(entries,'main')).map(e=>e.id),['2','3'])
})
test('Explore has no list of agents',async()=>{
  const space=await readFile(new URL('../space.js',import.meta.url),'utf8')
  assert.ok(!/'crew'/.test(space))
})

test('a question between two agents waits in its project, with the reason it came to Robin',()=>{
  const asked={...need('q','a','unanswered'),at:'2026-12-22T09:00',asked_names:'Maker'}
  const [first]=queueOf({worlds,needs:[need('late','b'),asked]},told({id:'late',at:'2026-12-22T10:00'}))
  assert.deepEqual([first.key,first.world,first.at],['q','a','2026-12-22T09:00'])
  assert.equal(unanswered({why:'Maker is resting'}),'Maker is resting, so nobody can answer for now.')
  assert.equal(unanswered({why:null}),'No answer yet, after a reminder.')
})
