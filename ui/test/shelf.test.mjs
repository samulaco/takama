// Tests of a project's wall, ui/shelf.js.
import test from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'

test('an empty first wall response replaces Looking with the empty project hint',async()=>{
  const source=await readFile(new URL('../shelf.js',import.meta.url),'utf8')
  const fixture=`
    const api={wall:async()=>({items:[]})}
    const el=(tag,cls,text)=>({text,children:[],append(...nodes){this.children.push(...nodes)},
      replaceChildren(...nodes){this.children=nodes}})
    const input=()=>({value:''}), label=text=>({text})
  `
  const {shelf}=await import('data:text/javascript,'+encodeURIComponent(fixture+source.replace(/^import .*$/gm,'')))
  const box=shelf('empty',{scope:{current:()=>true}})
  const list=box.children[1]
  assert.equal(list.children[0].text,'Looking…')
  await box.refresh()
  assert.match(list.children[0].text,/No files yet/)
})
