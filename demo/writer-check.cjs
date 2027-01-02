// Checks writing in Word and Markdown in a real browser, on the disposable demo it starts itself.
// From the folder with start.py: NODE_PATH=<playwright> PYTHON_BIN=<python> node demo/writer-check.cjs
// AKI_EVIDENCE=<folder> keeps screenshots.
const fs=require('node:fs')
const path=require('node:path')
const assert=require('node:assert/strict')
const {check,py}=require('./check_kit.cjs')
const FOLDER='Projects/Night Ferry/WIP/'
const original=py('import sys;sys.path.insert(0,"tests");import test_documents;sys.stdout.buffer.write(test_documents.docx())')

check({context:{viewport:{width:1360,height:850}},timeout:10500,
  before({page,root}){
    fs.writeFileSync(path.join(root,'vault',FOLDER,'Script.docx'),original)
    page.on('dialog',d=>d.accept())
  }
},async({page,at,click,shot,root})=>{
  const folder=path.join(root,'vault',FOLDER)
  const sheet=q=>page.locator('#sheet '+q).first()
  const open=file=>page.evaluate(f=>import('/files.js').then(m=>m.openFile(f)),FOLDER+file)
  const close=()=>at('#sheet [title="Close"]').click()
  // Selects part of paragraph i
  const select=(i,from,to)=>page.evaluate(([i,from,to])=>{
    const page=document.querySelector('.w-page')
    page.focus()
    const para=page.querySelector('.w-p[data-i="'+i+'"]'), walk=document.createTreeWalker(para,NodeFilter.SHOW_TEXT)
    let node,seen=0,a,b
    while((node=walk.nextNode())){
      if(!a&&from<=seen+node.length) a=[node,from-seen]
      if(!b&&to<=seen+node.length) b=[node,to-seen]
      seen+=node.length
    }
    getSelection().setBaseAndExtent(a[0],a[1],b[0],b[1])
  },[i,from,to])
  const caretEnd=i=>page.evaluate(i=>{
    const page=document.querySelector('.w-page')
    page.focus()
    const para=page.querySelector('.w-p[data-i="'+i+'"]'), r=document.createRange()
    r.selectNodeContents(para)
    r.collapse(false)
    getSelection().removeAllRanges()
    getSelection().addRange(r)
  },i)
  const blocks=file=>JSON.parse(py('from work import documents;import json,sys;print(json.dumps(documents.read_bytes(open(sys.argv[1],"rb").read())))'.replace('sys.argv[1]',JSON.stringify(path.join(folder,file)))))
  const wordsOf=b=>b.runs.map(r=>r.text).join('')
  await page.waitForTimeout(1200)

  // Reading, with reasons on locked paragraphs
  await open('Script.docx')
  await sheet('.prose.doc').waitFor()
  assert((await sheet('.prose.doc').innerText()).includes('Leaves at two & stays late.'))
  assert((await sheet('.w-p.locked').getAttribute('title')).includes("can't be changed"))
  await shot('Word-read')

  // Writing
  await click('Edit')
  await sheet('.w-page').waitFor()
  assert(await sheet('[title="Save new version"]').isDisabled(), 'nothing to save yet')
  await shot('Word-edit')
  assert((await page.locator('#sheet .w-flip svg').count())>=1,'the redo arrow is drawn')
  await select(2,0,6)
  await at('#sheet [title="Bold (cmd+B)"]').click()
  await at('#sheet [aria-label="Text size"]').selectOption('18')
  await at('#sheet [title="Yellow"]').click()
  await select(1,0,7)
  await at('#sheet [aria-label="Paragraph style"]').selectOption('h2')
  await caretEnd(2)
  await page.keyboard.type(' Really.')
  await page.keyboard.press('Enter')
  await page.keyboard.press('Meta+B')
  await page.keyboard.type('Bold start')
  await page.keyboard.press('Meta+B')
  await page.keyboard.type(' then plain')
  await page.keyboard.press('Meta+Z')
  await page.keyboard.press('Meta+Shift+Z')
  assert((await sheet('.w-p[data-i="3"]').innerText()).includes('Bold start then plain'))
  assert.equal(await sheet('.w-p[data-i="3"] .w-r').first().evaluate(n=>getComputedStyle(n).fontWeight),'700')
  await shot('Word-edited')
  // Joining and splitting paragraphs
  await page.keyboard.press('Home')
  await page.keyboard.press('Backspace')
  assert(await sheet('.w-p[data-i="3"]').count()===0||(await sheet('.w-p[data-i="3"]').innerText()).includes('First stop'),'joined')
  await page.keyboard.press('Meta+Z')
  // Paste is plain text
  await page.evaluate(()=>{
    const data=new DataTransfer()
    data.setData('text/plain','pasted')
    data.setData('text/html','<b onclick="x">html</b><img src=x onerror=alert(1)>')
    document.querySelector('.w-page').dispatchEvent(new ClipboardEvent('paste',{clipboardData:data,bubbles:true,cancelable:true}))
  })
  assert.equal(await sheet('.w-page img').count(),0)
  // Closing keeps the work
  await close()
  await open('Script.docx')
  await sheet('.prose.doc').waitFor()
  await click('Continue editing')
  await sheet('.w-page').waitFor()
  assert((await sheet('.w-p[data-i="2"]').innerText()).includes('Really.'),'the draft came back')
  await click('Save new version')
  const note=at('textarea[placeholder="What should change?"]')
  await note.waitFor()
  assert((await note.inputValue()).includes('Script.docx'))
  await close()
  assert.deepEqual(fs.readFileSync(path.join(folder,'Script.docx')),original,'the original is untouched')
  assert(fs.existsSync(path.join(folder,'Script-v2.docx')))

  // The new version holds the changes
  await open('Script-v2.docx')
  await sheet('.prose.doc').waitFor()
  const saved=blocks('Script-v2.docx')
  assert.equal(wordsOf(saved[2]),'Leaves at two & stays late. Really.')
  assert.equal(saved[1].style,'h2')
  assert(saved[2].runs[0].b&&saved[2].runs[0].size===18&&saved[2].runs[0].mark==='yellow',JSON.stringify(saved[2].runs[0]))
  assert.equal(wordsOf(saved[3]),'Bold start then plain')
  assert.equal(saved[3].runs[0].b,true)
  assert.equal(saved[3].runs.at(-1).b,false)
  await shot('Word-saved')
  await close()

  // A narrow screen
  await page.setViewportSize({width:375,height:812})
  await open('Script-v2.docx')
  await click('Edit')
  await sheet('.w-page').waitFor()
  await shot('Word-narrow')
  const wide=await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth)
  assert(!wide,'no sideways scroll at 375 px')
  await close()
  await page.setViewportSize({width:1360,height:850})

  // Markdown
  await open('Lookdev notes.md')
  await click('Edit')
  const pad=sheet('textarea.pad')
  await pad.waitFor()
  await pad.evaluate(box=>{box.focus();box.setSelectionRange(box.value.indexOf('Warm light'),box.value.indexOf('Warm light')+10)})
  await at('#sheet [title="Highlight"]').click()
  assert((await pad.inputValue()).includes('==Warm light=='))
  await at('#sheet [title="Highlight"]').click()
  assert(!(await pad.inputValue()).includes('=='),'toggles off')
  await at('#sheet [title="Highlight"]').click()
  await page.keyboard.press('Meta+B')
  assert((await pad.inputValue()).includes('**'),'cmd+B in the note')
  await page.keyboard.press('Meta+Z')
  assert(!(await pad.inputValue()).includes('**'),'the browser’s own undo still works')
  await shot('Markdown-bar')
  await click('Save new version')
  await sheet('mark').waitFor({state:'attached'}).catch(()=>{})
  await close()
  assert(fs.existsSync(path.join(folder,'Lookdev notes-v2.md')))
  assert(fs.readFileSync(path.join(folder,'Lookdev notes-v2.md'),'utf8').includes('==Warm light=='))
  await open('Lookdev notes-v2.md')
  await sheet('mark').waitFor()
  await shot('Markdown-highlight')
  console.log('Word read, edit, save, resume, narrow screen and the Markdown bar passed')
})
