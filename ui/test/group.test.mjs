// Tests of ui/group-model.js: the cards in Group, and naming who a line goes to.
import test from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import {inOrder,laidOut,route,tags,mentions,goesTo,marked,typing,picking,says,answerable,atWork,people,naming,found,hint,lateFor,waiting,clock} from '../group-model.js'

const card=(world,section,more={})=>({world,name:world,section,lead:'pm-'+world,busy:[],items:[],...more})

test('the chat is in the order things were said, a question with no time last',()=>{
  const it=(key,at)=>({key,entry:key,at}), cards=[card('a','needs',{items:[it('q',null),it('r','2026-12-27T10:00')]}),card('b','new',{items:[it('n','2026-12-27T09:00')]})]
  const all=inOrder(cards,[{entry:'e1',at:'2026-12-27T09:30',to:['a']}])
  assert.deepEqual(all.map(x=>x.key),['b n','robin e1','a r','a q'])
  assert.equal(all[1].line.to[0],'a')
  const past={key:'old',entry:'old',at:'2026-12-27T08:00'}, said={key:'m',entry:'m',at:'2026-12-27T09:45'}
  const more=inOrder([{...cards[0],earlier:[past,{key:'r',entry:'r',at:'2026-12-27T10:00'}]},cards[1]],[],[said],{world:'desk',items:[]})
  assert.deepEqual(more.map(x=>[x.key,Boolean(x.settled)]),[['a old',true],['b n',false],['desk m',true],['a r',false],['a q',false]])
})
test('his answer follows the message it answers, with its words quoted',()=>{
  const item={key:'q',entry:'q',at:'2026-12-27T08:00',text:'Warm or cool?',answer:'Warm',answered:'2026-12-27T08:05'}
  const all=inOrder([card('a','quiet',{earlier:[item]})],[{entry:'e',at:'2026-12-27T08:02',to:[]}])
  assert.deepEqual(all.map(x=>x.key),['a q','robin e','robin answer q'])
  assert.deepEqual(all[2].line.quote,{world:'a',text:'Warm or cool?'})
})
test('a day is named once, and a run by one sender shows its face once',()=>{
  const c=card('a','new'), now=new Date('2026-12-27T12:00')
  const all=laidOut([{at:'2026-12-26T10:00',card:c},{at:'2026-12-26T10:05',card:c},{at:'2026-12-27T09:00',card:c},{at:'2026-12-27T09:01',line:{}},
    {at:'~',card:c}],now)
  assert.deepEqual(all.map(x=>[x.day,x.first]),[['Yesterday',true],['',false],['Today',true],['',true],['',true]])
  const why={asked:'Why?'}
  const said=laidOut([{at:'2026-12-27T09:00',line:{text:'Why?'}},{at:'2026-12-27T09:01',card:c,item:why},{at:'2026-12-27T09:02',card:c,item:why}],now)
  assert.deepEqual(said.map(x=>x.echo),[false,true,false])
})
test('a reply answers a question or a report, and is a line to anything already settled',()=>{
  assert.equal(route({kind:'question',need:'decision'},false),'decide')
  assert.equal(route({kind:'question',need:'decision',answer:'Warm'},true),'post')
  assert.deepEqual([route({kind:'question',need:'report_need'},false),route({kind:'result'},true),route({kind:'idea'},false)],['report','report','report'])
  assert.deepEqual([route({kind:'result',answer:'ok'},true),route({kind:'reply'},false),route({kind:'question',need:'failed'},false)],['post','post','post'])
})
test('a line is for whoever it names with an @',()=>{
  const list=[{id:'a',name:'Night Ferry',ready:true},{id:'b',name:'Night',ready:true},{id:'c',name:'Salt Flats',ready:false,note:'No lead yet'},
    {id:'desk',name:'Main',ready:true}]
  assert.deepEqual(mentions('Shorter @night ferry, and @Main?',list),['a','desk'])
  assert.deepEqual(mentions('@Night only, not me@Main or @Nightly',list),['b'])
  assert.deepEqual(mentions('@everyone hello',list),['a','b','desk'])
  assert.deepEqual(mentions('@all',list),['a','b','desk'])
  assert.deepEqual(tags('to @Salt Flats',list),[{from:3,to:14,ids:['c']}])
  assert.deepEqual(marked('Hi @Main now',list),[{text:'Hi '},{text:'@Main',at:true},{text:' now'}])
  assert.deepEqual([typing('to @Nig',list),typing('to @Night Ferry ',list),typing('to @Night Ferry',list)],['Nig',null,'Night Ferry'])
  assert.deepEqual([goesTo('Hello',list),goesTo('Hello @Night',list),goesTo('Hello',list,true)],[['desk'],['b'],[]])
  assert.deepEqual(goesTo('Hello',list.map(p=>({...p,ready:p.id!=='desk'}))),[],'a note while Main cannot read')
  assert.match(hint([],list),/^With no tag it goes to Main/)
  assert.match(hint(['c'],list),/^Salt Flats can’t read it now/)
  assert.equal(hint(['a'],list,'Night Ferry'),'Only Night Ferry reads your reply.')
})
test('a card says what its project wants',()=>{
  const ask=(need,options=[],pictures=[])=>({kind:'question',need,options,pictures})
  const pick=ask('decision',['One','Two'],[{label:'1'},{label:'2'}])
  assert.ok(picking(pick))
  assert.ok(!picking(ask('decision',['One','Two'],[{label:'1'}])))
  assert.deepEqual([pick,ask('decision'),ask('report_need'),ask('launch'),ask('held'),ask('failed'),{kind:'idea'},{kind:'result'},{kind:'reply'}].map(says),
    ['asks you to pick','asks','needs something','asks to start someone','is paused','needs your help','has an idea','ready to look at','answered you'])
  assert.deepEqual([ask('decision'),ask('report_need'),ask('launch'),{kind:'idea'}].map(answerable),[true,true,false,false])
})
test('a project at work names its PM first and counts the others',()=>{
  const state={agents:[{id:'w',name:'Writer',role:'worker',state:'working'},{id:'pm-a',name:'PM',role:'pm',state:'working'}]}
  assert.match(atWork(card('a','work',{busy:['w','pm-a']}),state),/ · 2 at work$/)
  assert.equal(atWork(card('a','work',{waits:{text:'Which light?'}}),state),'Answering “Which light?”')
  assert.equal(atWork(card('a','work'),state),'')
})
test('a project without a lead, and Main on a brand that cannot answer here, are not ready',()=>{
  const cards=[card('desk','quiet'),card('a','needs'),card('b','quiet',{lead:null}),card('c','quiet',{state:'failed'})]
  const list=people(cards,{main:'m',agents:[{id:'m',provider:'hermes'}]})
  assert.deepEqual(list.map(p=>[p.id,p.ready,p.note]),
    [['a',true,'asks something'],['b',false,'No lead yet'],['c',false,'Needs your help'],['desk',false,'Write in Main’s conversation']])
  assert.equal(people([],{main:null,agents:[]})[0].note,'Not started')
})
test('a name is looked for only while it is typed after an @',()=>{
  assert.equal(naming('tell @nig'),'nig')
  assert.equal(naming('@'),'')
  assert.equal(naming('me@example'),null)
  assert.equal(naming('no tag'),null)
  const list=[{name:'Night Ferry'},{name:'Salt Flats'}]
  assert.deepEqual(found(list,'fer').map(p=>p.name),['Night Ferry'])
  assert.deepEqual(found(list,'salt f').map(p=>p.name),['Salt Flats'])
  assert.equal(found(list,'').length,2)
})
test('the line says who will answer before it is sent',()=>{
  const list=[{id:'a',name:'Night Ferry'},{id:'b',name:'Salt Flats'},{id:'desk',name:'Main'}]
  assert.match(hint([],list),/stays as your note/)
  assert.equal(hint(['desk'],list),'Main will answer here.')
  assert.equal(hint(['a'],list),'Night Ferry will answer here.')
  assert.match(hint(['a','b'],list),/Two agents will answer/)
})
test('someone on hold is named before a line is sent, and after',()=>{
  const cards=[card('Night Ferry','needs',{state:'held'}),card('Salt Flats','quiet',{state:'idle'})]
  const [ferry,flats,main]=people(cards,{main:'m',agents:[{id:'m',provider:'claude',state:'failed'}]})
  assert.deepEqual([ferry.ready,ferry.note],[true,'Paused'])
  assert.deepEqual([main.ready,main.note],[false,'Needs your help'])
  assert.equal(hint([ferry.id],[ferry,flats]),'Night Ferry is paused and reads it later.')
  assert.equal(hint([ferry.id,flats.id],[ferry,flats]),'Each one gets its own copy. Night Ferry is paused and reads it later.')
  assert.equal(lateFor([ferry,flats]),'Night Ferry is paused and reads it later.')
  assert.equal(lateFor([flats]),'')
})
test('one that starts when a place is free says so on its card, before a line is sent, and after',()=>{
  const cards=[card('Night Ferry','work',{queued:['pm-Night Ferry']}),card('Salt Flats','quiet',{queued:[]}),card('Old','quiet')]
  const state={main:'m',agents:[{id:'m',provider:'claude',state:'idle'}]}
  const [ferry,flats,old]=people(cards,state)
  assert.deepEqual([ferry.ready,ferry.queued,ferry.note],[true,true,'Starts when a place is free'])
  assert.deepEqual([flats.queued,old.queued],[false,false])
  assert.equal(atWork(cards[0],state),'Starts when a place is free')
  assert.equal(hint([ferry.id],[ferry,flats]),'Night Ferry starts when a place is free.')
  assert.equal(lateFor([ferry,flats]),'Night Ferry starts when a place is free.')
  assert.equal(lateFor([{name:'A',queued:true},{name:'B',queued:true},{name:'C',paused:true,queued:true}]),
    'C is paused and reads it later. A and B start when a place is free.')
  assert.deepEqual([waiting(cards,'pm-Night Ferry'),waiting(cards,'pm-Old'),waiting([],'x')],[true,false,false])
})
test('one whose plan has run out says until when, on its card and before and after a line is sent',()=>{
  const limit='2026-12-31T02:20:00+00:00', until='Plan limit until '+clock(limit)
  const cards=[card('Night Ferry','work',{queued:['pm-Night Ferry']}),card('Salt Flats','quiet',{state:'held'})]
  const state={main:'m',agents:[{id:'m',provider:'claude',state:'resting',queued:'x',limit},{id:'pm-Night Ferry',state:'resting',queued:'x',limit},
    {id:'pm-Salt Flats',state:'held',limit}]}
  assert.deepEqual(people(cards,state).map(p=>p.note),[until,until,until])
  assert.equal(atWork(cards[0],state),until)
  assert.equal(lateFor(people(cards,state).slice(0,1)),'Night Ferry reads it after '+clock(limit)+', when its plan’s limit lifts.')
})
test('a host without Group opens Main',async()=>{
  const source=await readFile(new URL('../space.js',import.meta.url),'utf8')
  assert.match(source,/err\.status!==404\)throw err\n\s+return move\('canvas','desk'/)
})

