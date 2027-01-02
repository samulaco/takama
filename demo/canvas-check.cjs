// Checks the shared canvas, and agents exploring by themselves, in a real browser on the disposable demo.
// From the folder with start.py: NODE_PATH=<playwright> PYTHON_BIN=<python> node demo/canvas-check.cjs
// AKI_EVIDENCE=<folder> keeps screenshots.
const assert=require('node:assert/strict')
const {check}=require('./check_kit.cjs')
const world='night-ferry', art=process.env.AKI_ART

check({fixture:'explore_fixture.py',args:art?['--art',art]:[],context:{viewport:{width:1440,height:900}},tries:60,every:250,animations:'allow',
  before({page}){page.on('dialog',d=>d.accept())}
},async({page,at,click,out,call,until,shot})=>{
  const board=async()=>(await call('space',world)).nodes
  const saved=()=>until(async()=>(await at('.save-state').innerText())==='Saved','saving')
  const item=id=>page.locator(`.tb-item[data-id="${id}"]`)
  await page.waitForTimeout(1500)
  const room=(await call('state')).rooms.find(r=>r.world===world&&r.project).id
  const ask=text=>call('post',room,text)

  // -- two writers at once ------------------------------------------------------------------------
  const before=(await call('space',world)).revision
  await call('saveSpace',{world,revision:before,nodes:[...await board(),
    {id:'mine-note',kind:'note',x:-420,y:0,w:260,h:150,text:'',color:'#bddcf6',author:'robin'},
    {id:'mine-box',kind:'rect',x:-420,y:220,w:200,h:120,text:'',color:'#e8e9ed',author:'robin'}]})
  await page.goto(new URL('/space.html?view=canvas&world='+world,page.url()).href)
  await page.waitForSelector('.tb-item[data-id="mine-note"]')
  await at('.beside button[title="Show or hide files"]').click()
  await page.waitForTimeout(2500)
  await click('Fit to view (F)')
  await page.waitForTimeout(700)
  await item('mine-note').dblclick()
  await page.keyboard.type('The boat is ')
  const where=async()=>{const b=await item('mine-note').boundingBox();return [Math.round(b.x),Math.round(b.y)]}
  const still=await where()
  await ask('Lay out the takes')
  await until(async()=>(await board()).some(n=>n.kind==='file'),'the agent writing while Robin types')
  await page.keyboard.type('a promise.',{delay:120})
  await page.waitForTimeout(1800)
  assert.deepEqual(await where(),still,'the view stays still while Robin types')
  assert(await item('mine-note').evaluate(n=>n.contains(document.activeElement)),'Robin’s cursor stays in his note')
  await page.keyboard.press('Escape')
  await page.waitForSelector('.tb-item[data-kind=file]')
  await saved()
  let nodes=await board()
  assert.equal(nodes.find(n=>n.id==='mine-note').text,'The boat is a promise.')
  assert.equal(nodes.filter(n=>n.kind==='file').length,3)
  await page.waitForTimeout(3000)
  await shot('Both-typing')
  console.log('Typing while an agent edits: both kept')

  await click('Fit to view (F)')
  await page.waitForTimeout(700)
  const grab=await item('mine-box').boundingBox()
  await page.mouse.move(grab.x+grab.width/2,grab.y+grab.height/2)
  await page.mouse.down()
  await page.mouse.move(grab.x+grab.width/2+20,grab.y+grab.height/2+30,{steps:4})
  const count=nodes.length
  await ask('Lay out the takes')
  await until(async()=>(await board()).length>count,'the agent writing while Robin drags')
  await page.mouse.move(grab.x+grab.width/2+60,grab.y+grab.height/2+80,{steps:8})
  await page.mouse.up()
  await until(async()=>(await page.locator('.tb-item[data-kind=file]').count())===6,'the agent’s work after the drag')
  await saved()
  nodes=await board()
  const moved=nodes.find(n=>n.id==='mine-box')
  assert(moved.y>240,'the drag is kept')
  await at('.edit-note').getByText('Undo',{exact:true}).click()
  await until(async()=>(await board()).filter(n=>n.kind==='file').length===3,'undoing only the last agent edit')
  nodes=await board()
  assert.deepEqual([nodes.find(n=>n.id==='mine-box').x,nodes.find(n=>n.id==='mine-box').y],[moved.x,moved.y])
  assert.equal(nodes.find(n=>n.id==='mine-note').text,'The boat is a promise.')
  console.log('Dragging while an agent edits, and undoing only the agent: passed')

  // -- a panel and callout ------------------------------------------------------------------------
  const callout=nodes.find(n=>n.kind==='callout'), host=nodes.find(n=>n.id===callout.anchor.id)
  const pictures=nodes.filter(n=>n.kind==='file')
  await call('saveSpace',{world,asking:pictures.map(n=>n.id)})
  await ask('What time is it?\n\nMake me a panel for this')
  await at('.instrument.panel').waitFor()
  await page.waitForTimeout(1200)
  const track=at('.instrument.panel input[aria-label="Side by side"]')
  await track.evaluate(t=>{t.value=1;t.dispatchEvent(new Event('input',{bubbles:true}));t.dispatchEvent(new Event('change',{bubbles:true}))})
  await saved()
  await until(async()=>{
    nodes=await board()
    const c=nodes.find(n=>n.id===callout.id), h=nodes.find(n=>n.id===host.id)
    return h.y!==host.y&&Math.abs(c.x-h.x-(callout.x-host.x))<2&&Math.abs(c.y-h.y-(callout.y-host.y))<2
  },'the callout following its picture')
  const boxes=nodes.filter(n=>['file','palette','callout'].includes(n.kind))
  const over=boxes.flatMap((a,i)=>boxes.slice(i+1).filter(b=>a.x<b.x+b.w&&b.x<a.x+a.w&&a.y<b.y+b.h&&b.y<a.y+a.h).map(b=>a.kind+' over '+b.kind))
  assert.deepEqual(over,[],'a new layout covers nothing')
  await click('Fit to view (F)')
  await page.waitForTimeout(900)
  await shot('One-column')
  console.log('Layout control, its callout and what sits below: passed')

  // -- the owner's switch -------------------------------------------------------------------------
  await page.locator('.switch',{hasText:'Agents can edit'}).click()
  await until(async()=>!(await call('space',world)).agents_edit,'the switch')
  const held=(await board()).length
  await ask('Lay out the takes')
  await page.waitForTimeout(4000)
  assert.equal((await board()).length,held)
  await page.locator('.switch',{hasText:'Agents can edit'}).click()
  console.log('Switched off, agents leave the canvas alone: passed')

  // -- changes from another page ------------------------------------------------------------------
  const now=await call('space',world)
  await call('saveSpace',{world,revision:now.revision,nodes:now.nodes.map(n=>n.id==='mine-note'?{...n,text:'Written on another page'}:n)})
  await until(async()=>(await item('mine-note').locator('textarea').inputValue())==='Written on another page','a change from Robin’s other page')
  console.log('A change from another page of Robin’s arrives: passed')

  // -- exploring by itself ------------------------------------------------------------------------
  const found=async()=>(await call('space','desk')).experiments.filter(e=>e.agent==='agt_pm01')
  assert.equal((await found()).length,0)
  await call('explore',{agent:'agt_pm01',on:true,every:30,per_day:4})
  await until(async()=>(await found()).length===3,'three discoveries on the timer')
  await page.waitForTimeout(7000)
  assert.equal((await found()).length,3,'it waits while three are undecided')
  let pace=(await call('space','desk')).explorers.agt_pm01
  assert.match(pace.why,/3 discoveries wait/)
  await out()
  await click('Explore')
  await click('Discoveries')
  await page.waitForSelector('.discovery')
  await page.waitForTimeout(1500)
  await shot('Discoveries')
  await page.locator('.discovery',{hasText:'Only the colours'}).getByText('Set aside',{exact:true}).click()
  await page.getByPlaceholder('What was missing? (optional)').fill('Too abstract without the boat')
  await page.locator('.discovery',{hasText:'Only the colours'}).getByText('Set aside',{exact:true}).click()
  await until(async()=>(await found()).length===4,'a fourth after Robin decided one')
  pace=(await call('space','desk')).explorers.agt_pm01
  assert.equal(pace.today,4)
  for(const e of (await found()).filter(e=>e.status==='open').slice(0,2)) await call('saveSpace',{world,experiment:e.id,status:'dismissed'})
  await page.waitForTimeout(6000)
  assert.equal((await found()).length,4,'the daily limit holds')
  assert.match((await call('space','desk')).explorers.agt_pm01.why,/enough today/)
  const practice=await call('explore',{agent:'agt_pm01',inspiration:true})
  assert.equal(practice.interests.length,1)
  assert.equal(practice.interests[0].steps.length,3)
  assert.ok((await found()).every(e=>e.interest===practice.interests[0].id))
  console.log('Exploring on its timer, waiting for Robin, his daily limit: passed')
  await call('explore',{agent:'agt_pm01',on:false,every:30,per_day:4})

  // -- a panel's starting values ------------------------------------------------------------------
  await page.reload()
  await page.waitForSelector('#nav button')
  await page.waitForTimeout(1500)
  for(const e of await found()) if(e.title.startsWith('How far')) await call('saveSpace',{world,experiment:e.id,status:'open'})
  await out()
  await click('Explore')
  await click('Discoveries')
  const shore=page.locator('.discovery',{hasText:'How far'})
  await shore.getByText('Try on the canvas',{exact:true}).click()
  await at('.instrument.panel').waitFor()
  await page.waitForTimeout(1800)
  const frames=await page.locator('.tb-item[data-kind=file]').evaluateAll(all=>all.map(i=>getComputedStyle(i).getPropertyValue('--look-frame')))
  assert(frames.some(f=>f.includes('scale(1.4)')),'starting values drawn: '+frames)
  await shot('Discovery-on-canvas')
  await click('Leave')
  console.log('A discovery’s panel starts as it says: passed')

  // -- every project's canvas ---------------------------------------------------------------------
  const work=async()=>{
    await out();await click('Worlds');await at('[title="Night Ferry"]').click();await click('Conversation')
    await at('.board-area').waitFor({state:'attached'})
  }
  const talk=async()=>{await work();if(await at('.dock').isHidden())await click('Conversation')}
  await work()
  await page.locator('.thread-pick[data-world="salt-flats"]').click()
  await page.locator('.beside h2',{hasText:'Salt Flats'}).waitFor()
  await page.locator('.beside button[title="Show or hide files"]').click()
  await page.locator('.beside.folded .thread-pick[data-world="night-ferry"]').click()
  await page.waitForFunction(()=>new URL(location.href).searchParams.get('world')==='night-ferry'&&
    document.querySelector('.beside.folded [data-world="night-ferry"][aria-current]'))
  await page.locator('.beside button[title="Show or hide files"]').click()
  await page.locator('.beside:not(.folded) .shelf').waitFor()
  console.log('Every project beside the canvas: passed')

  // -- an older stage -----------------------------------------------------------------------------
  const early=[{id:'early',kind:'note',x:10,y:20,w:300,h:150,text:'Shown before',color:'#bddcf6',author:'robin'}]
  await call('saveSpace',{world,board:room,revision:0,nodes:early})
  await work()
  await page.locator('.sheets .tab',{hasText:'From the conversation'}).click()
  await page.waitForSelector('.tb-item[data-id="early"]')
  const [there]=(await call('space',world,null,world+'/'+room)).nodes
  assert.deepEqual([there.id,there.x,there.y,there.text],['early',10,20,'Shown before'])
  await page.locator('.sheets .tab').first().click()
  await page.waitForSelector('.tb-item[data-id="mine-note"]')
  console.log('What was shown beside the old conversation has a tab: passed')

  // -- tools stay in reach ------------------------------------------------------------------------
  const corners=await call('space',world), spots=[[-900,-500],[900,-500],[-900,500],[900,500]]
  await call('saveSpace',{world,revision:corners.revision,nodes:spots.map(([x,y],i)=>({id:'corner'+i,kind:'note',x,y,w:300,h:160,text:'Corner '+i}))})
  await page.waitForSelector('.tb-item[data-id=corner3]')
  await click('Fit to view (F)')
  await page.waitForTimeout(900)
  for(const i of spots.keys()){
    await at('.tb-item[data-id=corner'+i+']').click()
    await page.waitForTimeout(250)
    const under=await page.evaluate(()=>{
      const b=document.querySelector('.tb-actions').getBoundingClientRect()
      return ['.sheets','.dock','.tb-tools','.rail'].filter(q=>[...document.querySelectorAll(q)].some(e=>{
        const o=e.getBoundingClientRect()
        return o.width&&o.left<b.right&&b.left<o.right&&o.top<b.bottom&&b.top<o.bottom
      }))
    })
    assert.deepEqual(under,[],'corner '+i+'’s buttons are covered')
  }
  await shot('Corner')
  console.log('What a selected object offers is never covered: passed')

  // -- Escape while dragging a selection box ------------------------------------------------------
  const first=await item('corner0').boundingBox(), far=await item('corner3').boundingBox()
  await page.mouse.move((first.x+first.width+far.x)/2,(first.y+first.height+far.y)/2)
  await page.mouse.down()
  await page.mouse.move(far.x+far.width/2,far.y+far.height/2,{steps:6})
  assert(await item('corner3').evaluate(n=>n.classList.contains('tb-picked')),'the box selects what it reaches')
  assert(await at('.tb-marquee').isVisible(),'the box shows while it is dragged')
  await page.keyboard.press('Escape')
  assert.equal(await page.locator('.tb-item.tb-picked').count(),0,'Escape lets go of what the box had reached')
  assert(await at('.tb-marquee').isHidden(),'Escape takes the box away')
  assert(await at('.tb-actions').isHidden(),'nothing is offered once nothing is selected')
  await page.mouse.up()
  console.log('Escape while dragging a selection box: passed')

  // -- small screens ------------------------------------------------------------------------------
  await page.emulateMedia({reducedMotion:'reduce'})
  for(const [name,width,height] of [['Phone',375,812],['Tablet',768,1024]]){
    await page.setViewportSize({width,height})
    for(const view of ['Canvas','Explore']){
      if(view==='Canvas'){
        await talk()
        await at('.dock .composer textarea').waitFor()
        await shot(name+'-Talk')
        assert.ok(await page.locator('.board-area').isHidden(),'the conversation and the canvas take turns')
        await at('.dock [title="Show the canvas"]').click()
      }else{await out();await click(view)}
      await page.waitForTimeout(1500)
      if(view==='Canvas') await page.locator('[title="Fit to view (F)"]').first().click({timeout:2000}).catch(()=>console.log(name+': no Fit button in reach'))
      await page.waitForTimeout(500)
      await shot(name+'-'+view)
      const over=await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth)
      assert(over<=1,name+' '+view+' is '+over+' px too wide')
    }
    await talk()
    await at('.dock [title="About PM"]').click()
    await page.waitForTimeout(400)
    await shot(name+'-Pace')
    assert(await at('#sheet').evaluate(d=>d.scrollWidth<=d.clientWidth+1),name+' profile is too wide')
    await at('#sheet [title="Close"]').click()
  }
  console.log('Phone and tablet widths: passed')
})
