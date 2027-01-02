// Tests of ui/replay-model.js: a canvas's history as scenes.
import test from 'node:test'
import assert from 'node:assert/strict'
import {scenes} from '../replay-model.js'

const n=(id,more={})=>({id,kind:'note',text:id,...more}), at=s=>new Date(Date.UTC(2026,11,15,9,0,s)).toISOString()
test('Robin saving several times in one go is one scene, each agent step is its own',()=>{
  const s=scenes({start:[n('a')],steps:[
    {at:at(0),changed:[n('b')],order:['a','b']},{at:at(20),changed:[n('b',{x:9})]},
    {at:at(30),by:'d',note:'A palette',changed:[n('p')],order:['a','b','p']},{at:at(32),by:'d',note:'Warmer',changed:[n('p',{w:2})]},
    {at:at(40),changed:[],order:['b','p']},{at:at(400),changed:[n('b',{x:1})]}]})
  assert.deepEqual(s.map(v=>[v.by,v.said]),[['robin','Added one thing'],['d','A palette'],['d','Warmer'],['robin','Removed one thing'],['robin','Changed one thing']])
  assert.deepEqual(s[0].nodes.map(v=>[v.id,v.x]),[['a',undefined],['b',9]])
  assert.deepEqual(s.at(-1).nodes.map(v=>v.id),['b','p'])
})
test('nothing to play is no scenes',()=>assert.deepEqual(scenes({start:[],steps:[]}),[]))
test('a long stretch of one person is told in parts',()=>{
  const at=s=>new Date(Date.UTC(2026,0,1)+s*1000).toISOString(), node=(id,x=0)=>({id,kind:'note',x,y:0,w:1,h:1})
  const many=scenes({start:[],steps:Array.from({length:20},(_,i)=>({at:at(i*5),changed:[node('n'+i)]}))})
  assert.deepEqual(many.map(s=>s.ids.length),[8,8,4])
  const long=scenes({start:[node('a')],steps:Array.from({length:10},(_,i)=>({at:at(i*60),changed:[node('a',i+1)]}))})
  assert.equal(long.length,3)
})
