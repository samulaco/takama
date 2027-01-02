// Tests of Inspiration, ui/inspiration.js, on a made-up page.
import test from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
const source=(await readFile(new URL('../inspiration.js',import.meta.url),'utf8')).replace(/^import .*$/gm,'')
const model=await import('data:text/javascript,'+encodeURIComponent('const basename=p=>p.split("/").at(-1);'+source))
const seats=[{id:'c',name:'Claude',provider:'claude',state:'idle',world:'w'},{id:'x',name:'Codex',provider:'codex',state:'working',world:'w'}]

test('only active Claude/Codex seats get collections, including sleeping seats',()=>{
  assert.deepEqual(model.inspirationSeats([...seats,{id:'asleep',provider:'codex',asleep:true,state:'idle'},{id:'s',provider:'claude',state:'stopped'},
    {id:'r',provider:'codex',retired:true},{id:'h',provider:'hermes',state:'idle'}]).map(s=>s.id),['c','x','asleep'])
})
test('collection filters sources and saved pins without losing reasons or attribution',()=>{
  const items=[{path:'a.png',origin:'TAKAMA OS'},{path:'b.txt',origin:'Project'}],
    pins=[{path:'a.png',origin:'TAKAMA OS',by:'Claude',reason:'Unexpected framing'},{path:'old.png',origin:'Archive',by:'Robin',reason:'Light'}]
  assert.equal(model.collectionItems(items,pins)[0].reason,'Unexpected framing')
  assert.deepEqual(model.collectionItems(items,pins,{saved:true,source:'Archive'}).map(x=>x.path),['old.png'])
  assert.deepEqual(model.collectionItems(items,pins,{query:'FRAMING'}).map(x=>x.path),['a.png'])
  assert.equal(model.collectionItems(items,pins,{source:'Unknown'}).length,0)
  assert.equal(model.collectionItems([...items,items[0]],pins).length,2)
  assert.equal(model.sourceName({name:'Work'}),'Work')
})

class Node {
  constructor(tag,cls='',text=''){
    this.tagName=tag
    this.className=cls
    this.textContent=text
    this.children=[]
    this.dataset={}
    this.value=''
    this.isConnected=true
    this.listeners={}
    this.classList={add:c=>this.className+=' '+c,contains:c=>this.className.split(' ').includes(c)}
  }
  append(...items){for(const i of items){i.parentElement=this;this.children.push(i)}}
  replaceChildren(...items){this.children=[];this.append(...items)}
  setAttribute(k,v){this[k]=v}
  addEventListener(k,fn){this.listeners[k]=fn}
  querySelectorAll(selector){
    const matches=n=>selector.startsWith('.')?n.classList.contains(selector.slice(1)):n.tagName===selector
    return this.children.flatMap(c=>[...(matches(c)?[c]:[]),...c.querySelectorAll(selector)])
  }
  querySelector(s){return this.querySelectorAll(s)[0]}
  contains(n){return n===this||this.children.some(c=>c.contains(n))}
  closest(s){return s==='[data-path]'?(this.dataset.path?this:this.parentElement?.closest(s)):null}
  focus(){document.activeElement=this}
  remove(){this.parentElement.children=this.parentElement.children.filter(c=>c!==this)}
  click(){return this.onclick?.()}
}
globalThis.document={activeElement:null}
let revision=0
const tick=()=>new Promise(resolve=>setTimeout(resolve,0))
async function fixture(overrides={}){
  const requests=[],opened=[],root=new Node('section'),
    payload={items:[{path:'Demo/a.png',origin:'TAKAMA OS'},{path:'Demo/b.md',origin:'Project'}],pins:[],interests:[],
      skills:[{id:'look',name:'Look closely',description:'Read the image.'}],enabled:[],more:false,...overrides}
  const api={explore:async request=>{
    requests.push(request)
    if(request.pin)payload.pins=[{path:request.pin,origin:'TAKAMA OS',by:'Robin',reason:request.reason}]
    if(request.unpin)payload.pins=[]
    if(request.skills)payload.enabled=request.skills
    return payload
  }}
  globalThis.inspirationFixture={Node,api,opened}
  const helpers=`const {Node,api,opened}=globalThis.inspirationFixture;
const el=(...args)=>new Node(...args),row=(...items)=>{const n=el('div','line');n.append(...items);return n};
const btn=(title,fn,symbol,cls='pill')=>{const n=el('button',cls);n.append(el('span','',title));n.onclick=fn;return n};
const input=hint=>{const n=el('input','field');n.placeholder=hint;return n};
const select=(items,value,fn,title)=>{const n=el('select','field');n.value=value;n.title=title;n.onchange=()=>fn(n.value);return n};
const basename=p=>p.split('/').at(-1),when=t=>t||'',kindOf=p=>p.endsWith('.png')?'image':'markdown',thumbnail=(path,name)=>{const n=el('img');n.path=path;n.alt=name;return n},openFile=p=>opened.push(p);
`
  const module=await import('data:text/javascript,'+encodeURIComponent(helpers+source+'\n// '+revision++))
  const scope={state:{agents:seats},id:'w',current:()=>true},controller=module.inspiration(root,{scope,data:{}})
  await tick()
  return {root,requests,opened,payload,controller,scope}
}
const find=(root,cls)=>root.querySelector('.'+cls)
const button=(root,title)=>root.querySelectorAll('button').find(n=>n.querySelector('span')?.textContent===title)

test('image thumbnails are lazy; source attribution and accessible preview are retained',async()=>{
  const f=await fixture()
  assert.deepEqual(f.requests[0],{agent:'c',inspiration:true,page:0})
  assert.equal(f.root.querySelector('img').loading,'lazy')
  assert.equal(f.root.querySelector('img').alt,'a.png')
  assert.equal(find(f.root,'inspiration-attribution').textContent,'TAKAMA OS')
  const preview=find(f.root,'inspiration-preview')
  assert.equal(preview['aria-label'],'Preview a.png')
  await preview.click();assert.deepEqual(f.opened,['Demo/a.png'])
})
test('owner pin reason is sent to the selected seat, then unpin refetches',async()=>{
  const f=await fixture()
  await button(f.root,'Pin').click()
  const reason=f.root.querySelectorAll('input').find(n=>n.placeholder==='What caught your eye? (optional)')
  reason.value='  A useful framing study  '
  await button(f.root,'Save pin').click()
  assert.deepEqual(f.requests.find(r=>r.pin),{agent:'c',pin:'Demo/a.png',reason:'A useful framing study'})
  assert.equal(find(f.root,'inspiration-reason').textContent,'A useful framing study')
  assert.equal(find(f.root,'inspiration-by').textContent,'Pinned by Robin')
  await button(f.root,'Unpin').click()
  assert.deepEqual(f.requests.find(r=>r.unpin),{agent:'c',unpin:'Demo/a.png'})
})
test('skills are independent from browsing and saved per seat, inquiries show actual steps',async()=>{
  const f=await fixture({interests:[{title:'Soft edges',question:'How does haze change depth?',next:'Compare two studies',status:'exploring',skill:'look',
    steps:[{note:'Compared a pair',at:'2026-12-14',skill:'look'}]}]})
  assert.equal(find(f.root,'inspiration-interest').querySelector('h3').textContent,'Soft edges')
  assert.equal(find(f.root,'inspiration-steps').querySelector('p').textContent,'Compared a pair')
  assert.equal(f.root.querySelectorAll('article').filter(n=>n.className==='inspiration-card').length,2)
  const check=f.root.querySelectorAll('input').find(n=>n.type==='checkbox');check.checked=true;await check.onchange()
  assert.deepEqual(f.requests.find(r=>r.skills),{agent:'c',skills:['look']})
  assert(!f.requests.some(r=>'on' in r||'now' in r),'tools never launch exploration')
})
test('source filter and pagination operate on the local collection',async()=>{
  const f=await fixture({more:true})
  const filter=find(f.root,'inspiration-source');filter.value='Project';filter.onchange()
  assert.deepEqual(f.root.querySelectorAll('article').filter(n=>n.dataset.path).map(n=>n.dataset.path),['Demo/b.md'])
  await button(f.root,'Show more').click()
  assert(f.requests.some(r=>r.page===1))
})
test('destroyed collection ignores an in-flight response; no-seat state performs no request',async()=>{
  const f=await fixture();let resolve
  globalThis.inspirationFixture.api.explore=()=>new Promise(r=>resolve=r)
  const request=f.controller.refresh();f.controller.destroy();resolve({items:[{path:'stale.png'}]});await request
  assert(!f.root.querySelectorAll('article').some(n=>n.dataset.path==='stale.png'))
  const before=f.requests.length,empty=new Node('div')
  const mod=await import('data:text/javascript,'+encodeURIComponent('const el=(...args)=>new globalThis.inspirationFixture.Node(...args);'+source))
  mod.inspiration(empty,{scope:{state:{agents:[]}},data:{}})
  assert.equal(f.requests.length,before)
  assert.match(find(empty,'inspiration-empty').textContent,/Start a Claude or Codex/)
})


test('seat switching clears prior material immediately and ignores a late previous-seat response',async()=>{
  const f=await fixture(), waiting=[]
  const api=globalThis.inspirationFixture.api
  api.explore=request=>{f.requests.push(request);return new Promise(resolve=>waiting.push(resolve))}
  const old=f.controller.refresh()
  const picker=find(f.root,'inspiration-seat')
  picker.value='x';picker.onchange()
  assert.equal(f.root.querySelectorAll('article').filter(n=>n.dataset.path).length,0)
  waiting[1]({items:[{path:'Codex/own.md',origin:'Codex project'}],pins:[],skills:[],enabled:[],interests:[]})
  await tick()
  waiting[0]({items:[{path:'Claude/stale.md',origin:'Other seat'}]})
  await old
  assert.equal(f.requests.at(-1).agent,'x')
  assert.deepEqual(f.root.querySelectorAll('article').filter(n=>n.dataset.path).map(n=>n.dataset.path),['Codex/own.md'])
})

test('unchanged refresh keeps image elements and open practice details in place',async()=>{
  const f=await fixture(),image=f.root.querySelector('img'),tools=find(f.root,'inspiration-skills')
  tools.open=true
  await f.controller.refresh()
  assert.equal(f.root.querySelector('img'),image)
  assert.equal(find(f.root,'inspiration-skills').open,true)
})
