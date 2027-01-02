// Test of the board's parts: a name taken from `board` is one board.js holds or a part gives, what changes is read through `board`, and every part is made.
import test from 'node:test'
import assert from 'node:assert/strict'
import {readdir,readFile} from 'node:fs/promises'

const folder=new URL('../',import.meta.url)
const listed=list=>list.split(',').map(word=>word.trim().split(':')[0]).filter(Boolean)

// A file's code without its descriptions and its words in quotes.
const bare=source=>source.replace(/(^|\s)\/\/.*$/gm,'$1').replace(/'(?:[^'\\\n]|\\.)*'|"(?:[^"\\\n]|\\.)*"/g,"''")
// Whether code uses a name on its own: not after a dot, not as a key, not inside another word.
export const alone=(code,name)=>new RegExp('(?<![\\w$.-])'+name+'(?![\\w$-]|\\s*:)').test(code)
// What a file takes from `board`, what it gives to it, what it changes on it, and the part it makes. Only a part gives by its last `return`.
export function shares(source,isPart){
  const code=bare(source), takes=new Set(), gives=new Set(), named=new Set()
  for(const [,name] of code.matchAll(/\bboard\.(\w+)/g))takes.add(name)
  for(const [,list] of code.matchAll(/const \{([^}]*)\}=board\b/g))listed(list).forEach(name=>{takes.add(name);named.add(name)})
  for(const [,name] of code.matchAll(/^  board\.(\w+)=/gm))gives.add(name)
  const giving=isPart?/^  return \{([^}]*)\};?$/gm:/^  (?:const board=|Object\.assign\(board,)\{([^}]*)\}/gm
  for(const [,list] of code.matchAll(giving))listed(list).forEach(name=>gives.add(name))
  const changing=isPart?[]:[...code.matchAll(/^  board\.(\w+)=/gm)].map(([,name])=>name)
  return {code,takes,gives,named,changing,makes:code.match(/^export function (\w+)\(board\)/m)?.[1]}
}
async function files(){
  const found={}
  for(const name of (await readdir(folder)).filter(name=>/^board(-\w+)?\.js$/.test(name)).sort()){
    const source=await readFile(new URL(name,folder),'utf8')
    const read=shares(source,name!=='board.js')
    found[name]={source,...read,gives:name==='board.js'||read.makes?read.gives:new Set()}
  }
  return found
}

test('the check reads what a file takes and gives',()=>{
  const core=shares("  const board={opts,root};\n  board.view={x:0};   // board.nothing\n  Object.assign(board,{find,commit});\n  board.sync();\n  return {pins,add};\n",false)
  assert.deepEqual([[...core.gives],[...core.takes],core.makes,core.changing],[['view','opts','root','find','commit'],['view','sync'],undefined,['view']])
  const part=shares(
    "export function boardView(board) {\n  const {root,opts}=board;\n  function fit(){board.view=1;return {x:1};}\n  return {fit,zoom};\n}\n",true)
  assert.deepEqual([[...part.gives],[...part.takes],part.makes,[...part.named]],[['fit','zoom'],['view','root','opts'],'boardView',['root','opts']])
  assert.deepEqual(['x=view.x','x=board.view.x','{view:1}','review()','a?b:view','find(1)','list.find(f)']
    .map(code=>alone(code,code.includes('find')?'find':'view')),
    [true,false,false,false,true,true,false])
})
test('a name taken from the board is one it holds or a part gives',async()=>{
  const all=await files(), given=new Set(Object.values(all).flatMap(file=>[...file.gives])), wrong=[]
  assert.ok(given.size>60)
  for(const [name,file] of Object.entries(all))for(const taken of file.takes)if(!given.has(taken))wrong.push(name+' takes '+taken)
  assert.deepEqual(wrong,[])
})
test('nothing is given to the board that no one takes',async()=>{
  const all=await files(), unused=[]
  for(const [name,file] of Object.entries(all))for(const given of file.gives){
    const taken=Object.entries(all).some(([other,from])=>from.takes.has(given)&&(other!==name||name==='board.js'))
    if(!taken)unused.push(name+' gives '+given)
  }
  assert.deepEqual(unused,[])
})
test('what changes is read through the board, and its names are used nowhere on their own',async()=>{
  const all=await files(), changing=all['board.js'].changing, wrong=[]
  assert.ok(changing.length>=14)
  for(const [name,file] of Object.entries(all)){
    if(name!=='board.js'&&!file.makes)continue
    for(const one of changing)if(file.named.has(one)||alone(file.code,one))wrong.push(name+' uses '+one+' on its own')
    const others=Object.entries(all).filter(([other])=>other!==name).flatMap(([,from])=>[...from.gives])
    for(const one of others)
      if(!file.named.has(one)&&!file.gives.has(one)&&!changing.includes(one)&&alone(file.code,one))wrong.push(name+' uses '+one+' without the board')
  }
  assert.deepEqual(wrong,[])
})
test('board.js makes every part',async()=>{
  const all=await files(), parts=Object.values(all).map(file=>file.makes).filter(Boolean)
  assert.ok(parts.length>=8)
  const made=listed(all['board.js'].source.match(/for\(const part of \[([^\]]*)\]\)/)[1])
  assert.deepEqual([...made].sort(),[...parts].sort())
  for(const part of parts)assert.match(all['board.js'].source,new RegExp('import \\{[^}]*\\b'+part+'\\b[^}]*\\} from'))
})
