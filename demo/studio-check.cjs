// Checks the owner's page as a whole in a real browser. It drives only the disposable demo it starts itself.
// From the folder with start.py: NODE_PATH=<playwright> PYTHON_BIN=<python> node demo/studio-check.cjs
// AKI_HERMES_ONLY=1 stops after the Hermes part; AKI_EVIDENCE=<folder> keeps screenshots.
const {spawnSync}=require('node:child_process')
const assert=require('node:assert/strict')
const {check,py,python,cwd}=require('./check_kit.cjs')
const world='night-ferry'

const options={context:{viewport:{width:1360,height:850}},timeout:10500,tries:36,every:350,
  before({page}){
    page.on('response',r=>{if(!r.ok()&&r.status()>=400)console.log(r.status(),new URL(r.url()).pathname.split('/').slice(0,4).join('/'))})
    page.on('dialog',d=>d.accept())
  }
}

const steps=hermes=>async({page,at,click,out,call,until,shot})=>{
  const close=async()=>at('#sheet [title="Close"]').click()
  await page.waitForTimeout(1600)
  assert(!page.url().includes('#k='))
  await shot('Home')
  const focus=async()=>{await out();await click('Main');await at('.dock').waitFor()}
  const work=async()=>{
    await out();await click('Worlds');await at('[title="Night Ferry"]').click();await click('Conversation')
    await at('.board-area').waitFor({state:'attached'})
  }

  // -- Hermes as Main -----------------------------------------------------------------------------
  if(hermes){
    const mainBefore=(await call('state')).desk
    await focus()
    await at('.dock-head button[aria-label^="Change the model and effort of Main"]').click()
    await click('Use Hermes')
    assert.equal(await at('#sheet select[aria-label="Provider"]').inputValue(),'hermes')
    await click('Switch to Hermes (demo)')  // the service the simulated Hermes names
    await page.getByText('Hermes · 3 left · 12 today',{exact:true}).first().waitFor()
    assert.equal((await call('state')).desk,mainBefore)
    const input=at('.composer textarea')
    await input.fill('Write a photography brief')
    await input.press('Enter')
    await click('Add project status')
    assert((await at('.hermes-review textarea').inputValue()).includes('Night Ferry'))
    await shot('Hermes')
    await click('Send · 1 paid call')
    await page.getByText('Photograph the ferry at dusk.',{exact:false}).first().waitFor()
    await click('Use reply')
    await click('Add to canvas')
    await until(async()=> (await call('space','desk')).nodes.some(n=>n.kind==='note'&&n.text.includes('ferry at dusk')))
    await click('Use reply')
    await click('Draft assignment')
    await until(()=>hasHermesDraft())
    async function hasHermesDraft(){
      return page.locator('.composer textarea').evaluateAll(fields=>fields.some(f=>f.value.includes('ferry at dusk')))
    }
    await focus()
    await page.locator('.dock').getByRole('button',{name:'Switch Main'}).click()
    await at('#sheet select[aria-label="Provider"]').selectOption('claude')
    await click('Switch to Claude')
    await until(async()=> (await call('state')).agents.some(a=>a.role==='main'&&a.provider==='claude'&&a.session))
    assert.equal((await call('state')).desk,mainBefore)
    console.log('Hermes Main, paid review, canvas, assignment draft and switch back passed')
    return
  }

  // -- brands and requests ------------------------------------------------------------------------
  await click('Menu')
  await click('Brands')
  await at('.access-card').waitFor()
  await click('Check again')
  await at('.access-card').waitFor()
  await close()
  await call('askLead','paper-lanterns','claude')
  await until(async()=> (await call('state')).launches.some(r=>r.status==='proposed'))
  await click('Waiting for you')
  await at('.waiting-planet[title="Paper Lanterns"]').click()
  await click('Change')
  await at('textarea[placeholder="Brief"]').fill('Review the light in the opening shot.')
  await click('Save revision')
  await at('.access-card').getByText('Review the light in the opening shot.').waitFor()
  await shot('Access')
  await click('Decline')
  while(!await at('#sheet button[title="Release"]').count())await at('#sheet button[title="Later"]').click()

  // -- writers on hold ----------------------------------------------------------------------------
  const holds=async()=>(await call('state')).agents.filter(a=>a.state==='held').map(a=>a.hold).sort()
  assert.deepEqual(await holds(),['budget','robin'])
  await click('Release')
  await until(async()=> !(await call('state')).needs.some(n=>n.kind==='held'))
  assert.deepEqual(await holds(),['robin'])
  await close()
  console.log('Brands, revised scope, decline and release passed')

  // -- Worlds -------------------------------------------------------------------------------------
  await click('Worlds')
  await at('[title="Night Ferry"]').waitFor()
  await page.waitForTimeout(1400)
  await shot('Worlds')
  await click('Open project')
  await page.locator('#sheet .list-item').filter({hasText:'Night Ferry'}).first().click()
  await at('.planet.revealed-world[title="Night Ferry"]').waitFor()
  assert.equal(await page.locator('body').getAttribute('data-page'),'worlds')
  // A planet opens what the project holds, with the project's own line in place of the top bar
  const place=()=>page.locator('body').getAttribute('data-page')
  const line=()=>page.locator('.world-head > :not([hidden])').allTextContents()
  const onReferences=()=>until(async()=>await at('.tabs .tab[data-tab=references]').getAttribute('aria-pressed')==='true')
  await at('[title="Night Ferry"]').click()
  await at('[data-tab=artifacts]').waitFor()
  assert.equal(await place(),'world')
  await at('#nav').waitFor({state:'hidden'})
  assert.deepEqual(await line(),['Back','Night Ferry','Conversation'])
  assert.ok(await at('.world-head h1 .planet-face').isVisible(),'the planet stands beside the name')
  await at('[data-tab=artifacts]').click()
  await at('.hung').waitFor()
  await page.waitForTimeout(900)
  await shot('World')
  await click('References')
  // Conversation opens the project's board with the conversation beside it
  await click('Conversation')
  await at('.dock .composer textarea').waitFor()
  assert.equal(await place(),'canvas')
  assert.deepEqual(await line(),['Back','Night Ferry','Overview and files'])
  await page.waitForTimeout(900)
  await shot('Board-of-a-project')
  // Back returns the way he came, one step at a time: what the project holds, then Worlds
  await click('Back')
  await onReferences()
  assert.equal(await place(),'world')
  await click('Back')
  await until(()=>page.evaluate(()=>document.activeElement.title==='Night Ferry'))
  assert.equal(await place(),'worlds')
  await at('#nav').waitFor()
  // and from the board, Overview and files comes back to the board
  await at('[title="Night Ferry"]').click()
  await click('Conversation')
  await at('.board-area').waitFor()
  await click('Overview and files')
  await onReferences()
  await click('Back')
  await at('.board-area').waitFor()
  assert.equal(await place(),'canvas')
  console.log('Worlds: a planet opens what the project holds, Conversation its board, and Back returns the way he came passed')
  await out()

  // -- chat beside a canvas -----------------------------------------------------------------------
  await work()
  const message=at('.dock textarea[placeholder="Message"]')
  const room=(await call('state')).rooms.find(r=>r.world===world&&r.project).id
  const onCanvas=async()=>(await call('space',world)).nodes, pictures=page.locator('.board-area .tb-item[data-kind=file]')
  const say=async text=>{await message.fill(text);await message.press('Enter')}
  await page.waitForTimeout(1200)
  await say('Show me two versions of the opening')
  await until(async()=>(await pictures.count())===2)
  await page.waitForTimeout(1600)
  const talk=await at('.dock').boundingBox()
  const sides=await pictures.evaluateAll(all=>all.map(i=>{const b=i.getBoundingClientRect();return [b.left,b.right]}))
  assert(sides.every(([left,right])=>left>=0&&right<=talk.x+1&&right-left>180),'both versions readable beside the conversation '+JSON.stringify([sides,talk.x]))
  assert.equal((await call('space',world,null,room)).nodes.length,0,'nothing goes to a stage of its own')
  await shot('Beside')
  // The project's name is said once, whole, in the top line, and the conversation's head fits at any width
  const named=await at('.world-head h1').evaluate(b=>({text:b.textContent,shown:b.clientWidth,full:b.scrollWidth,filled:getComputedStyle(b).backgroundColor}))
  assert.deepEqual([named.text,named.shown>=named.full,named.filled],['Night Ferry',true,'rgba(0, 0, 0, 0)'],'name in the top line: '+JSON.stringify(named))
  assert.equal(await at('.dock-name').count(),0,'the conversation does not say the name again')
  for(const width of [430,360,330]){
    const over=await page.evaluate(w=>{
      const t=document.querySelector('.dock'),was=t.style.width
      t.style.width=w+'px'
      const h=t.querySelector('.dock-head'),out=h.scrollWidth-h.clientWidth
      t.style.width=was
      return out
    },width)
    assert.ok(over<=0,'head at '+width+': '+over)
  }
  const first=pictures.first(), id=await first.getAttribute('data-id')
  const was=(await onCanvas()).find(n=>n.id===id), box=await first.boundingBox()
  await say('Add a third one')
  await page.mouse.move(box.x+box.width/2,box.y+box.height/2)
  await page.mouse.down()
  await page.mouse.move(box.x+box.width/2+8,box.y+box.height/2+90,{steps:6})
  await until(async()=>(await onCanvas()).filter(n=>n.kind==='file').length===3)
  await page.mouse.move(box.x+box.width/2+10,box.y+box.height/2+120,{steps:4})
  await page.mouse.up()
  await until(async()=>(await onCanvas()).find(n=>n.id===id).y>was.y+80)
  const moved=(await onCanvas()).find(n=>n.id===id)
  await at('.edit-note').getByText('Undo',{exact:true}).click()
  await until(async()=>(await onCanvas()).filter(n=>n.kind==='file').length===2)
  const kept=(await onCanvas()).find(n=>n.id===id)
  assert.deepEqual([kept.x,kept.y],[moved.x,moved.y],'undoing the agent keeps Robin’s move')
  await page.reload()
  await until(async()=>(await pictures.count())===2)
  assert.equal((await onCanvas()).find(n=>n.id===id).y,moved.y)
  console.log('Main: draft before stage. A project: two versions beside the conversation, moving one while an agent works, Undo and reload passed')
  await say('Lay out the opening scene')
  await until(async()=>(await onCanvas()).filter(n=>n.kind==='file').length>2)

  // -- canvas history -----------------------------------------------------------------------------
  const board=await call('space',world), old=()=>at('.instrument.takes')
  await call('saveSpace',{world,revision:board.revision,nodes:[...board.nodes,{id:'round',kind:'takes',title:'Night Ferry · Takes',x:0,y:900,w:600,h:560}]})
  await old().waitFor({state:'attached'})
  assert.match(await old().textContent(),/pictures are in the project’s files/)
  await click('Fit to view (F)')
  await click('Canvas history')
  await at('#sheet input[placeholder="Name this canvas state"]').fill('Opening scene')
  await click('Save this state')
  await at('#sheet button[title="Restore state"]').waitFor()
  await at('#sheet button[title="Restore"]').waitFor()
  await at('#sheet button[title="Restore"]').click()
  await old().waitFor({state:'detached'})
  await click('Canvas history')
  await click('Restore state')
  await old().waitFor()
  await click('Canvas history')
  await click('Bring back')
  await old().waitFor({state:'detached'})
  console.log('Chat, agent layout, Undo, an older round, revisions, named state and recovery passed')

  // -- Inspiration and Discoveries ----------------------------------------------------------------
  await out()
  await click('Explore')
  await click('Discoveries')
  await page.getByText('Who explores',{exact:true}).click()
  await page.locator('.explorer',{hasText:'Night Ferry'}).first().getByRole('button',{name:'Explore now'}).click()
  assert.equal(await page.getByRole('button',{name:'Crew',exact:true}).count(),0)
  await click('Inspiration')
  const seat=(await call('state')).agents.find(a=>a.role==='pm'&&a.world===world)
  await at('.inspiration-seat').selectOption(seat.id)
  await page.getByText('Remembered light',{exact:true}).first().waitFor()
  await page.getByRole('button',{name:/^Pin( |$)/}).first().click()
  await at('.inspiration-pin-form input').fill('Watch the reflected light')
  await click('Save pin')
  await page.getByText('Watch the reflected light',{exact:true}).first().waitFor()
  await at('.inspiration-skills summary').click()
  await at('.inspiration-skills input[value="palette"]').uncheck()
  await until(async()=>!(await call('explore',{agent:seat.id,inspiration:true})).enabled.includes('palette'))
  await shot('inspiration')
  await click('Discoveries')
  await click('Try on the canvas')
  await click('Keep')
  await until(async()=> (await call('space','desk')).experiments.some(e=>e.status==='kept'))
  await out()
  await click('Explore')
  await click('Discoveries')
  await at('select[aria-label="Show"]').selectOption('kept')
  await click('Go further')
  const hasDraft=words=>page.locator('textarea[placeholder="Message"]').evaluateAll(
    (items,text)=>items.some(box=>box.value.includes(text)),words)
  await until(()=>hasDraft('further'))
  console.log('Explore, keep and follow-up draft passed')

  // -- an agent's new form ------------------------------------------------------------------------
  const pm=(await call('state')).agents.find(a=>a.role==='pm'&&a.world===world)
  const profile=async()=>(await call('space','desk')).profiles[pm.id]
  const before=(await profile())?.revision||0
  await call('post',room,'Give yourself a new form')
  await until(async()=>(await profile())?.form==='astronaut')
  await call('post',room,'Give yourself another new form')
  await until(async()=>(await profile()).revision===before+2)
  console.log('An agent’s new form and its versions passed')

  // -- a dropped PDF ------------------------------------------------------------------------------
  const laid=await call('space',world), apart=laid.nodes.find(n=>n.path?.endsWith('poster-v2.png'))
  await call('saveSpace',{world,revision:laid.revision,nodes:[{...apart,x:apart.x+2600}]})
  await until(async()=>await page.locator('.board-area .tb-item').count()===1)
  const area=at('.board-area')
  const pdf=py('import sys;sys.path.insert(0,"tests");import test_pages;sys.stdout.buffer.write(test_pages.pdf("Studio"))')
  await area.evaluate((node,b64)=>{
    const transfer=new DataTransfer()
    transfer.items.add(new File([Uint8Array.from(atob(b64),v=>v.charCodeAt(0))],'review.pdf',{type:'application/pdf'}))
    node.dispatchEvent(new DragEvent('drop',{bubbles:true,clientX:730,clientY:430,dataTransfer:transfer}))
  },pdf.toString('base64'))
  const file=page.locator('.tb-item').filter({hasText:'review.pdf'}).first()
  // Edit on a selected PDF
  await file.locator('.tb-title span').click()
  await at('[title="Write, highlight and draw on it"]').click()
  await at('.pdf-page svg').waitFor()
  await at('.pdf-tools').waitFor()
  await close()
  await file.locator('[title="Open file"]').click()
  await click('Mark up')
  const layer=at('.pdf-page svg')
  await layer.waitFor()
  const rect=await layer.boundingBox()
  async function mark(){
    await page.mouse.move(rect.x+65,rect.y+68)
    await page.mouse.down()
    await page.mouse.move(rect.x+110,rect.y+80,{steps:10})
    await page.mouse.up()
  }
  await mark()
  await at('#sheet [title="Undo"]').click()
  assert(await at('#sheet [title="Save new version"]').isDisabled())
  await mark()
  const native=spawnSync(python,['-c','from work import pdf_text; pdf_text.engine()'],{cwd,stdio:'ignore'}).status===0
  if(native){
    await click('Edit text')
    await page.mouse.click(rect.x+rect.width*.15,rect.y+rect.height*.25)
    const edit=at('input[aria-label="Edit selected PDF text"]')
    await edit.waitFor()
    assert.equal(await edit.inputValue(),'Studio')
    await edit.fill('Still')
    await shot('PDF-text-edit')
    await edit.press('Enter')
  }
  await close()
  await file.locator('[title="Open file"]').click()
  await click('Continue marking up')
  await click('Save new version')
  const summary=at('textarea[placeholder="What should change?"]')
  await summary.waitFor()
  assert((await summary.inputValue()).includes('review.pdf'))
  if(native)assert((await summary.inputValue()).includes('text replaced: Still'))
  await at('#sheet button[title="Send"]').click()
  await summary.waitFor({state:'detached'})
  await close()
  console.log('PDF drop, mark, undo, resume, version and review passed')

  // -- a tool for pictures ------------------------------------------------------------------------
  const poster=page.locator('.tb-item[data-kind=file]').filter({hasText:'poster-v2.png'}).first()
  await page.keyboard.press('Escape')
  await click('Fit to view (F)')
  await poster.locator('img').click()
  await click('Have an agent make a tool for this')
  await at('.shape input').fill('Let me change the light')
  await click('Ask for it')
  await at('.instrument.panel').waitFor()
  await page.waitForTimeout(900)
  await click('Midnight')
  await shot('Tool')
  await click('Send these settings')
  await until(()=>hasDraft('Midnight'))
  console.log('Custom tool, presets and settings draft passed')

  // -- small screens ------------------------------------------------------------------------------
  await page.setViewportSize({width:375,height:812})
  await page.emulateMedia({reducedMotion:'reduce'})
  await out()
  await click('Worlds')
  await at('.planet').waitFor()
  await shot('Mobile')
  await at('[title="Paper Lanterns"]').click()
  await at('.tabs .tab').first().waitFor()
  await at('#toast').waitFor({state:'hidden'})
  await shot('Mobile-world')
  await click('Conversation')
  await at('.board-area').waitFor({state:'attached'})
  await shot('Mobile-board')

  // -- picking between two pictures ---------------------------------------------------------------
  const ferry=(await call('state')).rooms.find(r=>r.world==='night-ferry'&&r.project).id
  await call('post',ferry,'[demo:pick]')
  const which=()=>call('state').then(s=>s.needs.find(n=>n.kind==='decision'&&/Which poster/.test(n.title||n.text)))
  await until(async()=>Boolean(await which()))
  await click('Waiting for you')
  await at('.waiting-planet[title="Night Ferry"]').click()
  await until(async()=>{
    if(await page.locator('.waiting-question',{hasText:'Which poster'}).count())return true
    await click('Later');return false
  })
  await until(async()=>(await page.locator('.several figure').count())===2)
  await shot('Mobile-pick')
  await click('The second')
  await until(async()=>!(await which()))
  await close()
  console.log('Picking between two pictures on a phone passed')
  await click('Waiting for you')
  assert(await at('#sheet').evaluate(d=>d.scrollWidth<=d.clientWidth+1))
  await close()
  await call('askLead','paper-lanterns','claude')
  await click('Waiting for you')
  await at('.waiting-planet[title="Paper Lanterns"]').click()
  await click('Approve and start')
  await until(async()=> (await call('state')).launches.some(r=>['launching','launched'].includes(r.status)))
  await close()
  console.log('Approval with a simulated provider passed')
  console.log('Small display and reduced motion passed')
}
check({...options,fixture:'hermes_fixture.py'},steps(true)).then(()=>process.env.AKI_HERMES_ONLY?undefined:check(options,steps(false)))
