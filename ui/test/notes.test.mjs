// Notes: where one stands, how a list is divided, and the places a press or a passage gives.
import test from 'node:test'
import assert from 'node:assert/strict'
import {stateOf,says,sections,on,contained,onPicture,onFrame,passage,find,sendWords} from '../notes-model.js'

const note=(more={})=>({id:'a',n:1,text:'Warmer',sent:null,status:'draft',anchor:{},replies:[],to_names:[],...more})
const answer={from:'agt_1',name:'Night Maker',text:'Done'}

test('a note is a draft, waits, is answered, waits again after your answer, and is done',()=>{
  assert.equal(stateOf(note()),'draft')
  const sent=note({sent:'t',status:'sent',to_names:['Night Maker']})
  assert.deepEqual([stateOf(sent),says(sent)],['sent','Waiting for Night Maker'])
  const answered={...sent,status:'answered',replies:[answer]}
  assert.deepEqual([stateOf(answered),says(answered)],['answered','Night Maker answered'])
  assert.equal(stateOf({...answered,status:'sent',replies:[answer,{from:'robin',text:'Not yet'}]}),'sent')
  assert.equal(stateOf({...answered,status:'resolved'}),'done')
})
test('a passage that is gone does not change where its note stands',()=>{
  assert.equal(stateOf(note({status:'lost'})),'draft')
  assert.equal(stateOf(note({status:'lost',sent:'t',replies:[answer]})),'answered')
})
test('the list starts with what the owner acts on and leaves empty parts out',()=>{
  const list=[note({id:'d',sent:'t',status:'resolved'}),note({id:'w',sent:'t',status:'sent'}),note(),note({id:'x',sent:'t',status:'answered',replies:[answer]})]
  assert.deepEqual(sections(list).map(([title,group])=>[title,group.map(n=>n.id).join()]),[['Answered','x'],['Not sent yet','a'],['Waiting','w'],['Done','d']])
  assert.deepEqual(sections([]),[])
  assert.deepEqual([sendWords(1),sendWords(3)],['Send the note','Send 3 notes'])
})
test('what a note is on is said in a few words',()=>{
  assert.equal(on(note({anchor:{quote:'returns\n at  dawn'}})),'returns at dawn')
  assert.equal(on(note()),'')
  assert.ok(on(note({anchor:{words:'long '.repeat(60)}})).length<=91)
})
test('a press is a pin and a drag a box, inside the picture only',()=>{
  const r=contained(400,300,200,300)
  assert.deepEqual(r,{x:100,y:0,w:200,h:300})
  assert.equal(onPicture(r,{x:40,y:20}),null)
  assert.deepEqual(onPicture(r,{x:200,y:150},{x:203,y:151}),{kind:'pin',x:.5,y:.5})
  const box=onPicture(r,{x:250,y:225},{x:150,y:75})
  assert.deepEqual(box,{kind:'region',x:.25,y:.25,w:.5,h:.5})
  assert.deepEqual(onFrame(r,box),{x:150,y:75,w:100,h:150})
  const past=onPicture(r,{x:250,y:150},{x:900,y:900})
  assert.ok(past.x+past.w<=1&&past.y+past.h<=1)
})
test('a passage is found again by the words before it',()=>{
  const text='The ferry leaves at dusk. The ferry returns at dawn.', start=text.indexOf('ferry',10), a=passage(text,start,start+5)
  assert.equal(a.quote,'ferry')
  const later='New. '+text
  assert.deepEqual(find(later,a),[start+5,start+10])
  assert.deepEqual(find(later,a,[start+5,start+10]),[start+5,start+10])
  assert.equal(find('gone',a),null)
})
