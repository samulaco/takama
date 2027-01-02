// Tests of the Usage window, ui/budgets.js, on a made-up page.
const {test}=require('node:test')
const assert=require('node:assert/strict')
const fs=require('node:fs')
const vm=require('node:vm')
function element(tag,cls='',text=''){
  return {tag,cls,text,children:[],attrs:{},style:{},isConnected:true,
    classList:{add(){}},setAttribute(k,v){this.attrs[k]=v},
    append(...items){this.children.push(...items)},replaceChildren(...items){this.children=items},contains(){return false}}
}
async function render(state){
  const {limits,LOW,resetWords}=await import('../plan-model.js')
  const box=element('div'),dates=[]
  const context={window:{TAKAMA_MODEL:{brandRows:()=>[{provider:'claude',name:'Claude'},{provider:'codex',name:'Codex'}]}},
    api:{askPlans:async()=>({}),state:async()=>state,space:async()=>({})},el:element,btn:element,
    row:(...items)=>{const e=element('div');e.append(...items);return e},label:t=>element('label','',t),
    grow:()=>element('i'),projectName:(s,w)=>s.worlds.find(p=>p.id===w)?.name||'Main',modal:()=>box,when:at=>{dates.push(at);return 'date'},pace(){},limits:reading=>limits(reading,1700000000000),LOW,resetWords,
    setInterval(){},setTimeout(){},Date,document:{activeElement:null},Number,Math,JSON}
  const source=fs.readFileSync(__dirname+'/../budgets.js','utf8').replace(/^import .*$/gm,'').replace('export async function budgets','async function budgets')
  vm.createContext(context);vm.runInContext(source,context);await vm.runInContext('budgets()',context)
  const all=[];function walk(e){all.push(e);e.children.forEach(walk)}walk(box)
  return {all,dates,text:all.map(e=>e.text).join('\n')}
}
test('plan windows and agent context are distinct; timestamps use seconds correctly',async()=>{
  const {all,text,dates}=await render({roster:[],worlds:[],
    agents:[{id:'a',name:'Main',context:{tokens:50000,window:200000,estimate:true,stale:true,measured_at:1700000000}}],
    plan_usage:{claude:{at:1700000001,five_hour:{used:0,resets_at:1700000600},seven_day:{used:42,resets_at:null}}}})
  assert.match(text,/100% left/);assert.match(text,/58% left/);assert.match(text,/25%/)
  assert.match(text,/Window size assumed/);assert.match(text,/Older reading/)
  assert.match(text,/Not reported/);assert.match(text,/Reset time not reported/)
  assert.equal(all.filter(e=>e.attrs.role==='meter').length,3)
  assert.deepEqual(dates,[1700000600000,1700000001000,1700000000000])
})
test('missing measurements render no fabricated bars',async()=>{
  const {all,text}=await render({roster:[],worlds:[],agents:[{id:'a',name:'Main'}]})
  assert.match(text,/Agent context/);assert.match(text,/Not reported/)
  assert.equal(all.filter(e=>e.attrs.role==='meter').length,0)
})
