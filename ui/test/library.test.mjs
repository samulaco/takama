// Tests of the project library, ui/library.js, with made-up files and page.
import test from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'

class Element {
  constructor(tag,cls='',text=''){
    this.tagName=tag
    this.className=cls
    this.textContent=text
    this.children=[]
    this.dataset={}
    this.listeners={}
    this.value=''
    this.classList={add:(c)=>this.className+=' '+c,toggle:()=>{},remove:()=>{}}
  }
  append(...items){for(const item of items){item.parentElement=this;this.children.push(item)}}
  prepend(item){item.parentElement=this;this.children.unshift(item)}
  replaceChildren(...items){this.children=[];this.append(...items)}
  setAttribute(k,v){this[k]=v}
  addEventListener(k,fn){this.listeners[k]=fn}
  contains(item){return item===this||this.children.some(c=>c.contains(item))}
  querySelectorAll(selector){
    return this.children.flatMap(c=>[(selector==='[data-path]'&&c.dataset.path)||(selector==='button'&&c.tagName==='button')?c:null,
      ...c.querySelectorAll(selector)]).filter(Boolean)
  }
  querySelector(selector){return this.querySelectorAll(selector)[0]}
  focus(){document.activeElement=this}
}
globalThis.document={activeElement:null}
const order=(await Promise.all(['floors.js','wall-order.js'].map(f=>readFile(new URL('../'+f,import.meta.url),'utf8')))).join('\n').replace(/^import .*$/gm,'')
  .replace(/^export /gm,'').replaceAll('byAge(','floors(')
const source=order.replace('const title=','const titled=')
  .replace('title(best)','titled(best)')+'\n'+(await readFile(new URL('../library.js',import.meta.url),'utf8')).replace(/^import .*$/gm,'')
const setup=`
const el=(...a)=>new Element(...a), row=(...a)=>{const e=el('div');e.append(...a);return e}, label=t=>el('small','',t);
const btn=(name,fn,symbol,cls='pill')=>{const e=el('button',cls);if(symbol)e.append(el('svg'));e.append(el('span','',name));e.onclick=fn;return e};
const basename=p=>p.split('/').at(-1), when=()=>'', icon=()=>el('svg'), thumbnail=()=>el('img'), address=async()=>'';
const kindOf=p=>/\\.png$/.test(p)?'image':/\\.mp4$/.test(p)?'video':'document';
const draggable=(e,p)=>{e.draggable=true;e.dragPath=p}, openFile=(p)=>opened.push(p);
const curved=items=>{media.push(items);const box=el('section','room');box.append(...items);return {box,at:0,destroy(){}}};
const input=()=>el('input'),select=()=>el('select'),grow=()=>el('div'),modal=()=>modalBox, sheet={close(){closed++}}, toast=()=>{},fail=e=>{throw e},goToNote=()=>{},notesList=()=>({refresh(){},destroy(){}}),overview=()=>({refresh(){},destroy(){}});
`
let sequence=0
async function fixture(items,entries=[]){
  const state={media:[],opened:[],closed:0,modalBox:new Element('dialog')}
  globalThis.libraryFixture={...state,Element,
    api:{project:async()=>({folder:'Demo',name:'Demo'}),wall:async()=>({items}),files:async()=>({entries}),
      projects:async()=>({projects:[{name:'Existing',world:'existing'}]}),templates:async()=>({templates:[]})}}
  const injected=`const {Element,api,media,opened,modalBox}=globalThis.libraryFixture;let closed=0;`+setup
  const mod=await import('data:text/javascript,'+encodeURIComponent(injected+source+`\nexport const closedCount=()=>closed; // ${sequence++}`))
  const stage=new Element('main'),calls=[],scope={stage,id:'demo',state:{},current:()=>true,go:(...a)=>calls.push(a)}
  return {mod,stage,calls,scope,...state}
}
const rows=stage=>stage.querySelectorAll('button').filter(e=>e.className==='world-file')

const artifacts=async f=>{
  const made=await f.mod.library(f.scope)
  await f.stage.querySelectorAll('button').find(b=>b.dataset.tab==='artifacts').onclick()
  return made
}
test('only pictures and video get panes; documents and folders get named compact rows',async()=>{
  const f=await fixture([{path:'Demo/shot.png'},{path:'Demo/clip.mp4'},{path:'Demo/brief.md'},{path:'Demo/assets',dir:true,name:'Assets'}])
  await artifacts(f)
  assert.equal(f.media.length,1)
  assert.equal(f.media[0].length,2)
  assert.deepEqual(rows(f.stage).map(e=>e.dataset.path),['Demo/brief.md','Demo/assets'])
  assert.equal(rows(f.stage)[0].draggable,true)
  await rows(f.stage)[0].onclick()
  assert.deepEqual(f.opened,['Demo/brief.md'])
})
test('a documents-only world has no empty panes and list arrows/Home/End move focus',async()=>{
  const f=await fixture([{path:'Demo/a.md'},{path:'Demo/b.txt'}])
  await artifacts(f)
  assert.equal(f.media.length,0)
  const list=rows(f.stage), parent=list[0].parentElement
  list[0].focus()
  parent.onkeydown({key:'End',preventDefault(){}})
  assert.equal(document.activeElement,list[1])
  parent.onkeydown({key:'ArrowUp',preventDefault(){}})
  assert.equal(document.activeElement,list[0])
})
test('folder navigation keeps keyboard focus in the new listing and tabs keep source filtering',async()=>{
  const f=await fixture([{path:'Demo/folder',name:'Folder',dir:true},{path:'Demo/ref.md',source:'reference'}],[{name:'Nested',path:'Demo/folder/nested.md'}])
  await artifacts(f)
  const folder=rows(f.stage)[0];folder.focus();await folder.onclick()
  assert.equal(document.activeElement.dataset.path,'Demo')
  assert.deepEqual(rows(f.stage).map(e=>e.dataset.path),['Demo','Demo/folder/nested.md'])
  const refs=f.stage.querySelectorAll('button').find(e=>e.dataset.tab==='references')
  await refs.onclick()
  assert.deepEqual(rows(f.stage).map(e=>e.dataset.path),['Demo/ref.md'])
})

test('opening an existing project closes the picker and reveals its world without entering',async()=>{
  const f=await fixture([])
  await f.mod.projects(()=>f.scope)
  await f.modalBox.querySelectorAll('button').find(e=>e.className==='list-item').onclick()
  assert.equal(f.mod.closedCount(),1)
  assert.deepEqual(f.calls,[['worlds','existing',{reveal:'existing'}]])
})

test('revealed Worlds target is named, centered, highlighted and entered only on click',async()=>{
  Element.prototype.getBoundingClientRect=()=>({left:0,top:0,width:200,height:200,bottom:200})
  Element.prototype.scrollIntoView=function(options){this.scrolled=options}
  Element.prototype.matches=()=>false
  Object.defineProperty(Element.prototype,'firstChild',{get(){return this.children[0]}})
  Object.defineProperty(Element.prototype,'style',{configurable:true,get(){return this._style??=( {setProperty(){}})}})
  globalThis.innerWidth=1200;globalThis.innerHeight=900
  document.body??={};document.body.classList??={contains:()=>false}
  globalThis.requestAnimationFrame=()=>1;globalThis.cancelAnimationFrame=()=>{}
  globalThis.window={addEventListener(){},removeEventListener(){}}
  const f=await fixture([]), sets=[]
  const state={worlds:[{id:'other',name:'Other'},{id:'new',name:'New world'}],agents:[]}
  globalThis.galleryFixture={stage:f.stage,ctx:{state},sets,calls:f.calls}
  const space=await readFile(new URL('../space.js',import.meta.url),'utf8')
  const gallery=space.slice(space.indexOf('let worldsSeen=null'),space.indexOf('\nasync function contact('))
  const preamble=`const {Element,api,media,opened,modalBox}=globalThis.libraryFixture;let closed=0;`+setup+`
const {stage,ctx,sets,calls}=globalThis.galleryFixture;
const action=btn,hisPlace=()=>({world:'hotaru'}),closeProject=()=>{},orbit=()=>[-38],page='worlds',sky={set:(...a)=>sets.push(a)},hash=()=>1,go=(...a)=>calls.push(a),worldTies=()=>({draw(){},destroy(){}}),title=id=>id,planetImage=()=>el('img');`
  const mod=await import('data:text/javascript,'+encodeURIComponent(preamble+gallery+'\nexport {gallery}'))
  await mod.gallery({options:{reveal:'new'},page:'worlds',current:()=>true})
  const target=f.stage.querySelectorAll('button').find(e=>e.dataset.id==='new')
  assert.equal(target.children[1].textContent,'New world')
  assert.match(target.className,/revealed-world/)
  assert.equal(target.scrolled.block,'center')
  assert.equal(document.activeElement,target)
  assert.deepEqual(f.calls,[])
  assert.equal(sets.at(-1)[2],true,'the sky clears for the revealed world')
  await target.onclick()
  assert.deepEqual(f.calls,[['world','new']],'a planet opens what the project holds')
})

test('creating a project reveals the returned world rather than opening its contents',async()=>{
  const f=await fixture([])
  globalThis.libraryFixture.api.createProject=async(name)=>{assert.equal(name,'Fresh');return {result:{world:'fresh'}}}
  await f.mod.projects(()=>f.scope)
  const all=e=>[e,...e.children.flatMap(all)]
  all(f.modalBox).filter(e=>e.tagName==='input').at(-1).value='Fresh'
  await f.modalBox.querySelectorAll('button').find(e=>e.children.some(c=>c.textContent==='Create')).onclick()
  assert.deepEqual(f.calls,[['worlds','fresh',{reveal:'fresh'}]])
})
