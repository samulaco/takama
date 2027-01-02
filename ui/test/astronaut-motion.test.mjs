// Tests of the astronaut's motion in ui/astronaut.js.
import test from 'node:test'
import assert from 'node:assert/strict'
import {stepMotion,stepFloat,still,landSquash} from '../astronaut.js'

const run=(m,target,seconds,resting=false,t0=0)=>{
  for(let t=0;t<seconds;t+=1/60)stepMotion(m,target,1/60,t0+t,resting)
  return m
}

test('walking eases the stride in and advances about two steps a second',()=>{
  const m=still(), target={walking:true}
  run(m,target,.1)
  assert.ok(m.stride>0&&m.stride<1)
  let turns=0,prev=m.walk
  for(let t=0;t<2;t+=1/60){stepMotion(m,target,1/60,t,false);if(m.walk<prev)turns++;prev=m.walk}
  assert.equal(turns,2)
  assert.ok(m.stride>.95)
})

test('stopping settles the stride and the phase stops moving',()=>{
  const m=run(still(),{walking:true},1)
  run(m,{walking:false},2,false,1)
  assert.ok(m.stride<.02)
  const phase=m.walk
  run(m,{walking:false},.5,false,3)
  assert.equal(m.walk,phase)
})

test('crouch follows its target and a boolean-ish value is clamped',()=>{
  const m=run(still(),{crouch:1},1)
  assert.ok(m.crouch>.95&&m.crouch<=1)
  run(m,{crouch:5},1)
  assert.ok(m.crouch<=1)
  run(m,{crouch:0},1.5,false,1)
  assert.ok(m.crouch<.02)
})

test('land triggers one squash that clears itself',()=>{
  const m=still(), target={land:true}
  stepMotion(m,target,1/60,0,false)
  assert.equal(target.land,false)
  let peak=0
  for(let t=1/60;t<1.5;t+=1/60){stepMotion(m,target,1/60,t,false);peak=Math.max(peak,m.squash)}
  assert.ok(peak>.5)
  assert.equal(m.squash,0)
})

test('landSquash presses down fast and rebounds',()=>{
  assert.equal(landSquash(-1),0)
  assert.ok(landSquash(.07)>.99)
  assert.ok(landSquash(.4)<.3)
})

test('asleep breathes slower and hangs the head',()=>{
  const asleep=still()
  const count=(resting)=>{
    const m=still();let crossings=0,prev=m.breathe
    for(let t=0;t<20;t+=1/60){stepMotion(m,{},1/60,t,resting);if(prev<.5&&m.breathe>=.5)crossings++;prev=m.breathe}
    return {crossings,nod:m.nod}
  }
  const a=count(false), s=count(true)
  assert.ok(s.crossings<a.crossings)
  assert.ok(s.nod>.5)
  assert.ok(Math.abs(a.nod)<.4)
})

test('look follows the target within range',()=>{
  const m=run(still(),{look:.6,walking:true},1.5)
  assert.ok(m.look>.3&&m.look<=1)
})

test('feet keep the pace they are given, and he turns to a side and back',()=>{
  const turns=pace=>{
    const m=run(still(),{walking:true,pace},1)
    let n=0,prev=m.walk
    for(let t=0;t<4;t+=1/60){stepMotion(m,{walking:true,pace},1/60,t,false);if(m.walk<prev)n++;prev=m.walk}
    return n
  }
  assert.ok(turns(3)>turns(1)*2)
  const m=run(still(),{face:-1},2)
  assert.ok(m.face<-.95)
  run(m,{face:0},3,false,2)
  assert.ok(Math.abs(m.face)<.02)
})

test('floating never repeats itself, stays near, and the limbs follow the body late',()=>{
  const m=still(), seen=[]
  for(let i=0;i<60*180;i++){stepFloat(m,1/60,i/60);if(i>600&&i%30===0)seen.push([m.fl.x,m.fl.y,m.fl.roll,m.fl.pitch,...m.fl.limbs])}
  assert.ok(m.fl.on>.99)
  assert.ok(seen.flat().every(v=>Number.isFinite(v)&&Math.abs(v)<2.4))
  const off=lag=>{let d=0,n=0;for(let i=0;i+lag<seen.length;i++){d+=Math.abs(seen[i][1]-seen[i+lag][1]);n++}return d/n}
  for(let lag=6;lag<=120;lag++)assert.ok(off(lag)>.05,'repeats after '+lag/2+' s')
  const step=seen.slice(1).map((s,i)=>Math.abs(s[1]-seen[i][1]))
  assert.ok(Math.max(...step)<.3,'never jumps')
})
test('a nudge moves him and he comes to rest; standing up ends the float',()=>{
  const run=push=>{const m=still();for(let i=0;i<60*4;i++)stepFloat(m,1/60,i/60,true,i<40?push:[0,0]);return m}
  assert.ok(run([1,0]).fl.vl.every(Number.isFinite))
  const a=still(), b=still()
  for(let i=0;i<60;i++){stepFloat(a,1/60,i/60,true,[1,0]);stepFloat(b,1/60,i/60,true,[0,0])}
  assert.ok(a.fl.x>b.fl.x+.05)
  for(let i=0;i<60*6;i++)stepFloat(a,1/60,10+i/60,false)
  assert.ok(a.fl.on<.01)
})
