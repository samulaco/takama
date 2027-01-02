// Tests of the day the page last opened: the first time on a day, later that day, the next day, and a store that fails.
import test from 'node:test'
import assert from 'node:assert/strict'
import {firstToday} from '../opening.js'

const store=()=>{const kept=new Map();return {getItem:k=>kept.has(k)?kept.get(k):null,setItem:(k,v)=>kept.set(k,String(v))}}

test('the first opening of a day is the first, and the next ones are not',()=>{
  const kept=store(), morning=new Date(2026,11,26,9,0), night=new Date(2026,11,26,23,59)
  assert.equal(firstToday(kept,morning),true)
  assert.equal(firstToday(kept,morning),false)
  assert.equal(firstToday(kept,night),false)
})

test('the next day starts again',()=>{
  const kept=store()
  firstToday(kept,new Date(2026,11,26,23,59))
  assert.equal(firstToday(kept,new Date(2026,11,27,0,1)),true)
  assert.equal(firstToday(kept,new Date(2026,11,27,0,2)),false)
})

test('a store that cannot be read or written counts as a first time, every time',()=>{
  const broken={getItem(){throw Error('no')},setItem(){throw Error('no')}}
  assert.equal(firstToday(broken),true)
  assert.equal(firstToday(broken),true)
  const full={getItem:()=>null,setItem(){throw Error('full')}}
  assert.equal(firstToday(full),true)
  assert.equal(firstToday(undefined),true)
})
