// Tests of ui/hotaru-model.js: what the page says about Hotaru, and where his things stand.
import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {saying,costs,settle,titleOf,SPOTS,LEFT,hides,lay,onto,stands,became,reversible,heard,lingers,hisPlace,within,slept,lately,returning,grown,barsOf,joined,
  stepOf,dayOf,tilesOf} from '../hotaru-model.js'

const view=(why,more={})=>({name:'Hotaru',agent:'agt_hotaru',why,energy:{left:50,known:true,until:null},...more})

test('the page says only what the host reports',()=>{
  assert.equal(saying(view('busy',{doing:'Editing ripples.svg'})).text,'Hotaru · Editing ripples.svg')
  assert.equal(saying(view('busy')).text,'Hotaru is awake')
  assert.match(saying(view('resting by choice',{until:1_800_000_000})).text,/^Hotaru chose to rest until \d\d:\d\d$/)
  assert.match(saying(view('out of energy',{energy:{left:0,known:true,until:1_800_000_000}})).text,/^Hotaru is out of energy until \d\d:\d\d$/)
  assert.equal(saying(view('resting',{agent:null})).text,'Hotaru hasn’t woken up yet')
  assert.deepEqual(saying({name:'Hotaru',old:true}),{text:'Hotaru can wake after Aki restarts.',asleep:true,wake:null})
})

test('he is awake while he answers Robin, also after his own time is over',()=>{
  const talking={doing:{text:'takama practice'}}
  for(const why of ['resting','out of energy','resting by choice'])
    assert.deepEqual(saying(view(why,{talking})),{text:'Hotaru · Following a question',asleep:false,wake:why==='resting'?'wake':'rest'})
  assert.equal(saying(view('resting',{talking:{doing:null}})).text,'Hotaru is awake')
  assert.deepEqual(saying(view('hearing Robin')),{text:'Hotaru is reading what you wrote',asleep:false,wake:'rest'})
  assert.equal(saying(view('busy',{doing:'Using about me'})).text,'Hotaru · Looking back')
})
test('Robin hears when his words will not be read at once, and a bubble stays long enough to read',()=>{
  assert.equal(heard('Hotaru',{busy:false,asleep:false}),'')
  assert.match(heard('Hotaru',{busy:true,asleep:false}),/busy/)
  assert.match(heard('Hotaru',{busy:true,asleep:true}),/asleep/)
  assert.ok(lingers('')>=8000&&lingers('x'.repeat(200))>lingers('Yes.')&&lingers('x'.repeat(1e5))===90e3)
})
test('his conversation is found wherever the host keeps it',()=>{
  const rooms=[{id:'r1',world:'hotaru',kind:'project',members:['agt_hotaru']},{id:'r2',world:'hotaru',kind:'direct',members:['agt_hotaru']}]
  assert.equal(hisPlace({agents:[{id:'agt_hotaru',world:'hotaru'}],rooms}).room.id,'r2')
  assert.deepEqual(hisPlace({agents:[],rooms:[]}),{world:'hotaru',room:undefined})
})
test('the cost names the brand he is on',()=>{
  const on=(label,known,cost='included')=>costs({label,cost,energy:{left:50,known}})
  assert.equal(on('Claude',true),'Uses your Claude plan and stops at half of its five-hour limit')
  assert.equal(on('Codex',false),'Uses your Codex plan, up to 6 times awake in five hours')
  assert.equal(on('New brand',false,'pay-per-use'),'Uses New brand, which you pay for as it is used')
  const paid={label:'Hermes for Hotaru',cost:'pay-per-use',name:'Hotaru',money:{spent:.234,limit:1},energy:{left:77,known:true}}
  assert.equal(costs(paid),'You pay for Hermes for Hotaru as it is used: $0.23 of $1.00 today')
  assert.equal(barsOf(paid)[0].why,'What is left of the $1.00 a day Hotaru may use')
})

test('the button offers waking or resting, never both',()=>{
  assert.deepEqual(saying(view('not answering')),{text:'Hotaru isn’t answering',asleep:true,wake:'wake'})
  for(const why of ['busy','taking a breath','waking','resting by choice','out of energy'])assert.equal(saying(view(why)).wake,'rest',why)
  for(const why of ['resting','could not start'])assert.equal(saying(view(why)).wake,'wake',why)
})

test('a thing keeps its spot when something new arrives',()=>{
  const first=settle(new Map(),['a','b']), next=settle(first,['c','a','b'])
  assert.equal(next.get('a'),first.get('a'))
  assert.equal(next.get('b'),first.get('b'))
  const full=settle(next,Array.from({length:20},(_,i)=>'n'+i))
  assert.equal(full.size,SPOTS.length)
  assert.equal(new Set(full.values()).size,SPOTS.length)
  assert.equal(titleOf('Projects/Hotaru/slow-edges_2.html'),'slow edges 2')
})

test('nothing on the page decides a taste for him',()=>{
  const code=['hotaru.js','hotaru-model.js','moon.js','moon-talk.js','moon-thoughts.js','moon-notes.js','moon-taste.js','moon-mind.js']
    .map(f=>readFileSync(new URL('../'+f,import.meta.url),'utf8')).join('')
  for(const word of ['mineral','favourite','curiousAbout','AudioContext','localStorage'])assert.ok(!code.includes(word),word)
})

test('a quiet time is named, and gifts stay on the ground',()=>{
  assert.equal(saying(view('busy',{quiet:true,doing:'Reading files'})).text,'Hotaru is looking back')
  const inside=([x,y])=>Math.abs(x-320)/220+Math.abs(y-211)/108<=1
  for(const p of [[0,0],[640,560],[320,211],[-900,40],[500,300]])assert.ok(inside(onto(p)),String(p))
  assert.deepEqual(onto([320,240]),[320,240])
  assert.ok(LEFT.every(inside))
  const g=(id,place=null)=>({id,place}), first=lay([g('b'),g('a')]), next=lay([g('c'),g('b'),g('a')])
  assert.deepEqual(next.get('a'),first.get('a'))
  assert.deepEqual(next.get('b'),first.get('b'))
  for(const gift of LEFT)assert.ok(!hides(SPOTS[settle(new Map(),['new'],[gift]).get('new')],gift))
  assert.deepEqual(lay([g('d',[320,230])]).get('d'),[320,230])
})

test('counts say what was seen and no more',()=>{
  assert.equal(stands({feel:'like',times:0,days:0}),'No sign of it yet')
  assert.equal(stands({feel:'like',times:1,days:1}),'Went to it once')
  assert.equal(stands({feel:'like',times:3,days:2}),'Went to it 3 times, on 2 days')
  assert.equal(stands({feel:'dislike',times:3,days:2}),'')
  assert.equal(became({looked:0,used:[]}),'No sign yet that it was opened')
  assert.equal(became({looked:2,used:[]}),'Opened twice')
  assert.equal(became({looked:2,used:['Projects/Hotaru/shells.html']}),'Used in shells')
})

test('only the latest change of a line can be taken back',()=>{
  const lines=[{id:'l',line:'B'}]
  assert.ok(reversible({line:'l',after:'B',undone:false},lines))
  assert.ok(!reversible({line:'l',after:'A',undone:false},lines))
  assert.ok(!reversible({line:'l',after:'B',undone:true},lines))
  assert.ok(reversible({line:'gone',after:null,undone:false},lines))
})

test('the line under his name says why, how he woke or how he slept, from what the host reports',()=>{
  const mind={n:4,going:null,mood:null,nights:[]}
  assert.equal(within({},false),'')
  assert.equal(within({mind:{...mind,going:{what:'salt that sings',because:'it is the odd one'}}},false),'“salt that sings”, because it is the odd one')
  assert.equal(within({mind:{...mind,mood:{is:'tired',why:'20% of your energy is left'}}},false),'Tired: 20% of his energy is left')
  assert.equal(within({mind:{...mind,mood:{is:'tired',why:'you have been awake 12 times since a long sleep'}}},false),
    'Tired: he has been awake 12 times since a long sleep')
  assert.equal(within({mind:{...mind,mood:{is:'restless',why:'you last found something other than you expected 3 times awake ago'}}},false),
    'Woke up restless: he last found something other than he expected 3 times awake ago')
  const night={n:4,kind:'sleep',cleared:1,joined:0,faded:2,aside:['q'],pair:['a','b']}
  assert.equal(within({mind:{...mind,nights:[night]}},true),'A long sleep: 1 thought put down, 2 faded, 1 old question resting, two things came together')
  assert.equal(within({mind:{...mind,n:5,nights:[night]}},true),'','an older sleep is not this one')
  assert.equal(slept({kind:'nap',cleared:0,joined:0,faded:0,aside:[],pair:null}),'A nap')
})
test('needs and returns are said as counts',()=>{
  assert.equal(lately({ago:null}),'Not seen yet')
  assert.equal(lately({ago:3}),'3 times awake ago')
  assert.deepEqual(returning({words:[['marks',3]],of:9,form:['a still page',4],files:6}),
    ['“marks” in 3 of 9 titles, questions and thoughts','4 of the last 6 things are a still page'])
  assert.equal(grown({stage:'interest'}),'')
  assert.match(grown({stage:'hobby'}),/^A hobby/)
})
test('the bars are his energy, his needs and his boredom, whatever the host calls them',()=>{
  const need=(id,level,low=false)=>({id,level,low,by:'opened something new to him',last:{what:'a map'}})
  const bars=barsOf({name:'Hotaru',label:'Claude',energy:{left:30,known:false},
    mind:{needs:[need('discovery',40),need('company',20,true)],bored:{level:75,of:[{kind:'source',what:'Projects/Hotaru/uneven-ripples.svg',times:3}]}}})
  assert.deepEqual(bars.map(b=>[b.name,b.level,b.warn]),[['Energy',30,false],['Discovery',40,false],['Social',20,true],['Boredom',75,true]])
  assert.equal(bars[0].said,'about 30%')
  assert.equal(bars[1].why,'opened something new to him. Last: a map')
  assert.equal(bars[3].why,'Went back today to uneven ripples')
  assert.deepEqual(barsOf({name:'Hotaru'}),[],'an older host has fewer')
  assert.equal(slept({kind:'nap',cleared:0,joined:0,faded:0,bored:[60,30],pair:null}),'A nap: boredom down from 60 to 30')
  assert.equal(within({mind:{n:4,going:null,nights:[],mood:{is:'bored',why:'you went back to ripples in 4 times awake today'}}},false),
    'Bored: he went back to ripples in 4 times awake today')
})

test('his line of thought says each step in words and leaves his own as he wrote them',()=>{
  const said=x=>{const s=stepOf({at:1,...x});return [s.own,(s.verb+' '+s.text).trim(),...s.more]}
  assert.deepEqual(said({kind:'said',what:'The **gap** holds it.'}),[true,'The **gap** holds it.'])
  assert.deepEqual(said({kind:'woke',mood:{is:'rested',why:'a short rest cleared your mind'}}),[false,'Woke up rested: a short rest cleared his mind'])
  assert.deepEqual(said({kind:'woke',quiet:true}),[false,'Woke up to look back'])
  assert.deepEqual(said({kind:'took',what:'an edge',because:'it moved'}),[false,'Went to: an edge','Because it moved'])
  assert.deepEqual(said({kind:'looked',paths:['a/one.png','a/two.png','a/three.png','a/four.png']}),[false,'Looked at one, two, three and 1 more'])
  assert.deepEqual(said({kind:'asked',what:'Why?',expected:'Wind',found:'Water'}),[false,'Asked the web: Why?','Expected: Wind'])
  assert.deepEqual(said({kind:'rests',what:'',minutes:1}),[false,'Rests for 1 minute'])
  assert.deepEqual(said({kind:'changed',what:null,before:'I look',because:'x',undone:true}),
    [false,'Let go of a line about himself: I look','Because x','You took this back'])
  const made=(at,path='a/x.html')=>({kind:'made',what:at===1?'new':'',path,at})
  assert.deepEqual(joined([made(1),made(60),made(120,'a/y.html'),made(5000,'a/y.html')]).map(x=>[x.path,x.times||1]),
    [['a/x.html',2],['a/y.html',1],['a/y.html',1]])
  assert.equal(stepOf(joined([made(1),made(60)])[0]).text,'x, 2 versions')
  const noon=new Date(2026,11,24,12), at=days=>(noon-days*864e5)/1000
  assert.deepEqual([dayOf(at(0),noon),dayOf(at(1),noon)],['Today','Yesterday'])
  assert.match(dayOf(at(4),noon),/20/)
})

test('taste is a grid of what he likes and what he wrote, each with its reason',()=>{
  const like=(what,more={})=>({what,because:'why',feel:'like',signs:['Projects/Hotaru/a.svg'],times:1,days:1,faded:false,stage:'interest',...more})
  const tiles=tilesOf({name:'Hotaru',likes:[like('gone',{faded:true}),like('off lines'),like('grids',{feel:'dislike'})],
    made:[{path:'Projects/Hotaru/gaps.html'}],
    taste:'# Taste\n\n## 15 December\n\nIn `gaps.html`, I follow the line. At 9% it is dots.\n\n## 19 December\nThe rim stays open'})
  assert.deepEqual(tiles.map(t=>t.title),['off lines','Not for Hotaru: grids','The rim stays open','In gaps.html, I follow the line.','gone'])
  assert.deepEqual([tiles[3].paths,tiles[3].facts,tiles[3].why],[['Projects/Hotaru/gaps.html'],['15 December'],'At 9% it is dots.'])
  assert.deepEqual(tiles[2].facts,['19 December'])
  assert.ok(tiles[4].faded)
  assert.deepEqual(tilesOf({name:'Hotaru',taste:'',made:[]}),[])
})
