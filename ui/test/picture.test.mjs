// Tests of the picture editor's maths, ui/picture.js.
import test from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'

const source=(await readFile(new URL('../picture.js',import.meta.url),'utf8')).replace(/^import .*$/gm,'')
const m=await import('data:text/javascript,'+encodeURIComponent(source))

// A picture from rows of letters, one letter a color.
const COLORS={r:[255,0,0,255],g:[0,255,0,255],b:[0,0,255,255],k:[0,0,0,255],t:[0,0,0,0],w:[250,250,250,255],n:[200,200,200,255]}
const make=rows=>({w:rows[0].length,h:rows.length,data:Uint8ClampedArray.from(rows.join('').split('').flatMap(c=>COLORS[c]))})
const area=mask=>Array.from(mask).filter(Boolean).length

test('an area is the connected run of similar colour, and nothing past a different one',()=>{
  const p=make(['rrkrr','rrkrr','rrkrr'])
  const mask=m.floodFill(p.data,p.w,p.h,0,0,10)
  assert.equal(area(mask),6)
  assert.equal(mask[3],0, 'the same colour past a wall is another area')
  assert.equal(area(m.floodFill(p.data,p.w,p.h,2,1,0)),3)
  assert.equal(area(m.floodFill(p.data,p.w,p.h,9,9,10)),0)
})
test('a wider match joins close colours; the widest takes everything',()=>{
  const p=make(['wwnn'])
  assert.equal(area(m.floodFill(p.data,p.w,p.h,0,0,0)),2)
  assert.equal(area(m.floodFill(p.data,p.w,p.h,0,0,40)),4)
  assert.equal(area(m.floodFill(make(['rgbk']).data,4,1,0,0,100)),4)
})
test('a snake of one colour is filled whole, and a big picture is quick',()=>{
  const p=make(['rrrrr','kkkkr','rrrrr','rkkkk','rrrrr'])
  assert.equal(area(m.floodFill(p.data,5,5,0,0,5)),5+1+5+1+5)
  const big=new Uint8ClampedArray(4000*4000*4).fill(120)
  const at=Date.now()
  assert.equal(area(m.floodFill(big,4000,4000,10,10,20)),4000*4000)
  assert.ok(Date.now()-at<4000,'took '+(Date.now()-at)+' ms')
})
test('a loop becomes a mask, whichever way it is drawn',()=>{
  const square=[[1,1],[4,1],[4,4],[1,4]]
  assert.equal(area(m.polygonMask(square,6,6)),9)
  assert.equal(area(m.polygonMask([...square].reverse(),6,6)),9)
  assert.equal(area(m.polygonMask([[0,0],[5,5]],6,6)),0)
  assert.equal(area(m.polygonMask([[-5,-5],[50,-5],[50,50],[-5,50]],6,6)),36)
})
test('areas join, shrink, replace and invert',()=>{
  const a=Uint8Array.from([255,255,0,0]), b=Uint8Array.from([0,255,255,0])
  assert.deepEqual([...m.combine(a,b,'add')],[255,255,255,0])
  assert.deepEqual([...m.combine(a,b,'sub')],[255,0,0,0])
  assert.deepEqual([...m.combine(a,b,'replace')],[0,255,255,0])
  assert.equal(m.combine(a,a,'sub'),null,'nothing left is no area')
  assert.deepEqual([...m.invertMask(a,4)],[0,0,255,255])
  assert.equal(m.invertMask(Uint8Array.from([255,255]),2),null)
  assert.deepEqual([...m.invertMask(null,2)],[255,255])
})
test('delete takes the area away; keep takes everything else away; the original array stays',()=>{
  const p=make(['rg'])
  const mask=Uint8Array.from([255,0])
  const gone=m.clearWhere(p.data,mask,false), kept=m.clearWhere(p.data,mask,true)
  assert.deepEqual([gone[3],gone[7]],[0,255])
  assert.deepEqual([kept[3],kept[7]],[255,0])
  assert.equal(p.data[3],255)
  assert.ok(m.hasTransparency(gone)&&!m.hasTransparency(p.data))
})
test('colour: neutral changes nothing, light and warmth move the right way, a mask holds the rest',()=>{
  const p=make(['nk'])
  assert.deepEqual([...m.adjustPixels(p.data,m.NEUTRAL)],[...p.data])
  const lighter=m.adjustPixels(p.data,{...m.NEUTRAL,light:50})
  assert.ok(lighter[0]>200&&lighter[0]<=255)
  const darker=m.adjustPixels(p.data,{...m.NEUTRAL,light:-50})
  assert.ok(darker[0]<200)
  const warm=m.adjustPixels(p.data,{...m.NEUTRAL,warmth:60})
  assert.ok(warm[0]>warm[2],'warmer is redder than bluer')
  const cool=m.adjustPixels(p.data,{...m.NEUTRAL,warmth:-60})
  assert.ok(cool[2]>cool[0])
  const grey=m.adjustPixels(make(['r']).data,{...m.NEUTRAL,saturation:-100})
  assert.ok(Math.abs(grey[0]-grey[1])<2&&Math.abs(grey[1]-grey[2])<2)
  const lift=m.adjustPixels(make(['k']).data,{...m.NEUTRAL,shadows:80})
  assert.ok(lift[0]>20)
  const only=m.adjustPixels(make(['nn']).data,{...m.NEUTRAL,light:50},Uint8Array.from([255,0]))
  assert.ok(only[0]>200&&only[4]===200,'the second pixel is outside the area')
  assert.equal(only[3],255)
  assert.ok(m.isNeutral(m.NEUTRAL)&&!m.isNeutral({...m.NEUTRAL,warmth:1}))
})
test('mirror, flip and turn keep every pixel',()=>{
  const p=make(['rg','bk'])
  const rows=d=>[0,1].map(y=>[0,1].map(x=>'rgbk'[
    COLORS.r.every((v,k)=>d[(y*2+x)*4+k]===v)?0:COLORS.g.every((v,k)=>d[(y*2+x)*4+k]===v)?1:COLORS.b.every((v,k)=>d[(y*2+x)*4+k]===v)?2:3
  ]).join(''))
  assert.deepEqual(rows(m.flip(p.data,2,2,4,'x')),['gr','kb'])
  assert.deepEqual(rows(m.flip(p.data,2,2,4,'y')),['bk','rg'])
  assert.deepEqual(rows(m.turn(p.data,2,2,4)),['br','kg'])
  const wide=Uint8Array.from([1,2,3,4,5,6]) // 3 wide, 2 tall
  assert.deepEqual([...m.turn(wide,3,2,1)],[4,1,5,2,6,3])
  assert.deepEqual([...m.flip(m.flip(wide,3,2,1,'x'),3,2,1,'x')],[...wide])
  let t=wide
  for(let i=0;i<4;i++) t=m.turn(t,i%2?2:3,i%2?3:2,1)
  assert.deepEqual([...t],[...wide],'four turns come home')
})
test('a crop box is whole pixels inside the picture, whichever corner it started from',()=>{
  assert.deepEqual(m.cropBounds([2.4,3.6],[7.2,1.1],10,10),{x:2,y:1,w:6,h:3})
  assert.deepEqual(m.cropBounds([8,8],[30,40],10,10),{x:8,y:8,w:2,h:2})
  assert.equal(m.cropBounds([3,3],[3,9],10,10),null)
  assert.equal(m.cropBounds([-5,-5],[-1,-1],10,10),null)
  const wide=Uint8Array.from([1,2,3,4,5,6,7,8,9])
  assert.deepEqual([...m.cropData(wide,3,3,1,{x:1,y:1,w:2,h:2})],[5,6,8,9])
})
test('the undo list keeps 15 steps at most and stays within its bytes',()=>{
  const snap=n=>({data:new Uint8ClampedArray(100),mask:null,n})
  const state={past:Array.from({length:20},(_,i)=>snap(i)),cur:snap(99),future:[]}
  m.trim(state)
  assert.equal(state.past.length,15)
  assert.equal(state.past[0].n,5,'the oldest go first')
  m.trim(state,15,350)
  assert.equal(state.past.length,2,'350 bytes holds the current picture and two before it')
  const shared=new Uint8ClampedArray(100), same={past:[{data:shared},{data:shared}],cur:{data:shared},future:[]}
  assert.equal(m.bytesOf([...same.past,same.cur]),100,'steps that share pixels count once')
})
test('the summary says what was done',()=>{
  assert.equal(m.summarize(['mirrored','erased an area','warmer','warmer']),'Mirrored, erased an area, warmer')
  assert.equal(m.summarize([]),'Edited')
  assert.deepEqual(m.adjustWords({...m.NEUTRAL,warmth:20,light:-5}),['darker','warmer'])
  assert.equal(m.fitScale(800,600,4000,3000)<.21,true)
  assert.equal(m.fitScale(800,600,100,50),3)
})
