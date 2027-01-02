// Test of every style file: a named value it uses is defined in a style file of the same page, or set by page code.
import test from 'node:test'
import assert from 'node:assert/strict'
import {readdir,readFile} from 'node:fs/promises'

const folder=new URL('../',import.meta.url)
const read=name=>readFile(new URL(name,folder),'utf8')

// The names a style sheet uses without a value to fall back on.
export function used(css){
  return [...new Set([...css.matchAll(/var\(\s*(--[\w-]+)\s*\)/g)].map(m=>m[1]))]
}
// The names a style sheet gives a value.
export function defined(css){
  return [...new Set([...css.matchAll(/(--[\w-]+)\s*:/g)].map(m=>m[1]))]
}
// The style files a page loads from its own folder.
export function sheets(html){
  return [...html.matchAll(/href="([\w-]+\.css)"/g)].map(m=>m[1])
}

test('the check finds a name with no value and leaves one with a fallback alone',()=>{
  assert.deepEqual(used('a{color:var(--ink);top:var(--top,4px)}'),['--ink'])
  assert.deepEqual(defined(':root{--ink:#fff; --soft : #aaa}'),['--ink','--soft'])
  assert.deepEqual(sheets('<link rel="stylesheet" href="space.css"><link href="vendor/x/x.css">'),['space.css'])
})

test('every named value a page’s styles use is defined for that page',async()=>{
  const files=await readdir(folder)
  const code=(await Promise.all(files.filter(f=>f.endsWith('.js')||f.endsWith('.html')).map(read))).join('\n')
  const set=new Set([...code.matchAll(/--[a-z][\w-]*/g)].map(m=>m[0]))
  const begun=[...code.matchAll(/['"`](--[a-z][\w-]*-)['"`]\s*\+/g)].map(m=>m[1])
  const given=name=>set.has(name)||begun.some(start=>name.startsWith(start))
  const missing=[]
  for(const page of files.filter(f=>f.endsWith('.html'))){
    const css=await Promise.all(sheets(await read(page)).map(async name=>[name,await read(name)]))
    const known=new Set(css.flatMap(([,text])=>defined(text)))
    for(const [name,text] of css)
      for(const value of used(text))if(!known.has(value)&&!given(value))missing.push(page+' · '+name+' · '+value)
  }
  assert.deepEqual(missing,[])
})

test('every style file belongs to a page',async()=>{
  const files=await readdir(folder)
  const loaded=new Set((await Promise.all(files.filter(f=>f.endsWith('.html')).map(async f=>sheets(await read(f))))).flat())
  assert.deepEqual(files.filter(f=>f.endsWith('.css')&&!loaded.has(f)),[])
})
