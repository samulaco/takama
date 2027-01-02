// Tests of ui/mood-model.js: a project's colors, light and voice.
import test from 'node:test'
import assert from 'node:assert/strict'
import {dress} from '../mood-model.js'

test('a mood becomes three safe colors, a light and a voice',()=>{
  assert.deepEqual(dress({sky:['#d98a4e','#1c3f7a'],light:'right',voice:'serif'}),{colors:['#d98a4e','#1c3f7a','#1c3f7a'],light:'right',voice:'serif'})
  assert.deepEqual(dress(null),{colors:null,light:'below',voice:'sans'})
  assert.deepEqual(dress({sky:['url(x)'],light:'x',voice:'y'}),{colors:null,light:'below',voice:'sans'})
})
