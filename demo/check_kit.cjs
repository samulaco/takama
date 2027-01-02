// Runs a browser check: starts a disposable demo, opens its page, offers helpers to the check, and cleans up.
// A check fails when the page throws, writes an error to its console, or shows the words of a fault in its own code.
// The demo's vault, state and temporary files sit in one new folder, which is deleted at the end.
// AKI_EVIDENCE=<folder> keeps screenshots; PYTHON_BIN names the Python to use.
const {spawn,execFileSync}=require('node:child_process')
const {once}=require('node:events')
const fs=require('node:fs')
const net=require('node:net')
const os=require('node:os')
const path=require('node:path')
const assert=require('node:assert/strict')
const {chromium}=require('playwright-core')

const cwd=path.resolve(__dirname,'..')
const python=process.env.PYTHON_BIN||'python3'
const name=path.basename(require.main.filename,'-check.cjs'), shots=process.env.AKI_EVIDENCE

// What a line of Python prints, run in the code folder.
const py=code=>execFileSync(python,['-c',code],{cwd,maxBuffer:1<<26})

async function freePort(){
  const server=net.createServer()
  server.listen(0,'127.0.0.1')
  await once(server,'listening')
  const {port}=server.address()
  await new Promise(done=>server.close(done))
  return port
}

// `address` waits for the page's link; `stop` ends the demo, then deletes its folder.
async function startDemo(fixture,args){
  const root=fs.mkdtempSync(path.join(os.tmpdir(),'aki-'+name+'-')), tmp=path.join(root,'tmp'), port=await freePort()
  fs.mkdirSync(tmp)
  const child=spawn(python,['-u','demo/'+fixture,'--root',root,'--port',String(port),'--viewer-port',String(await freePort()),...args],
    {cwd,env:{...process.env,PYTHONDONTWRITEBYTECODE:'1',TMPDIR:tmp}})
  let said='', wrong=''
  child.stderr.on('data',data=>wrong+=data)
  const ended=new Promise(done=>child.once('exit',done).once('error',error=>{wrong+=error;done()}))
  const link=new Promise(done=>child.stdout.on('data',data=>{
    said+=data
    const found=said.match(/^demo: (http:\/\/127\.0\.0\.1:\d+\/#k=\S+)\n/m)
    if(found) done(found[1].replace('/#','/space.html#'))
  }))
  return {root,
    async address(){
      let timer
      const late=new Promise(done=>timer=setTimeout(done,20000))
      const url=await Promise.race([link,ended.then(()=>''),late])
      clearTimeout(timer)
      if(!url) throw Error('The demo did not start: '+wrong.slice(-1000))
      assert.equal(new URL(url).port,String(port))
      return url
    },
    async stop(){
      child.kill()
      await ended
      fs.rmSync(root,{recursive:true,force:true})
    }}
}

// Prints what the page showed when a step failed, and keeps a picture of it.
async function explain(error,browser,errors){
  const page=browser?.contexts().flatMap(context=>context.pages()).at(-1)
  if(page){
    const file=path.join(shots||os.tmpdir(),'aki-'+name+'-failure.png')
    await page.screenshot({path:file}).then(()=>console.error('Failure screenshot: '+file),()=>{})
    console.error(await page.locator('body').innerText({timeout:2000}).then(text=>text.slice(-480),()=>''))
  }
  if(errors.length) console.error('Page errors:',errors)
  console.error(error)
}

// What Chromium writes for a fault in the page's own code, as the owner would read it in a message on the page.
const FAULT=/(?:^|[.:] )[\w$.]+ is not (?:a function|defined|iterable|a constructor)\b|Cannot (?:read|set) propert(?:y|ies) of (?:undefined|null)|Cannot access '[^']+' before initialization|Assignment to constant variable|Maximum call stack size exceeded|is not valid JSON|Unexpected (?:token|end of (?:JSON )?input)|Cannot destructure property|Cannot convert undefined or null to object|Invalid array length/

// Console errors that say a rule of TAKAMA's held: the viewer kept an opened page's own script from running.
const BY_DESIGN=[/Executing inline script violates .*'script-src 'nonce-/,
  /Blocked script execution in '[^']*' because the document's frame is sandboxed/]

// Runs in the page: writes an error to the console when a short text that appears on it holds the words of a fault.
function listen(source){
  if(window.top!==window) return
  const fault=new RegExp(source), said=new Set()
  const read=text=>{
    if(!text||text.length>240||said.has(text)||!fault.test(text)) return
    said.add(text)
    console.error('The page showed a fault: '+text)
  }
  new MutationObserver(changes=>{
    for(const change of changes){
      if(change.type==='characterData') read(change.target.data)
      for(const node of change.addedNodes){
        if(node.nodeType===3) read(node.data)
        else if(node.nodeType===1){
          const texts=document.createTreeWalker(node,NodeFilter.SHOW_TEXT)
          while(texts.nextNode()) read(texts.currentNode.data)
        }
      }
    }
  }).observe(document,{subtree:true,childList:true,characterData:true})
}

const USUAL={
  fixture:'demo_host.py', args:[], // the demo to start, and more words for it
  context:{viewport:{width:1440,height:900},reducedMotion:'reduce'},
  timeout:10000, // ms a step waits for an element
  tries:120, every:100, // how often `until` looks, and ms between; its third word waits that many times longer
  prefix:'', // starts every screenshot's name
  expected:[], // patterns of console errors the check brings about on purpose, besides BY_DESIGN
  animations:'disabled', // 'allow' leaves motion on in screenshots
  before:()=>{}, // listeners and files needed before the page opens
  after:()=>{} // the check's own clean-up, once the demo has stopped
}

// Runs `steps` on the demo's page, with USUAL changed by `options`. A failed step ends the program with exit code 1,
// and so does an error on a watched page. `watch` adds a page the check opens in a window of its own, before it loads.
async function check(options,steps){
  const {fixture,args,context,timeout,tries,every,prefix,animations,expected,before,after}={...USUAL,...options}
  const demo=await startDemo(fixture,args), errors=[]
  const watch=async of=>{
    await of.addInitScript(listen,FAULT.source)
    of.on('pageerror',e=>errors.push(e.message))
    of.on('console',m=>{if(m.type()==='error'&&![...BY_DESIGN,...expected].some(known=>known.test(m.text()))) errors.push(m.text())})
  }
  let browser, failed
  try{
    const url=await demo.address()
    browser=await chromium.launch({args:['--enable-unsafe-swiftshader']})
    const window=await browser.newContext(context), page=await window.newPage()
    page.setDefaultTimeout(timeout)
    await watch(page)
    const kit={page,browser,context:window,url,root:demo.root,errors,watch,
      at:q=>page.locator(q).first(),
      click:title=>page.getByRole('button',{name:title,exact:true}).first().click(),
      // Comes out of a project with its Back button, to where the top bar is. Outside a project it does nothing.
      async out(){
        for(let i=0;await page.locator('body.in-project').count();i++){
          if(i>8) throw Error('Back did not come out of the project')
          const was=await page.locator('body').getAttribute('data-page')
          await page.getByRole('button',{name:'Back',exact:true}).first().click({timeout:2000}).catch(()=>{})
          await page.waitForFunction(p=>document.body.dataset.page!==p,was,{timeout:2000}).catch(()=>{})
        }
      },
      call:(method,...given)=>page.evaluate(([m,a])=>window.TAKAMA_SOURCE.host({token:window.TAKAMA_SOURCE.readToken(window)})[m](...a),[method,given]),
      async until(fn,what,longer=1){
        for(let i=0;i<tries*longer;i++){
          const found=await fn()
          if(found) return found
          await page.waitForTimeout(every)
        }
        throw Error('Timed out: '+(what||fn.toString().slice(0,110)))
      },
      async shot(title,of=page){
        if(!shots) return
        fs.mkdirSync(shots,{recursive:true})
        await of.screenshot({path:path.join(shots,prefix+title+'.png'),animations})
      }}
    await before(kit)
    await page.goto(url)
    await page.waitForSelector('#nav button')
    await steps(kit)
    assert.deepEqual(errors,[],'the page showed a fault, or its console has an error')
  }catch(error){
    failed=true
    await explain(error,browser,errors)
  }finally{
    await browser?.close()
    await demo.stop()
    after()
  }
  if(failed) process.exit(1)
}

module.exports={check,py,python,cwd,FAULT,listen}
