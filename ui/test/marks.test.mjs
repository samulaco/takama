// Tests of the plain functions in ui/marks.js, the PDF editor.
import test from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'

const source=(await readFile(new URL('../marks.js',import.meta.url),'utf8')).replace(/^import .*$/gm,'')
const {boxOf,shift,tones}=await import('data:text/javascript,'+encodeURIComponent(source))

test('a box is the same whichever corner it started from',()=>{
  const want=[.2,.1,.3,.4].map(n=>n.toFixed(3))
  for(const [a,b] of [[[.2,.1],[.5,.5]],[[.5,.5],[.2,.1]],[[.5,.1],[.2,.5]]]) assert.deepEqual(boxOf(a,b).map(n=>n.toFixed(3)),want)
})
test('a moved mark stays whole and on its page',()=>{
  assert.deepEqual(shift({rect:[.5,.5,.25,.25]},.9,-.9).rect,[.75,0,.25,.25])
  assert.deepEqual(shift({points:[[.25,.25],[.5,.75]]},.75,.75).points,[[.75,.5],[1,1]])
  assert.deepEqual(shift({points:[[.25,.25],[.5,.75]]},-.75,-.75).points,[[0,0],[.25,.5]])
})
test('new words take the paper and ink already there',()=>{
  const pixels=(...runs)=>new Uint8ClampedArray(runs.flatMap(([n,c])=>Array(n).fill([...c,255]).flat()))
  assert.deepEqual(tones(pixels([900,[180,181,180]],[60,[26,25,25]],[40,[100,100,100]])),{paper:'#b4b5b4',ink:'#1a1919'})
  assert.deepEqual(tones(pixels([900,[10,12,18]],[60,[240,240,240]])),{paper:'#0a0c12',ink:'#f0f0f0'})
  assert.equal(tones(pixels([900,[255,255,255]])).ink,'#000000','empty paper still gets readable ink')
  assert.equal(tones(pixels([900,[10,10,10]])).ink,'#ffffff')
})
