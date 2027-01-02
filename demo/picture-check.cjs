// Checks the picture editor end to end in a real browser, on the disposable demo it starts itself.
// From the folder with start.py: NODE_PATH=<playwright> PYTHON_BIN=<python> node demo/picture-check.cjs
// AKI_EVIDENCE=<folder> keeps a screenshot of each step.
const fs=require('node:fs')
const path=require('node:path')
const zlib=require('node:zlib')
const crypto=require('node:crypto')
const assert=require('node:assert/strict')
const {check}=require('./check_kit.cjs')
const shots=process.env.AKI_EVIDENCE

// A 480 x 320 test picture: blue sky, green ground, a red square and a yellow bar, all opaque.
function testPng(){
  const w=480, h=320, raw=Buffer.alloc((w*4+1)*h)
  for(let y=0;y<h;y++){
    raw[y*(w*4+1)]=0
    for(let x=0;x<w;x++){
      let c=y<200?[90,150,230]:[70,150,90]
      if(x>=60&&x<160&&y>=60&&y<160) c=[220,60,50]
      if(x>=260&&x<440&&y>=230&&y<260) c=[240,200,60]
      raw.set([...c,255],y*(w*4+1)+1+x*4)
    }
  }
  const crcTable=Array.from({length:256},(_,n)=>{let c=n;for(let k=0;k<8;k++)c=c&1?0xedb88320^(c>>>1):c>>>1;return c>>>0})
  const crc=buf=>{let c=0xffffffff;for(const b of buf)c=crcTable[(c^b)&255]^(c>>>8);return (c^0xffffffff)>>>0}
  const chunk=(kind,data)=>{
    const head=Buffer.alloc(4), tail=Buffer.alloc(4), body=Buffer.concat([Buffer.from(kind),data])
    head.writeUInt32BE(data.length)
    tail.writeUInt32BE(crc(body))
    return Buffer.concat([head,body,tail])
  }
  const ihdr=Buffer.alloc(13)
  ihdr.writeUInt32BE(w,0)
  ihdr.writeUInt32BE(h,4)
  ihdr.set([8,6,0,0,0],8)
  return Buffer.concat([Buffer.from([0x89,0x50,0x4e,0x47,0x0d,0x0a,0x1a,0x0a]),chunk('IHDR',ihdr),chunk('IDAT',zlib.deflateSync(raw)),
    chunk('IEND',Buffer.alloc(0))])
}
const sha=file=>crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex')
function find(dir,name){
  for(const e of fs.readdirSync(dir,{withFileTypes:true})){
    const p=path.join(dir,e.name)
    if(e.isDirectory()){const hit=find(p,name);if(hit)return hit}
    else if(e.name===name)return p
  }
}

check({context:{viewport:{width:1360,height:850}},timeout:10500,prefix:'picture-',
  before({page}){
    page.on('dialog',d=>d.accept())
  }
},async({page,at,click,shot,root})=>{
  const tap=name=>page.locator('#sheet').getByRole('button',{name,exact:true}).first().click()
  await page.waitForTimeout(1500)
  await click('Worlds')
  await at('[title="Night Ferry"]').click()
  await click('Conversation')
  await page.waitForTimeout(1200)
  const original=testPng()
  await at('.board-area').evaluate((node,b64)=>{
    const transfer=new DataTransfer()
    transfer.items.add(new File([Uint8Array.from(atob(b64),v=>v.charCodeAt(0))],'harbour.png',{type:'image/png'}))
    node.dispatchEvent(new DragEvent('drop',{bubbles:true,clientX:730,clientY:430,dataTransfer:transfer}))
  },original.toString('base64'))
  const item=page.locator('.tb-item').filter({hasText:'harbour.png'}).first()
  await item.locator('[title="Open file"]').click()
  const file=find(root,'harbour.png')
  assert(file,'the dropped picture is in the project')
  const before=sha(file)
  await tap('Edit picture')
  const board=at('.pic-board')
  await board.waitFor()
  await page.waitForFunction(()=>document.querySelector('.pic-view')?.width===480)
  await shot('1-open')
  const box=await board.boundingBox()
  const at2=(x,y)=>[box.x+x/480*box.width,box.y+y/320*box.height]
  const pixel=(x,y)=>page.evaluate(([x,y])=>Array.from(document.querySelector('.pic-view').getContext('2d').getImageData(x,y,1,1).data),[x,y])
  const names=await page.evaluate(()=>[...document.querySelectorAll('#sheet button')].map(b=>(b.getAttribute('aria-label')||b.textContent||'').trim()))
  for(const need of ['Select','Lasso','Brush','Erase','Crop','Mirror','Flip','Turn','Undo','Redo','Save new version'])
    assert(names.includes(need),'a button called '+need+' in '+names.join('|'))
  assert.equal(await page.evaluate(()=>[...document.querySelectorAll('#sheet button')]
    .filter(b=>!(b.getAttribute('aria-label')||b.textContent||'').trim()).length),0,'every button has a name')
  assert(await at('#sheet [title="Save new version"]').isDisabled(),'nothing to save yet')

  // -- selecting by color -------------------------------------------------------------------------
  await page.mouse.click(...at2(300,30))
  await page.waitForSelector('.pic-mark:not([hidden])')
  await shot('2-sky-picked')
  await at('#sheet').getByRole('button',{name:'Main',exact:true}).click()
  await at('.dock').waitFor()
  await click('Worlds')
  await at('[title="Night Ferry"]').click()
  await click('Conversation')
  await page.waitForSelector('#sheet .pic-mark:not([hidden])')
  assert(await item.isVisible(),'the canvas and picture selection survive a visit to Main and Worlds')
  const withKey=async(key,fn)=>{await page.keyboard.down(key);await fn();await page.keyboard.up(key)}
  await withKey('Shift',()=>page.mouse.click(...at2(300,280)))
  await withKey('Alt',()=>page.mouse.click(...at2(300,280)))

  // -- deleting an area ---------------------------------------------------------------------------
  await shot('2b-before-delete')
  await tap('Delete area')
  await shot('3-sky-deleted')
  assert.equal((await pixel(300,30))[3],0,'the sky is see-through')
  assert.equal((await pixel(300,280))[3],255,'the ground stays')
  await at('#sheet [title="Undo"]').click()
  assert.equal((await pixel(300,30))[3],255,'undo brings the sky back')
  if(shots) await page.screenshot({path:path.join(shots,'picture-tools-row.png'),clip:{x:880,y:85,width:380,height:50}})
  await at('#sheet [title="Redo"]').click()
  assert.equal((await pixel(300,30))[3],0)
  assert(await at('#sheet [title="Undo"]').isEnabled())

  // -- the lasso ----------------------------------------------------------------------------------
  await tap('Lasso')
  await page.mouse.move(...at2(50,50))
  await page.mouse.down()
  for(const [x,y] of [[170,50],[170,170],[50,170],[50,52]]) await page.mouse.move(...at2(x,y),{steps:6})
  await page.mouse.up()
  await shot('4-lasso')
  await tap('Invert')
  await tap('Invert')
  await page.keyboard.press('Escape')
  assert(await page.locator('#sheet[open]').count(),'Escape cleared the area and left the sheet open')
  assert.equal(await page.locator('.pic-mark').evaluate(m=>m.hidden),true)

  // -- the brush ----------------------------------------------------------------------------------
  await tap('Select')
  await page.mouse.click(...at2(100,100))
  await tap('Brush')
  await page.locator('.pic-color').evaluate(i=>{i.value='#00ffcc';i.dispatchEvent(new Event('input',{bubbles:true}))})
  await page.keyboard.press(']')
  await page.keyboard.press('[')
  await page.mouse.move(...at2(20,110))
  await page.mouse.down()
  await page.mouse.move(...at2(240,110),{steps:12})
  await page.mouse.up()
  const inside=await pixel(100,110), outside=await pixel(200,110)
  assert(inside[1]>200&&inside[0]<60,'paint inside the area: '+inside)
  assert.equal(outside[3],0,'no paint outside the area (the sky was deleted): '+outside)
  await shot('5-brush-in-area')

  // -- erasing ------------------------------------------------------------------------------------
  await tap('Erase')
  await page.mouse.move(...at2(100,125))
  await page.mouse.down()
  await page.mouse.move(...at2(100,230),{steps:14})
  await page.mouse.up()
  assert((await pixel(100,125))[3]<30,'rubbed out inside the area')
  assert.equal((await pixel(100,222))[3],255,'the ground outside the area is untouched')
  await page.keyboard.press('Escape')

  // -- color changes ------------------------------------------------------------------------------
  const warm=at('#sheet input[aria-label="Warmth"]')
  const lightBefore=await pixel(300,280)
  await warm.fill('80')
  await warm.dispatchEvent('input')
  await page.waitForTimeout(200)
  const lit=await pixel(300,280)
  assert(lit[0]>lightBefore[0]&&lit[2]<lightBefore[2],'preview is warmer: '+lightBefore+' -> '+lit)
  await shot('6-colour')
  await tap('Apply')

  // -- mirror, flip, turn, crop -------------------------------------------------------------------
  const mirrored=await pixel(100,100)
  await tap('Mirror')
  assert.notDeepEqual(await pixel(100,100),mirrored,'mirrored')
  await tap('Flip')
  await tap('Turn')
  assert.equal(await at('.pic-view').evaluate(c=>[c.width,c.height].join('x')),'320x480','turned')
  await shot('7-turned')
  await tap('Crop')
  const b2=await board.boundingBox()
  await page.mouse.move(b2.x+b2.width*.1,b2.y+b2.height*.1)
  await page.mouse.down()
  await page.mouse.move(b2.x+b2.width*.6,b2.y+b2.height*.5,{steps:8})
  await page.mouse.up()
  await shot('8-crop')
  // a color change that waits for Apply is kept by the crop
  await at('#sheet input[aria-label="Light"]').fill('30')
  await tap('Crop to this')
  const size=await at('.pic-view').evaluate(c=>[c.width,c.height])
  assert(size[0]<=170&&size[0]>=150&&size[1]<=200&&size[1]>=180,'cropped to '+size)

  // -- zoom ---------------------------------------------------------------------------------------
  const small=(await board.boundingBox()).width
  await page.keyboard.down('Control')
  await page.mouse.move(b2.x+60,b2.y+60)
  await page.mouse.wheel(0,-400)
  await page.keyboard.up('Control')
  await page.waitForTimeout(150)
  assert((await board.boundingBox()).width>small*1.3,'zoomed in')
  await shot('9-zoomed')

  // -- closing keeps the work ---------------------------------------------------------------------
  await at('#sheet [title="Close"]').click()
  await item.locator('[title="Open file"]').click()
  await tap('Continue editing')
  await board.waitFor()
  await page.waitForFunction(([w,h])=>{const v=document.querySelector('.pic-view');return v&&v.width===w&&v.height===h},size)

  // -- saving -------------------------------------------------------------------------------------
  await tap('Save new version')
  const note=at('textarea[placeholder="What should change?"]')
  await note.waitFor()
  const text=await note.inputValue()
  for(const word of ['harbour.png','harbour-v2.png','Deleted an area','painted','erased','warmer','lighter','mirrored','turned',
    'cropped']) assert(text.includes(word)||text.includes(word[0].toUpperCase()+word.slice(1)),'summary names '+word+': '+text)
  await shot('10-saved')
  const made=find(root,'harbour-v2.png')
  assert(made,'harbour-v2.png beside the original')
  assert.equal(path.dirname(made),path.dirname(file))
  assert.equal(sha(file),before,'the original is byte for byte the same')
  const bytes=fs.readFileSync(made)
  assert.equal(bytes.subarray(1,4).toString(),'PNG')
  assert.equal(bytes.readUInt32BE(16),size[0])
  assert.equal(bytes.readUInt32BE(20),size[1])
  assert.equal(bytes[25],6,'colour type 6: it has transparency')
  await at('#sheet button[title="Send"]').click()
  await note.waitFor({state:'detached'})
  await at('#sheet img.media').waitFor()
  await page.waitForFunction(()=>{const i=document.querySelector('#sheet img.media');return i&&i.complete&&i.naturalWidth>0})
  await shot('11-new-version-opens')

  // -- a small display ----------------------------------------------------------------------------
  await page.setViewportSize({width:375,height:812})
  await page.emulateMedia({reducedMotion:'reduce'})
  await tap('Edit picture')
  await board.waitFor()
  await page.mouse.click(...(await (async()=>{const b=await board.boundingBox();return [b.x+b.width*.5,b.y+b.height*.2]})()))
  await shot('12-small')
  assert(await at('#sheet').evaluate(d=>d.scrollWidth<=d.clientWidth+1),'nothing sticks out sideways')
  for(const q of ['.pic-board','.pic-side']){
    const b=await at(q).boundingBox()
    assert(b&&b.width>40&&b.height>40&&b.x>=0&&b.x+b.width<=376,q+' fits a 375 px screen: '+JSON.stringify(b))
  }
  assert.equal(await at('.pic-mark').evaluate(m=>getComputedStyle(m).animationName),'none','no motion when asked for calm')
  await tap('Done')
  console.log('Pick, delete, undo, lasso, brush, erase, colour, mirror, turn, crop, zoom, resume and save passed')
})
