// Checks the Usage and Terminals windows in a real browser, on demo/terminal_fixture.py, which it starts itself.
// From the folder with start.py: NODE_PATH=<playwright> PYTHON_BIN=<python> node demo/tools-check.cjs
const assert=require('node:assert/strict')
const {check}=require('./check_kit.cjs')
const alive=pid=>{try{process.kill(pid,0);return true}catch{return false}}
const mine=new Set()

check({fixture:'terminal_fixture.py',context:{viewport:{width:1360,height:850}},timeout:10500,tries:40,every:300,prefix:'tools-',
  expected:[/status of 409/], // a late resize of an ended terminal
  before({page}){
    page.on('dialog',d=>d.accept())
    page.on('response',async r=>{
      const u=new URL(r.url())
      if(u.pathname.includes('/term/')&&r.status()>=400)console.log(r.status(),r.request().method(),u.pathname,await r.text().catch(()=>''))
    })
  },
  after(){for(const pid of mine) if(alive(pid)){try{process.kill(pid)}catch{}}}
},async({page,browser,url,at,click,call,until:look,shot,watch})=>{
  const sheet=at('#sheet')
  const term=page.frameLocator('iframe.term-frame')
  const screen=async()=>(await term.locator('.xterm-rows').innerText()).replace(/ /g,' ')
  const until=(fn,what)=>look(fn,what).catch(async error=>{
    const seen=await term.locator('.xterm-rows').innerText({timeout:1000}).catch(()=>'(no terminal)')
    throw Error(error.message+'\n--- terminal ---\n'+seen.slice(-600))
  })
  const typeLine=async text=>{
    await term.locator('.xterm').click()
    await page.keyboard.type(text)
    await page.keyboard.press('Enter')
  }
  const pidOf=async()=>{
    await typeLine('echo mypid=$$')
    let pid
    await until(async()=>{const m=/mypid=(\d+)/.exec(await screen());pid=m&&Number(m[1]);return pid},'a pid in the terminal')
    mine.add(pid)
    return pid
  }
  await page.waitForTimeout(1200)

  // The menu points at both windows
  await click('Menu')
  for(const name of ['Usage','Terminals'])await page.getByRole('button',{name,exact:true}).first().waitFor()

  // Usage
  await click('Usage')
  await sheet.getByText('Agents running').first().waitFor()
  const budgets=await sheet.innerText()
  for(const word of ['Plans','Not reported','Automatic starts this hour','Claude','ChatGPT'])assert(budgets.includes(word),'Usage lacks '+word)
  assert(!/NaN|undefined|null/.test(budgets),'Usage shows a raw value: '+budgets)
  assert((await sheet.locator('[role=meter]').count())>=2,'meters')
  await shot('budgets')
  const unnamed=await sheet.evaluate(box=>[...box.querySelectorAll('button,select,input')]
    .filter(b=>!(b.getAttribute('aria-label')||b.textContent.trim())).length)
  assert.equal(unnamed,0,'unnamed controls in Usage')
  await page.keyboard.press('Escape')
  await until(async()=>!(await sheet.evaluate(d=>d.open)),'Usage closes on Escape')

  // Terminals: pick a seat and type
  await click('Menu')
  await click('Terminals')
  await sheet.getByText('Choose an agent to open its terminal.').waitFor()
  await sheet.locator('.term-pick',{hasText:'Scout'}).click()
  await until(async()=>(await screen()).includes('ready'),'the terminal prints its banner')
  await shot('terminal-open')
  await typeLine('echo hi-$((6*7))')
  await until(async()=>(await screen()).includes('hi-42'),'typed command runs')
  const pid=await pidOf()
  assert(alive(pid),'terminal process runs')
  // The wheel brings the first lines back
  await term.locator('.xterm').hover()
  await until(async()=>{
    for(let i=0;i<8;i++){await page.mouse.wheel(0,-1500);await page.waitForTimeout(30)}
    return /(^|\n)line 1\s*\n/.test(await screen())
  },'scrollback reaches line 1')
  await shot('terminal-scrollback')
  await until(async()=>{
    for(let i=0;i<8;i++){await page.mouse.wheel(0,3000);await page.waitForTimeout(30)}
    return (await screen()).includes('stty')||/sh-3\.2\$/.test(await screen())
  },'back to the prompt')

  // The pty follows the window
  await typeLine('stty size')
  let before
  await until(async()=>{const m=/\n(\d+) (\d+)\s*\n/.exec(await screen());before=m&&[+m[1],+m[2]];return before},'stty size')
  await page.setViewportSize({width:1000,height:640})
  await page.waitForTimeout(900)
  await typeLine('stty size')
  await until(async()=>{
    const all=[...(await screen()).matchAll(/\n(\d+) (\d+)\s*(?=\n)/g)].map(m=>[+m[1],+m[2]])
    const last=all.at(-1)
    return last&&(last[0]!==before[0]||last[1]!==before[1])
  },'the terminal size follows the window')
  await page.setViewportSize({width:1360,height:850})
  await page.waitForTimeout(600)

  // Escape belongs to the terminal
  await term.locator('.xterm').click()
  await page.keyboard.press('Escape')
  await page.waitForTimeout(500)
  assert(await sheet.evaluate(d=>d.open),'Escape with the terminal focused must not close the window')
  await page.keyboard.press('Backspace')

  // Closing the window keeps the process
  await sheet.getByRole('button',{name:'Close',exact:true}).click()
  await until(async()=>!(await sheet.evaluate(d=>d.open)),'window closes')
  await page.waitForTimeout(1200)
  assert(alive(pid),'closing the window must not stop the process')
  await click('Menu')
  await click('Terminals')
  await sheet.locator('.term-pick',{hasText:'Scout'}).click()
  await until(async()=>(await screen()).includes('hi-42'),'reopened terminal shows what was there')
  // The repaint after reconnecting ends before typing
  await page.waitForTimeout(1200)
  await typeLine('echo again-$((5*5))')
  await until(async()=>(await screen()).includes('again-25'),'typing works after reopening')
  assert.equal(await pidOf(),pid,'same process after reopening')

  // An ended terminal, opened again
  await typeLine('exit')
  await sheet.getByText('terminal has ended.').waitFor()
  await shot('terminal-ended')
  await until(async()=>!alive(pid),'process gone after exit')
  await sheet.getByRole('button',{name:'Open again',exact:true}).click()
  await until(async()=>(await screen()).includes('ready'),'a fresh terminal opens')
  const second=await pidOf()
  assert.notEqual(second,pid)

  // Switching agents, then Detach
  await sheet.locator('.term-pick',{hasText:'Main'}).first().click()
  await until(async()=>(await sheet.locator('.term-note').innerText()).includes('Main'),'Main is shown')
  await term.getByRole('button',{name:'Detach',exact:true}).click()
  await term.getByText('Detached. The agent keeps running').waitFor()
  const nameless=await sheet.evaluate(box=>[...box.querySelectorAll('button,select,input,iframe')]
    .filter(b=>!(b.getAttribute('aria-label')||b.title||b.textContent.trim())).length)
  assert.equal(nameless,0,'unnamed controls in Terminals')
  await page.evaluate(()=>document.querySelector('#sheet [aria-label=Close]').focus())
  await page.keyboard.press('Escape')
  await until(async()=>!(await sheet.evaluate(d=>d.open)),'Escape closes the window when focus is outside the terminal')
  assert(alive(second))

  // From Who is here on a project's Overview
  const home=(await call('state')).agents.find(a=>a.name==='Scout').world
  await page.goto(new URL('/space.html?view=world&world='+home,page.url()).href)
  await page.locator('.overview-crew button',{hasText:'Scout'}).click()
  await sheet.getByText(/^Works on /).waitFor()
  await click('Terminal')
  await sheet.locator('.term-pick[aria-current]',{hasText:'Scout'}).waitFor()
  await until(async()=>(await screen()).includes('ready'),'terminal opened from the agent card')
  await sheet.getByRole('button',{name:'Close',exact:true}).click()

  // Phone width and reduced motion
  const phone=await browser.newContext({viewport:{width:375,height:760},reducedMotion:'reduce',isMobile:false})
  const small=await phone.newPage()
  small.setDefaultTimeout(10500)
  await watch(small)
  small.on('dialog',d=>d.accept())
  await small.goto(url)
  await small.waitForSelector('#nav button')
  await small.waitForTimeout(800)
  const fits=async what=>{
    const box=await small.locator('#sheet').boundingBox()
    assert(box&&box.x>=-1&&box.x+box.width<=376,what+' fits 375 px: '+JSON.stringify(box))
    const wide=await small.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1||
      document.getElementById('sheet').scrollWidth>document.getElementById('sheet').clientWidth+1)
    assert(!wide,what+' scrolls sideways')
  }
  await small.getByRole('button',{name:'Menu',exact:true}).click()
  await small.getByRole('button',{name:'Usage',exact:true}).click()
  await small.locator('#sheet').getByText('Agents running').first().waitFor()
  await fits('Usage')
  await shot('phone-budgets',small)
  await small.keyboard.press('Escape')
  await small.getByRole('button',{name:'Menu',exact:true}).click()
  await small.getByRole('button',{name:'Terminals',exact:true}).click()
  await small.locator('#sheet .term-pick',{hasText:'Scout'}).click()
  await small.frameLocator('iframe.term-frame').locator('.xterm-rows').getByText('ready').first().waitFor()
  await fits('Terminals')
  await shot('phone-terminal',small)
  const anim=await small.evaluate(()=>getComputedStyle(document.getElementById('sheet')).animationName)
  assert.equal(anim,'none','reduced motion stops the gather animation')
  console.log('tools-check: all steps passed')
})
