// Checks what a slash opens in a conversation: the agent's model and effort, a compact, a fresh start, its terminal, what is left
// of its plan and the skills it may use. Also a request an agent takes back.
// From the folder with start.py: NODE_PATH=<playwright> PYTHON_BIN=<python> node demo/slash-check.cjs
const assert=require('node:assert/strict')
const {check}=require('./check_kit.cjs')

check({prefix:'slash-'},async({page,at,call,until,shot})=>{
  await page.goto(new URL('/space.html?view=canvas&world=night-ferry',page.url()).href)
  const write=at('.dock .composer textarea'), list=at('.dock .slash')
  const lead=async()=>{const s=await call('state'),r=s.rooms.find(r=>r.world==='night-ferry'&&r.project);return s.agents.find(a=>a.id===r.lead)}
  const names=()=>list.getByRole('option').evaluateAll(all=>all.map(o=>o.querySelector('span')?.textContent||o.firstChild.textContent))
  await write.waitFor()
  await until(async()=>!(await lead()).busy,'the lead to finish what it is doing')

  // -- the list -----------------------------------------------------------------------------------
  await write.fill('/')
  await list.getByText('Weekly review').waitFor()
  assert.deepEqual(await names(),['Model and effort','Compact','Start fresh','Open its terminal','How full it is','Usage left','Poster critique','Weekly review'])
  await shot('list')
  await write.press('ArrowDown')
  assert.equal(await list.locator('[aria-selected=true]').innerText().then(t=>t.split('\n')[0]),'Compact')
  await write.press('Escape')
  assert.ok(await list.isHidden())
  await write.fill('/Users/owner')
  assert.ok(await list.isHidden(),'a path is not a command')
  // A skill puts its words in the write box and sends nothing
  await write.fill('/weekly')
  await write.press('Enter')
  assert.equal(await write.inputValue(),'Use the skill `Skills/weekly-review/SKILL.md`: ')
  // Words that name nothing go out as they are
  await write.fill('/hello there')
  await write.press('Enter')
  await page.locator('.dock .entry.mine',{hasText:'/hello there'}).waitFor()
  await until(async()=>!(await lead()).busy,'the lead to answer')

  // -- what is left of its plan -------------------------------------------------------------------
  const chip=at('.dock .plan-chip')
  await chip.waitFor()
  assert.match(await chip.getAttribute('aria-label'),/^The plan .+ runs on\. 5-hour limit: 88% left, resets .+\. This week: 75% left, resets /)
  await write.fill('/usage')
  assert.match(await list.innerText(),/Usage left\s+88% left · resets /)
  await write.press('Enter')
  const usage=page.locator('#sheet')
  await usage.getByRole('heading',{name:'Usage'}).waitFor()
  await usage.getByRole('meter',{name:'5-hour limit'}).first().waitFor()
  assert.deepEqual(await usage.getByRole('meter',{name:'5-hour limit'}).evaluateAll(all=>all.map(m=>m.getAttribute('aria-valuetext'))),['88% left','76% left'])
  await page.waitForTimeout(400)
  await shot('usage')
  await page.keyboard.press('Escape')

  // -- effort -------------------------------------------------------------------------------------
  const claude=page.getByRole('combobox',{name:'Claude models'}), effort=page.getByRole('combobox',{name:'Effort'})
  await write.fill('/effort')
  await write.press('Enter')
  await claude.waitFor()
  await claude.selectOption({label:'Haiku 9'})
  assert.equal(await effort.count(),0,'a model without levels shows none')
  await claude.selectOption({label:'Opus 9.1'})
  assert.deepEqual(await effort.locator('option').allTextContents(),['Default','Low','Medium','High','Extra high','Max'])
  await effort.selectOption({label:'Extra high'})
  await page.waitForTimeout(400)
  await shot('effort')
  await page.getByRole('combobox',{name:'ChatGPT models'}).selectOption({label:'Its own choice'})
  assert.equal(await effort.inputValue(),'xhigh','a level both models have is kept')
  await claude.selectOption({label:'Opus 9.1'})
  await page.getByRole('button',{name:'Use this model'}).click()
  await page.getByText(/now uses Opus 9\.1 with extra high effort/).waitFor()
  assert.match(await at('.dock .model-chip').innerText(),/Opus 9\.1 · Extra high/)
  await write.fill('Good morning')
  await write.press('Enter')
  await until(async()=>{const a=await lead();return a.effort==='xhigh'&&a.model==='opus'&&a.session&&!a.busy&&a.state!=='resting'},'the lead to start with its new effort')

  // -- a compact ----------------------------------------------------------------------------------
  await write.fill('/compact')
  await list.locator('[role=option]:enabled',{hasText:'Compact'}).waitFor()
  await write.press('Enter')
  await page.getByText(/is writing down what matters/).waitFor()
  await page.locator('.dock .at-work',{hasText:'Compacting its conversation'}).waitFor()
  await write.fill('/compact')
  assert.ok(await list.getByRole('option',{name:/^Compact/}).isDisabled(),'not twice')
  await shot('compacting')
  await write.fill('')
  await page.locator('.dock .entry',{hasText:'was compacted. It wrote down what matters'}).waitFor({timeout:40000})
  assert.equal((await lead()).state,'resting')
  assert.equal((await lead()).effort,'xhigh','it keeps its effort')
  await shot('compacted')
  await write.fill('Good evening')
  await write.press('Enter')
  await until(async()=>{const a=await lead();return a.session&&!a.busy&&a.state!=='resting'},'the lead to go on from its handoff')

  // -- a fresh start ------------------------------------------------------------------------------
  await write.fill('/clear')
  await list.locator('[role=option]:enabled',{hasText:'Start fresh'}).waitFor()
  await write.press('Enter')
  await page.getByRole('heading',{name:/^Start .+ fresh$/}).waitFor()
  await shot('fresh')
  await page.locator('#sheet').getByRole('button',{name:'Start fresh'}).click()
  await until(async()=>(await lead()).state==='resting','the lead to rest')
  assert.equal((await lead()).effort,'xhigh','it keeps its effort')
  await write.fill('/')
  await list.waitFor()
  assert.ok(!(await names()).includes('Open its terminal'),'a resting agent has no terminal')
  await write.fill('')

  // -- a request it takes back --------------------------------------------------------------------
  const room=(await call('state')).rooms.find(r=>r.world==='salt-flats'&&r.project).id
  const asks=async()=>(await call('state')).needs.filter(n=>n.title==='Say whether the cut can go out').length
  await call('post',room,'[demo:needs]')
  await until(async()=>await asks()===1,'the request')
  await call('post',room,'[demo:settled]')
  await until(async()=>await asks()===0,'the request to be taken back')
  await page.goto(new URL('/space.html?view=canvas&world=salt-flats',page.url()).href)
  await page.getByText('No longer needed: the cut went out with the sound mix').waitFor()
  await shot('taken-back')

  // -- on a phone ---------------------------------------------------------------------------------
  await page.setViewportSize({width:390,height:780})
  await at('.dock .composer textarea').fill('/')
  await list.waitFor()
  await page.waitForTimeout(300)
  await shot('phone')
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'nothing runs off the side')
})
