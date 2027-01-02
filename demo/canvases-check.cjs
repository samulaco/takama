// Checks a project's canvases in a real browser on the disposable demo: adding one, dated boards that fill in order, moving
// work to another canvas, and files that are loaded only near the view.
// From the folder with start.py: NODE_PATH=<playwright> PYTHON_BIN=<python> node demo/canvases-check.cjs
// AKI_EVIDENCE=<folder> keeps screenshots.
const assert=require('node:assert/strict')
const {check}=require('./check_kit.cjs')
const world='night-ferry', picture='Projects/Night Ferry/WIP/Takes/poster-v2.png'

check({},async({page,at,click,call,until,shot})=>{
  const read=board=>call('space',world,undefined,board)
  const saved=()=>until(async()=>(await at('.save-state').innerText())==='Saved','saving')
  const item=id=>page.locator(`.tb-item[data-id="${id}"]`)
  await page.waitForTimeout(600)
  const first=await read()
  await call('saveSpace',{world,revision:first.revision,nodes:[
    {id:'pic',kind:'file',path:picture,x:0,y:0,w:300,h:400},{id:'far',kind:'file',path:picture,x:30000,y:0,w:300,h:400},
    {id:'words',kind:'note',x:340,y:0,w:260,h:160,text:'The harbour, before the storm',color:'#bddcf6'},
    {id:'about',kind:'callout',x:340,y:220,w:236,h:130,text:'Warmer?',anchor:{id:'pic',u:.5,v:.5}}]})
  await page.goto(new URL('/space.html?view=canvas&world='+world,page.url()).href)
  await page.waitForSelector('.tb-item[data-id="pic"]')

  // -- what is loaded -----------------------------------------------------------------------------
  await click('Fit to view (F)')
  await until(()=>item('pic').locator('img.media').count(),'a small copy, seen from far away')
  assert.match(await item('pic').locator('img.media').getAttribute('src'),/\?small$/)
  console.log('Far away: a small copy')

  // -- dated boards -------------------------------------------------------------------------------
  await page.locator('.tb-root').first().press('b')
  await page.waitForSelector('.tb-dated')
  await page.keyboard.type('Rough cut A')
  await page.keyboard.press('Enter')
  await saved()
  let nodes=(await read()).nodes
  const one=nodes.find(n=>n.kind==='section')
  assert.equal(one.title,'Rough cut A')
  assert(one.x>=30300,'it stands right of everything'); assert.equal(one.y,0); assert(one.at)
  await until(async()=>await item('pic').locator('img.media').count()===0,'the picture left far behind is let go')
  assert.equal(await item('far').locator('img.media').count(),1)
  console.log('A board: named, dated, right of everything; the picture far behind it was let go')
  await shot('One-board')

  await page.locator('.tb-root').first().press('n')
  const box=await item(one.id).boundingBox()
  await page.mouse.click(box.x+box.width*.3,box.y+box.height*.94)
  await page.keyboard.type('Bus shot is slow')
  await page.keyboard.press('Escape')
  await saved()
  nodes=(await read()).nodes
  const note=nodes.find(n=>n.text==='Bus shot is slow'), grown=nodes.find(n=>n.id===one.id)
  assert(grown.h>one.h&&grown.y+grown.h>=note.y+note.h+40,'the board grows around what is put at its foot')
  await page.locator('.tb-root').first().press('b')
  await page.waitForTimeout(300)
  await page.keyboard.type('Rough cut B')
  await page.keyboard.press('Enter')
  await saved()
  nodes=(await read()).nodes
  const two=nodes.find(n=>n.title==='Rough cut B')
  assert(two.x>grown.x+grown.w&&two.y===grown.y,'the next board goes to the right, level with the last')
  console.log('Boards: the first grew, the second stands right of it')

  // The name moves the board with what is in it.
  await click('Boards by date')
  await page.waitForSelector('#sheet[open]')
  await shot('Boards-by-date')
  assert.match(await at('#sheet .list-item').innerText(),/Rough cut B/)
  await page.locator('#sheet .list-item').nth(1).click()
  await page.waitForTimeout(500)
  const name=await item(one.id).locator('.tb-dated-name').boundingBox()
  await page.mouse.move(name.x+10,name.y+8); await page.mouse.down(); await page.mouse.move(name.x+10,name.y+90,{steps:5}); await page.mouse.up()
  await saved()
  nodes=(await read()).nodes
  const moved=nodes.find(n=>n.id===one.id), along=nodes.find(n=>n.id===note.id)
  assert(moved.y>grown.y+20); assert(Math.abs(moved.y-grown.y-(along.y-note.y))<.01,'what is in the board moves with it')
  console.log('A board moves with what is in it')

  // -- canvases -----------------------------------------------------------------------------------
  await until(()=>page.locator('.tb-actions button[title="Move to another canvas"]').isVisible(),'the bar of the board')
  await click('Move to another canvas')
  await at('#sheet input').fill('Harbour film')
  await shot('Move')
  await click('Move there')
  await until(async()=>(await page.locator('.sheets .tab[aria-current]').count())===2,'a tab for each canvas')
  const list=(await read()).canvases, film=list.find(c=>c.name==='Harbour film')
  const there=await read(film.id)
  assert.deepEqual(there.nodes.map(n=>n.id).sort(),[one.id,note.id].sort())
  assert(!(await read()).nodes.some(n=>[one.id,note.id].includes(n.id)),'nothing stays behind')
  await page.locator('.sheets .tab',{hasText:'Harbour film'}).click()
  await page.waitForSelector(`.tb-item[data-id="${note.id}"]`)
  await page.waitForTimeout(500)
  await shot('Another-canvas')
  console.log('Moved to a canvas of its own, with what was in it')

  // A change on the other canvas marks its tab. What was done there before leaving does not.
  assert.equal(await page.locator('.sheets .tab.changed').count(),0)
  const back=await read()
  await call('saveSpace',{world,revision:back.revision,nodes:[...back.nodes,{id:'later',kind:'note',x:0,y:600,w:234,h:182,text:'New'}]})
  await until(()=>page.locator('.sheets .tab.changed').count(),'the mark on a changed canvas',2)
  await page.locator('.sheets .tab.changed').click()
  await page.waitForSelector('.tb-item[data-id="later"]')
  assert.equal(await page.locator('.sheets .tab.changed').count(),0)
  await click('New canvas')
  await at('#sheet input').fill('Posters')
  await page.keyboard.press('Enter')
  await until(async()=>(await page.locator('.sheets .tab[aria-current=page]').innerText())==='Posters','the new canvas opens')
  await shot('New-canvas')
  await page.locator('.sheets .tab[aria-current=page]').click()
  await click('Close this canvas')
  await until(async()=>(await page.locator('.sheets .tab[aria-current]').count())===2,'closed')
  console.log('Canvases: added, marked when changed, closed')
})
