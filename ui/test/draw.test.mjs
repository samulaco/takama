// Tests of the real diagram and its controls, ui/diagram.js, on a made-up page.
import test from 'node:test'
import assert from 'node:assert/strict'

class Element extends EventTarget {
  constructor(tag) {
    super()
    this.tag=tag
    this.children=[]
    this.attrs={}
    this.style={}
    this.dataset={}
    this.classes=new Set()
    this.classList={add:name=>this.classes.add(name),toggle:(name,on)=>on?this.classes.add(name):this.classes.delete(name)}
  }
  append(...nodes){ nodes.forEach(n=>{n.parent=this;this.children.push(n)}) }
  replaceChildren(...nodes){ this.children=[];this.append(...nodes) }
  remove(){this.parent.children=this.parent.children.filter(n=>n!==this);this.parent=null}
  setAttribute(key,value){this.attrs[key]=String(value)}
  get lastChild(){return this.children.at(-1)}
  get isConnected(){return this===document.body||Boolean(this.parent?.isConnected)}
  focus(){document.activeElement=this}
  getBoundingClientRect(){return {left:0,right:100,top:0,bottom:100}}
  scrollTo(){}
  showModal(){this.open=true;this.children[0].lastChild.focus()}
  close(){this.open=false;queueMicrotask(()=>{this.onclose?.();this.dispatchEvent(new Event('close'))})}
}
globalThis.window={TAKAMA_SOURCE:{host(){},readToken(){}}}
globalThis.document={
  createElement:tag=>new Element(tag),
  createElementNS:(_,tag)=>new Element(tag),
  body:new Element('body'),
  querySelector:()=>new Element('dialog')
}
globalThis.matchMedia=()=>({matches:true})
const {diagram}=await import('../diagram.js')
const {steps}=await import('../diagram-model.js')
const all=root=>[root,...root.children.flatMap(all)]
const titled=(root,title)=>all(root).find(e=>e.title===title)

test('stage keyboard navigation, diagram zoom, and Ask share the selected step without editing the diagram',async()=>{
  const node={id:'flow',title:'Review',w:410,h:260,items:['Publish','Draft','Review\nwith lead'],
    links:[{from:1,to:2,text:'ready'},{from:2,to:0},{from:0,to:1}]}
  const original=structuredClone(node)
  const box=new Element('div')
  document.body.append(box)
  const quoted=[]
  const dispose=diagram(box,node,{say:(...args)=>quoted.push(args)})
  const spots=all(box).filter(e=>e.attrs.role==='button')
  assert.deepEqual(spots.map(e=>e.attrs.tabindex),['0','-1','-1'])
  assert.deepEqual(steps(3,node.links),[0,1,2])
  const key=name=>({key:name,preventDefault(){},stopPropagation(){}})
  spots[0].onkeydown(key('End'))
  assert.equal(document.activeElement,spots[2])
  assert.equal(spots[2].attrs.tabindex,'0')
  spots[2].onkeydown(key('Enter'))
  const reader=document.body.lastChild
  assert.equal(reader.open,true)
  assert.equal(titled(reader,'Next step').disabled,true)
  assert.ok(all(reader).some(e=>e.textContent==='From Draft · ready'))
  await titled(reader,'100%').onclick()
  assert.equal(titled(reader,'100%').attrs['aria-pressed'],'true')
  assert.match(all(reader).find(e=>e.attrs.viewBox&&e.style.width).style.width,/px$/)
  await titled(reader,'Ask about this step').onclick()
  assert.deepEqual(quoted,[[`> Review\n> with lead\n\nAbout step 3 in “Review”, `,['flow']]])
  assert.equal(document.activeElement,spots[2])
  assert.equal(reader.isConnected,false)
  assert.deepEqual(node,original)
  await titled(box,'Open diagram').onclick()
  const reopened=document.body.lastChild
  dispose()
  assert.equal(reopened.isConnected,false)
})
