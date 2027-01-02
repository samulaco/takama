// Checks the notice that a terminal waits for the owner's choice, on demo/terminal_fixture.py, which it starts itself.
// From the folder with start.py: NODE_PATH=<playwright> PYTHON_BIN=<python> node demo/ask-check.cjs
const assert=require('node:assert/strict')
const {check}=require('./check_kit.cjs')

check({fixture:'terminal_fixture.py',context:{viewport:{width:1360,height:850}},prefix:'ask-'},async({page,at,click,until,call,shot})=>{
  const sheet=at('#sheet'), notice=at('.terminal-ask'), term=page.frameLocator('iframe.term-frame')
  const type=async text=>{
    await term.locator('.xterm').click()
    await page.keyboard.type(text)
    await page.keyboard.press('Enter')
  }
  const screen=async()=>(await term.locator('.xterm-rows').innerText()).replace(/\u00a0/g,' ')
  const ask=title=>type('. ./ask '+title)
  const close=async()=>{
    await sheet.getByRole('button',{name:'Close',exact:true}).click()
    await until(async()=>!(await sheet.evaluate(d=>d.open)),'the window closes')
  }
  const seat=sheet.locator('.term-pick',{hasText:'Scout'})
  const waits=async()=>(await call('state')).needs.filter(n=>n.kind==='terminal').length

  // With its terminal in front, the list says so and no notice covers it
  await click('Menu')
  await click('Terminals')
  await seat.click()
  await until(async()=>(await screen()).includes('ready'),'the terminal is ready')
  await ask('Update available - 1.0 to 2.0')
  await seat.getByText('Waits for your choice').waitFor({timeout:20000})
  assert.equal(await notice.count(),0,'no notice over the terminal it is about')
  await shot('in-front')

  // Once the window is closed, the notice names the agent, the question and the choices
  await close()
  await notice.waitFor({timeout:20000})
  const words=await notice.innerText()
  for(const word of ['Scout’s terminal waits for your choice','Update available - 1.0 to 2.0','Update now · Skip'])assert(words.includes(word),'the notice lacks '+word+': '+words)
  await shot('notice')

  // It can be pressed over an open window, and "Later" leaves the question under Waiting for you
  await click('Menu')
  await until(async()=>notice.evaluate(n=>n.parentNode.id==='sheet').catch(()=>false),'the notice stands over the window')
  await shot('over-a-window')
  await notice.getByRole('button',{name:'Later',exact:true}).click()
  await page.waitForTimeout(4000)
  assert.equal(await notice.count(),0,'put off')
  await sheet.getByRole('button',{name:'Waiting for you',exact:true}).click()
  for(let i=0;i<12&&!(await sheet.getByText('waits in its terminal').count());i++)await sheet.getByRole('button',{name:'Later',exact:true}).click()
  await sheet.getByText('Update available - 1.0 to 2.0').waitFor()
  await shot('in-the-queue')

  // Answering it in the terminal ends it everywhere
  await sheet.getByRole('button',{name:'Open terminal',exact:true}).click()
  await until(async()=>(await screen()).includes('2. Skip'),'the terminal opens on the question')
  await page.waitForTimeout(800)
  await type('2')
  await until(async()=>(await screen()).includes('took-2'),'the choice arrives')
  await until(async()=>!(await waits()),'nothing waits any more')
  await until(async()=>!(await seat.innerText()).includes('Waits for your choice'),'the list says so')

  // The next question is told again, and its button opens the terminal
  await ask('Trust this folder now')
  await until(waits,'the second question waits')
  await close()
  await notice.getByText('Trust this folder now').waitFor()
  await page.setViewportSize({width:375,height:760})
  const box=await notice.boundingBox()
  assert(box.x>=0&&box.x+box.width<=375,'fits a phone: '+JSON.stringify(box))
  await shot('phone')
  await page.setViewportSize({width:1360,height:850})
  await notice.getByRole('button',{name:'Open terminal',exact:true}).click()
  await until(async()=>(await screen()).includes('Trust this folder now'),'its button opens the terminal')
  await page.waitForTimeout(800)
  await type('1')
  await until(async()=>(await screen()).includes('took-1'),'answered')
  await until(async()=>!(await waits()),'nothing waits at the end')
  await close()
  await page.waitForTimeout(4000)
  assert.equal(await notice.count(),0,'no notice once it is answered')
  console.log('ask-check: all steps passed')
})
