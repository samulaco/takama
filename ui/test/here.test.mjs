// Tests of who is on a canvas now, ui/here.js.
import test from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import {doing,working} from '../crew-model.js'
const source=fs.readFileSync(new URL('../here.js',import.meta.url),'utf8')
const body=source.slice(source.indexOf('const RECENT'),source.indexOf('export function hereRow')).replaceAll('export function','function')
const presence=new Function('doing','working','when',body+';return {presence,companyOf}')(doing,working,()=>'3:48 AM').presence
const now=Date.parse('2026-12-15T10:00:00Z'), a={id:'a',state:'idle',busy:true,looking:{board:'w',at:'2026-12-15T09:58:00Z',making:false}}
test('someone is here while they work and their attention is on this canvas',()=>{
  const at=(agent,board='w')=>presence({...a,...agent},{board,needs:new Set(),now})
  assert.deepEqual([at({}).here,at({}).text],[true,'Reading this canvas'])
  assert.equal(at({looking:{...a.looking,making:true}}).text,'Working on this canvas')
  assert.equal(at({},'other').here,false)
  assert.equal(at({busy:false}).here,false)
  assert.equal(at({looking:{...a.looking,at:'2026-12-15T09:40:00Z'}}).here,false)
  assert.equal(at({looking:null}).text,'Working')
})
test('what they changed last is said in plain words',()=>{
  assert.equal(presence({...a,busy:false,looking:null},{board:'w',needs:new Set(),now,last:{at:'x'}}).text,'Ready · changed something here at 3:48 am')
})

const companyOf=new Function('doing','working','when',body+';return companyOf')(doing,working,()=>'')
test('only whoever is at work keeps a pointer on the board, and it says what they are doing',()=>{
  const at=(id,more)=>({id,name:id,world:'w',state:'idle',busy:true,doing:{text:'Cutting video'},...more})
  const agents=[at('cut'),at('rest',{busy:false}),at('away',{world:'x'}),at('gone',{state:'stopped'}),at('held',{waiting_on:'Mara'}),
    at('reads',{looking:{board:'w',at:new Date().toISOString()}})]
  assert.deepEqual(companyOf({agents},'w','w').map(a=>[a.id,a.text,a.here]),[['cut','Cutting video',false],['reads','Cutting video',true]])
  assert.deepEqual(companyOf({agents},'w','w',['away']).map(a=>a.id),['away'])
})
