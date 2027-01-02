// Test of every page file: a name it imports is not declared again inside it, where the new one would hide the import.
import test from 'node:test'
import assert from 'node:assert/strict'
import {readdir,readFile} from 'node:fs/promises'

const folder=new URL('../',import.meta.url)

// The names a file imports, each under the name it uses for it.
export function imported(source){
  const names=[]
  for(const [,list] of source.matchAll(/^import\s*(?:\w+\s*,\s*)?\{([^}]*)\}\s*from/gm))
    for(const part of list.split(','))if(part.trim())names.push(part.trim().split(/\s+as\s+/).at(-1))
  for(const [,name] of source.matchAll(/^import\s+(\w+)\s*(?:,|from)/gm))names.push(name)
  return names
}
// The imported names a `let`, `const` or `var` line gives a new value: [line number, name].
export function hidden(source){
  const names=imported(source), found=[]
  source.split('\n').forEach((line,n)=>{
    const declared=line.match(/\b(?:let|const|var)\s[^;]*/g)||[]
    for(const name of names)
      if(declared.some(part=>new RegExp('(?:^(?:let|const|var)\\s+|,\\s*)'+name+'\\s*=(?![=>])').test(part)))found.push([n+1,name])
  })
  return found
}

test('the check finds a hidden import and leaves a use alone',()=>{
  const head="import {told,wall} from './m.js'\n"
  assert.deepEqual(hidden(head+'let data=1, told=null'),[[2,'told']])
  assert.deepEqual(hidden(head+'const wall=[]'),[[2,'wall']])
  assert.deepEqual(hidden(head+'const said=told(1), same=told===wall, each=told=>told'),[])
})
test('no page file hides a name it imports',async()=>{
  const files=(await readdir(folder)).filter(name=>name.endsWith('.js'))
  assert.ok(files.length>50)
  const wrong=[]
  for(const name of files)for(const [line,hid] of hidden(await readFile(new URL(name,folder),'utf8')))wrong.push(name+':'+line+' '+hid)
  assert.deepEqual(wrong,[])
})
