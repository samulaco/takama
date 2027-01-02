// Tests of what Main's side panel lists, ui/activity-model.js.
import test from 'node:test'
import assert from 'node:assert/strict'
import {activity,fileOf} from '../activity-model.js'

const worlds=[{id:'a',name:'Abe'},{id:'z',name:'Zed'}]
const state=(more={})=>({worlds,needs:[],agents:[],...more})
const item=(id,status,at,more={})=>({id,text:'Item '+id,status,updated_at:at,note:null,evidence:null,...more})
const plan=(open=[],recent_done=[])=>({open,recent_done})
const titles=rows=>rows.map(r=>r.title)

const busy={id:'w',world:'a',role:'worker',state:'running',busy:true,doing:{text:'Drawing'}}
test('while someone works, what is started comes first and then what is ready; the newest first in each',()=>{
  const plans=new Map([['a',plan([item('1','open','5'),item('2','doing','1'),item('3','ready','4'),item('4','doing','2')])]])
  const {going,left}=activity(state({agents:[busy]}),worlds,plans)
  assert.deepEqual([titles(going),titles(left)],[['Item 4','Item 2','Item 3'],['Item 1']])
})
test('work nobody is on is left open, not in progress, unless it moved within a day',()=>{
  const now=Date.parse('2026-12-30T12:00:00Z'), plans=new Map([['a',plan([item('1','ready','2026-12-30T11:00:00Z'),item('2','open','2026-12-30T11:00:00Z'),
    item('3','doing','2026-12-15T12:00:00Z'),item('4','doing','2026-12-30T09:00:00Z')])]])
  const {going,left}=activity(state(),worlds,plans,now)
  assert.deepEqual(going.map(r=>[r.title,r.news]),[['Item 4','Under way']])
  assert.deepEqual(left.map(r=>[r.title,r.news]),[['Item 3','Started, nobody is on it now'],['Item 1','Ready for its lead to look at'],['Item 2','Not started yet']])
})
test('a row says its latest note, else what its project is doing, else where it stands',()=>{
  const agents=[{id:'w',world:'a',role:'worker',state:'running',busy:true,doing:{text:'Drawing'}},{id:'p',world:'a',role:'pm',state:'running',busy:true,doing:{text:'Planning'}}]
  const news=(open,s=state({agents}))=>{const {going,left}=activity(s,worlds,new Map([['a',plan(open)]]));return [...going,...left].map(r=>r.news)}
  assert.deepEqual(news([item('1','doing','1',{note:'Second draft'})]),['Second draft'])
  assert.deepEqual(news([item('1','doing','1'),item('2','open','1')]),['Planning','Not started yet'])
  assert.deepEqual(news([item('1','doing','1')],state()),['Started, nobody is on it now'])
})
test('a project at work with nothing under way in its plan has a row of its own',()=>{
  const agents=[{id:'w',world:'z',role:'worker',state:'running',busy:true,doing:{text:'Drawing'}}]
  const {going}=activity(state({agents}),worlds,new Map())
  assert.deepEqual(going.map(r=>[r.world,r.title,r.news]),[['z','Zed','Drawing']])
})
test('completed holds what is done, the newest first, and leaves out what was dropped',()=>{
  const plans=new Map([['a',plan([],[item('1','done','1'),item('2','dropped','9')])],['z',plan([],[item('3','done','2',{evidence:'Projects/Zed/cut 2.mp4'})])]])
  const {done}=activity(state(),worlds,plans)
  assert.deepEqual(titles(done),['Item 3','Item 1'])
  assert.equal(done[0].file,'Projects/Zed/cut 2.mp4')
  assert.equal(done[1].news,'Finished')
})
test('what waits says who asks, and belongs to Main when its project is not known',()=>{
  const s=state({agents:[{id:'p',name:'Ada',world:'a',role:'pm',state:'idle'}],
    needs:[{kind:'decision',entry:'e1',agent:'p',world:'a',title:'Which one?'},{kind:'decision',entry:'e2',agent:'p',world:'gone',title:'And this?'}]})
  assert.deepEqual(activity(s,worlds,new Map()).waits.map(r=>[r.world,r.title,r.news]),[['a','Which one?','Ada asks'],['desk','And this?','Ada asks']])
})
test('a result opens a file only when it names one file and nothing else',()=>{
  assert.equal(fileOf('Projects/A/poster v2.png'),'Projects/A/poster v2.png')
  for(const text of [null,'','twelve pictures in WIP','score: 8/10','See https://example.com/a.png'])assert.equal(fileOf(text),null,String(text))
})
