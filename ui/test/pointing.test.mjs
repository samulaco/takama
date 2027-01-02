// Tests of ui/pointing-model.js: which words in a message point at a piece.
import test from 'node:test'
import assert from 'node:assert/strict'
import {findNames,nameOf} from '../pointing-model.js'

const t=(name,more={})=>({id:name,name,...more}), hits=(text,all)=>findNames(text,all).map(f=>text.slice(f.start,f.end))
test('a short name points only in quotes, a longer one or a file on its own',()=>{
  const all=[t('Opening'),t('One light'),t('take-2.html')]
  assert.deepEqual(hits('The opening uses one light from take-2.html',all),['one light','take-2.html'])
  assert.deepEqual(hits('See “Opening” and "Opening".',all),['Opening','Opening'])
  assert.deepEqual(hits('someone lightly',all),[])
})
test('the longest name wins and nothing overlaps',()=>{
  assert.deepEqual(hits('A crossing has four beats',[t('four beats'),t('A crossing has four beats')]),['A crossing has four beats'])
})
test('pieces elsewhere need quotes, and text that changes length in lower case is left alone',()=>{
  assert.deepEqual(hits('A crossing has four beats',[t('A crossing has four beats',{quotedOnly:true})]),[])
  assert.deepEqual(hits('İ “Opening”',[t('Opening')]),[])
})
test('a name is its title, its file or its first line',()=>{
  assert.equal(nameOf({kind:'note',text:'Four beats.\nDark'}),'Four beats')
  assert.equal(nameOf({kind:'file',path:'a/take-1.mp4'}),'take-1.mp4')
  assert.equal(nameOf({kind:'callout',text:'Open on the dark'}),'')
  assert.equal(nameOf({kind:'note',text:'x'.repeat(90)}),'')
})
