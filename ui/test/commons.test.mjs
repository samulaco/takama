// Tests of ui/commons-model.js: how pieces are laid out, and who is asked to answer.
import test from 'node:test'
import assert from 'node:assert/strict'
import {layout,families,line,curve,couldAnswer,waitingFor,openDifferences,tones,CARD,inCommon} from '../commons-model.js'

const piece=(id,from=[],more={})=>({id,from,by:'a',world:'w',at:'2026-12-15T0'+id.length+':00:00',replies:[],versions:[],...more})
const apart=(a,b)=>a.x+a.w<=b.x||b.x+b.w<=a.x||a.y+a.h<=b.y||b.y+b.h<=a.y
const none=place=>{const s=[...place.at.values()];for(let i=0;i<s.length;i++)for(let j=0;j<i;j++)assert.ok(apart(s[i],s[j]),JSON.stringify([s[i],s[j]]))}

test('a line reads left to right, and no two pieces cover each other',()=>{
  const list=[piece('a'),piece('b',['a'],{show:{}}),piece('c',['a']),piece('d',['b','c']),piece('e',['a']),piece('f'),piece('g',['f']),piece('h',[],{show:{}})]
  for(const width of [390,760,1440,2400]){
    const place=layout(list,width)
    assert.equal(place.at.size,list.length)
    none(place)
    if(width>=760)for(const p of list)for(const f of p.from)assert.ok(place.at.get(f).x+CARD.w<place.at.get(p.id).x)
  }
})
test('many random tables never overlap and never lose a piece',()=>{
  let seed=7
  const rand=n=>(seed=(seed*16807)%2147483647)%n
  for(let round=0;round<60;round++){
    const list=[]
    for(let i=0;i<3+rand(38);i++)list.push(piece('p'+i,i?[...new Set(Array.from({length:rand(3)},()=>'p'+rand(i)))]:[],rand(2)?{show:{}}:{}))
    for(const width of [360,1200]){const place=layout(list,width);assert.equal(place.at.size,list.length);none(place)}
  }
})
test('a phone gets one column inside its width',()=>{
  const place=layout([piece('a'),piece('b',['a']),piece('c',['b']),piece('d',['c']),piece('e',['d'])],358)
  assert.ok(place.narrow)
  for(const s of place.at.values())assert.ok(s.x>=0&&s.x+s.w<=358&&s.w>250)
})
test('a removed parent is not an error',()=>{
  const list=[piece('a',['gone']),piece('b',['a'])]
  assert.equal(layout(list,1200).at.size,2)
  assert.deepEqual([...line(list,'a').up],[])
})
test('the line of a piece is what it grew from and what grew from it, not its cousins',()=>{
  const list=[piece('a'),piece('b',['a']),piece('c',['a']),piece('d',['b'])], {up,down}=line(list,'b')
  assert.deepEqual([[...up],[...down]],[['a'],['d']])
})
test('the family touched last comes first',()=>{
  const list=[piece('a'),piece('b',[],{at:'2026-12-15T05:00:00'}),piece('c',[],{at:'2026-12-14T00:00:00',replies:[{at:'2026-12-16T00:00:00',stance:'asks'}]})]
  assert.equal(families(list)[0][0].id,'c')
})
test('someone new from another project is asked first',()=>{
  const p=piece('a',[],{replies:[{by:'d',stance:'adds',at:'1'}]}), who=(id,world,why)=>({id,name:id,world,why,pieces:0,answers:0})
  assert.deepEqual(couldAnswer(p,[who('a','w'),who('b','w'),who('d','q'),who('c','q'),who('e','q','busy')]).map(x=>x.id),['c','e','b','d'])
})
test('an invitation waits until it is answered, and a settled difference is closed',()=>{
  const p=piece('a',[],
    {asked:[{agent:'b',at:'2'},{agent:'c',at:'2'}],replies:[{by:'b',at:'3',stance:'differs'},{by:'c',at:'1',stance:'differs',settled:'both'}]})
  assert.deepEqual(waitingFor(p).map(a=>a.agent),['c'])
  assert.equal(openDifferences(p).length,1)
})
test('curves are drawable in both layouts',()=>{
  for(const n of [false,true])assert.doesNotMatch(curve({x:0,y:0,w:9,h:9},{x:90,y:40,w:9,h:9},n),/NaN|undefined/)
})
test('everyone has a colour of their own while colours last',()=>{
  const t=tones([{id:'a',color:'#AAAAAA'},{id:'b'},{id:'c'}],['#aaaaaa','#bbbbbb','#cccccc'])
  assert.deepEqual([...t.entries()].sort(),[['a','#aaaaaa'],['b','#bbbbbb'],['c','#cccccc']])
})
test('a shared curiosity is a reason to meet',()=>{
  const p=piece('a',[],{title:'One light is enough',text:'The dark felt like distance.'})
  assert.equal(inCommon(p,{curious:'Can lights carry a memory?'}),'light')
  assert.equal(inCommon(p,{curious:'What would this be about?'}),'')
  assert.equal(inCommon(p,{curious:null}),'')
})
