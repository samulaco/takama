// Checks the owner's notes in a real browser: pins on a picture, a page, a passage and a canvas, sending, answers and the list.
// From the folder with start.py: NODE_PATH=<playwright> PYTHON_BIN=<python> node demo/notes-check.cjs
// AKI_EVIDENCE=<folder> keeps a screenshot of each step.
const assert=require('node:assert/strict')
const {check}=require('./check_kit.cjs')
const WIP='Projects/Night Ferry/WIP/'

check({prefix:'notes-',tries:260},async({page,root,url,call,click,until,shot})=>{
  const sheet=page.locator('#sheet'), field=page.locator('.note-card textarea'), pins=page.locator('.note-pins button.note-pin')
  const open=path=>page.evaluate(p=>import('/files.js').then(m=>{m.openFile(p)}),path)
  const comment=()=>sheet.getByRole('button',{name:/^Comment/}).click()
  const notes=async path=>(await call('annotations',path)).result.comments
  const write=async words=>{await field.fill(words);await field.press('Enter');await field.waitFor({state:'detached'})}

  // -- a picture ----------------------------------------------------------------------------------
  const space=await call('space','night-ferry')
  await call('saveSpace',{world:'night-ferry',revision:space.revision,nodes:[
    {id:'n1',kind:'note',x:-260,y:-160,w:300,h:170,text:'The film opens on the lamp.'},
    {id:'p1',kind:'file',x:80,y:-160,w:360,h:240,path:WIP+'Takes/poster-v3.png',title:'poster-v3.png'}]})
  await page.goto(new URL('/space.html?view=canvas&world=night-ferry',url).href)
  await page.waitForSelector('.tb-root')
  const picture=WIP+'Takes/poster-v3.png'
  await open(picture)
  await sheet.locator('img.media').waitFor()
  await comment()
  const box=await sheet.locator('.note-layer').boundingBox(), at=(x,y)=>[box.x+box.width*x,box.y+box.height*y]
  await page.waitForTimeout(700)
  await page.mouse.click(...at(.5,.4))
  await write('The lamp is too bright')
  await page.mouse.move(...at(.42,.55))
  await page.mouse.down()
  await page.mouse.move(...at(.5,.62),{steps:4})
  await page.mouse.move(...at(.6,.75),{steps:4})
  await page.mouse.up()
  await write('More room under the title')
  let kept=await notes(picture)
  assert.deepEqual(kept.map(n=>[n.kind,n.status]),[['pin','draft'],['region','draft']])
  assert.equal(await pins.count(),2)
  await shot('picture')
  await page.keyboard.press('Escape')
  await sheet.waitFor({state:'hidden'})
  console.log('A pin and a box on a picture: passed')

  // -- a page -------------------------------------------------------------------------------------
  const card=WIP+'take-2.html'
  await open(card)
  await sheet.locator('iframe[data-notes]').waitFor()
  await comment()
  await page.waitForTimeout(900)
  await page.mouse.click(...at(.4,.5))
  await write('Larger, and further from the edge')
  kept=await notes(card)
  assert.equal(kept[0].kind,'page')
  assert.ok(kept[0].anchor.x>.1&&kept[0].anchor.x<.9)
  await until(()=>pins.count(),'the page’s pin')
  await shot('page')
  await page.keyboard.press('Escape')
  console.log('A pin on a web page, its own scripts still off: passed')

  // -- a passage ----------------------------------------------------------------------------------
  const words=WIP+'Lookdev notes.md'
  await open(words)
  await sheet.locator('article.prose p').first().waitFor()
  await comment()
  await sheet.locator('article.prose p').first().click()
  await write('Say this in one line')
  kept=await notes(words)
  assert.ok(kept[0].anchor.quote.length>10)
  await until(()=>pins.count(),'the passage’s pin')
  await shot('passage')
  await page.keyboard.press('Escape')
  console.log('A note on a paragraph: passed')

  // -- the canvas ---------------------------------------------------------------------------------
  await click('Comment (C)')
  const thing=await page.locator('.tb-item[data-id=p1]').first().boundingBox()
  await page.mouse.click(thing.x+thing.width*.5,thing.y+thing.height*.5)
  await write('This one first')
  await page.keyboard.press('Escape')
  const board='board:'+(await call('space','night-ferry')).board
  kept=await notes(board)
  assert.ok(kept[0].anchor.node,'the note is on the object under it')
  const before=await pins.first().boundingBox()
  await page.locator('.tb-root').focus()
  await page.keyboard.press('+')
  await until(async()=>Math.abs(((await pins.first().boundingBox())?.x??before.x)-before.x)>2,'the pin moving with the canvas')
  await shot('canvas')
  console.log('A note on a canvas, moving with it: passed')

  // -- the list, sending and answers --------------------------------------------------------------
  await click('Notes')
  const list=page.locator('.dock-notes')
  await list.getByText('This one first').waitFor()
  assert.equal(await list.locator('.note-row').count(),5)
  await shot('list')
  await list.getByRole('button',{name:'Send 5 notes'}).click()
  await until(async()=>(await call('projectNotes','night-ferry')).result.notes.every(n=>n.status==='answered'),'every note answered')
  await list.getByRole('heading',{name:/^Answered/}).waitFor()
  await shot('answered')
  await list.locator('.note-row',{hasText:'This one first'}).click()
  await page.locator('.note-card .note-talk').getByText('Look again').waitFor()
  await shot('card')
  await field.fill('Not yet, a little higher')
  await field.press('Enter')
  await until(async()=>(await notes(board))[0].replies.length>=3,'an answer to your answer')
  await until(()=>list.locator('.note-row',{hasText:'This one first'}).count(),'the list')
  await list.locator('.note-row',{hasText:'This one first'}).click()
  await page.locator('.note-card').getByRole('button',{name:'Mark done'}).click()
  await until(async()=>(await notes(board))[0].status==='resolved','the note done')
  await until(async()=>!(await pins.count()),'no pin for a note that is done')
  console.log('Sending, an answer, your answer and done: passed')

  // -- the project's page -------------------------------------------------------------------------
  await page.goto(new URL('/space.html?view=world&world=night-ferry',url).href)
  await page.getByRole('button',{name:/^Notes/}).click()
  await page.locator('.world-notes .note-row').first().waitFor()
  await shot('project')
  await page.locator('.world-notes .note-row',{hasText:'The lamp is too bright'}).click()
  await sheet.locator('.note-card').getByText('The lamp is too bright').waitFor()
  await shot('from-list')
  console.log('The project’s list opens a note where it was left: passed')
})
