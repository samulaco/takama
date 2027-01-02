import test from 'node:test'
import assert from 'node:assert/strict'
import {forModel,inFull,inWords,limits,resetWords,toShow} from '../plan-model.js'

const NOW=1700000000000, when=t=>t===NOW+36e5?'9:20 PM':'Tomorrow, 1:06 AM'
const window=(used,hours)=>({used,resets_at:NOW/1000+hours*3600})

test('what is left is the rest of what was used, and the 5-hour limit is the one shown',()=>{
  const all=limits({at:1,five_hour:window(12,1),seven_day:window(25,30)},NOW)
  assert.deepEqual(all.map(l=>[l.key,l.left]),[['five_hour',88],['seven_day',75]])
  assert.equal(inWords(toShow(all),when),'88% left · resets 9:20 PM')
  assert.equal(inFull(all,when),'5-hour limit: 88% left, resets 9:20 PM. This week: 75% left, resets tomorrow, 1:06 AM')
})
test('the week is shown once little of it is left, or when nothing else is reported',()=>{
  const one=(now,week)=>toShow(limits({five_hour:now==null?null:window(now,1),seven_day:window(week,30)},NOW))
  assert.equal(one(40,79).key,'five_hour')
  assert.equal(inWords(one(40,85),when),'15% left this week · resets tomorrow, 1:06 AM')
  assert.equal(one(95,85).key,'five_hour','the 5-hour limit ends first')
  assert.equal(one(null,30).key,'seven_day')
})
test('only a used-up limit reads 0',()=>{
  const one=used=>toShow(limits({five_hour:window(used,1)},NOW))
  assert.equal(inWords(one(100),when),'0% left · resets 9:20 PM')
  assert.equal(inWords(one(99.8),when),'1% left · resets 9:20 PM')
})
test('nothing is made up: no reading, a missing number or a limit past its reset shows nothing',()=>{
  for(const reading of [null,undefined,{},{five_hour:{used:null}},{five_hour:window(80,-1)}])assert.deepEqual(limits(reading,NOW),[])
  assert.equal(toShow([]),null)
  assert.deepEqual(limits({five_hour:{used:20,resets_at:null}},NOW),[{key:'five_hour',name:'5-hour limit',left:80,resets:null}])
})
test('a weekly limit of one model counts only for an agent on that model',()=>{
  const all=limits({five_hour:window(17,1),seven_day:window(26,30),models:[{name:'Fable',...window(85,30)}]},NOW)
  assert.deepEqual(all.map(l=>[l.name,l.left]),[['5-hour limit',83],['This week',74],['This week, Fable only',15]])
  assert.equal(inWords(toShow(forModel(all,'claude-fable-5-2')),when),'15% left of Fable this week · resets tomorrow, 1:06 AM')
  for(const other of ['sonnet',null])assert.equal(toShow(forModel(all,other)).key,'five_hour')
})
test('a reset within a day says how long that is',()=>{
  const said=hours=>resetWords(limits({five_hour:window(10,hours)},NOW)[0],when,NOW)
  assert.equal(said(2.4),'Resets in 2 h 24 min (tomorrow, 1:06 AM).')
  assert.equal(said(.5),'Resets in 30 min (tomorrow, 1:06 AM).')
  assert.equal(said(30),'Resets tomorrow, 1:06 AM.')
  assert.equal(resetWords({resets:null},when,NOW),'Reset time not reported.')
})
