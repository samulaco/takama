// A project's canvas, shared by the owner and its agents, with its conversation beside it (dock.js).
// A project can have several canvases. Main has one of its own, in the panel beside its conversation (main-panel.js).
import {api,$,el,btn,action,row,label,grow,input,modal,sheet,toast,fail,basename,projectName} from './surface.js'
import {createBoard} from './board.js'
import {journal} from './journal.js'
import {chat} from './chat.js'
import {dock} from './dock.js'
import {deskControls} from './hermes.js'
import {openFile,kindOf,hasSmall,DRAG} from './files.js'
import {drawFile,drawObject,joined,toneOf} from './objects.js'
import {shelf} from './shelf.js'
import {threadList} from './thread-list.js'
import {docTools} from './doctools.js'
import {shareNode} from './commons.js'
import {hasLine} from './line-model.js'
import {lineView} from './line.js'
import {replayer} from './replay.js'
import {nameOf} from './pointing-model.js'
import {carried,datedBoards,dayOf,inBoard,isDated} from './dated-model.js'
import {openAgreed,read,writeLine} from './agreed.js'
import {mainPanel} from './main-panel.js'
import {hereRow,companyOf} from './here.js'
import {boardNotes} from './notes-board.js'
import {goToNote} from './notes-list.js'

// -- remembered on this device --------------------------------------------------------------------
const VIEW='takama.space.view.'
const SEEN='takama.space.seen.'
const SMALL='takama.canvas.small'
const NARROW=900
const POLL=1300   // milliseconds
const remembered=key=>{try{return JSON.parse(localStorage.getItem(VIEW+key))}catch{return null}}
const remember=(key,view)=>{try{localStorage.setItem(VIEW+key,JSON.stringify(view))}catch{}}

// Whether the owner came for something on the canvas.
const comesTo=o=>Boolean(o.focus||o.place||o.board||o.note||o.history)

// -- one open canvas ------------------------------------------------------------------------------
// Canvases left open in this tab, kept with their DOM, tool, selection, undo and drafts.
const resting=new Map()

// Opens a project's canvas in `scope.stage`. Returns the session the page suspends, resumes, refreshes and destroys.
export async function workspace(scope){
  const {stage:whole,options,id:world}=scope, trial=options.experiment||null
  // Main's board has a box of its own, which its panel shows and hides.
  const main=world==='desk'&&!trial, stage=main?el('div','main-board'):whole
  const last='takama.space.canvas.'+world
  let wanted=options.experiment||options.place||options.focus&&!options.board?world:options.board
  if(!wanted) try{wanted=localStorage.getItem(last)}catch{}
  const space=await api.space(world,null,wanted||world).catch(()=>api.space(world))
  if(!scope.current()) return
  const sheetId=space.board
  try{localStorage.setItem(last,sheetId)}catch{}
  const cached=resting.get(sheetId)
  if(cached&&!options.experiment){
    resting.delete(sheetId)
    return cached.resume(scope,space)
  }
  const name=projectName(scope.state,world)
  const area=el('section','board-area'), side=el('aside','glass rail beside')
  const saved=el('button','save-state')
  saved.type='button'
  if(main)whole.append(side,stage)
  stage.append(...main?[area]:[area,side])
  const chats=new Map()
  let board, talk, panel, notes, points=()=>{}, recount=()=>{}
  const who=id=>{
    const a=scope.state.agents.find(a=>a.id===id)
    return {name:a?.name||'An agent',color:toneOf(id,space.profiles)}
  }
  const store=journal(space,saved,next=>mount(next.nodes),
    {bring:(...change)=>board?board.receive(...change):true,arrived,nodes:()=>board.getNodes(),who,canvases:list=>recount(list)})


  // -- the board and its objects ------------------------------------------------------------------
  const place=(path,x,y)=>{panel?.show('canvas');return board.add({kind:'file',path,title:basename(path)},x,y)}
  const open=path=>openFile(path,{place})
  const renderFile=(box,node,{small}={})=>drawFile(box,node,{board:()=>board,open,small}), small=node=>hasSmall(node.path)
  function mount(nodes){
    notes?.destroy()
    board?.destroy()
    board=createBoard(area,{
      nodes,view:beside(remembered(sheetId)),frame:clear,moved:()=>notes?.place(),
      ...(trial?{}:{comment:(anchor,at)=>notes.write(anchor,at)}),
      onViewChange:view=>{remember(sheetId,{...view,beside:taken});report()},
      onChange:next=>{if(!trial){store.change(next);recount()}points()},
      history:()=>store.history().catch(fail),
      openFile:open,ask,shape,who,toast,share:node=>shareNode(node,{go:scope.go}),
      ...(trial?{}:{dated:true,toCanvas}),
      hasLine,follow:id=>line.follow(id),tryWay,remember:draft=>writeLine(world,name,{draft}),
      study:connect,docTools:(bar,node,button)=>docTools(bar,node,button,{board:()=>board,place}),
      renderFile,
      hasSmall:small,
      renderCustom:instrument
    })
    if(!trial) notes=boardNotes(area,board,sheetId,{open})
  }
  // Moves the view when the conversation takes room on the right, so the middle stays in the middle.
  let taken=0
  const beside=view=>view&&{...view,x:view.x+((view.beside||0)-taken)/2}
  function makeRoom(){
    const before=taken
    taken=talk.taken
    if(board&&before!==taken) board.setView(beside({...board.getView(),beside:before}))
    report()
  }
  const keepNote=text=>{panel?.show('canvas');board.focus([board.add({kind:'note',text,w:380,h:360})],false)}
  // What a message can point at on this canvas. `elsewhere` holds the project's first canvas and the Commons.
  const onBoard=()=>board?board.getNodes().map(n=>({id:n.id,name:nameOf(n),where:'On this canvas',
    over:on=>board.mark([n.id],on),go:()=>{if(narrow.matches)talk?.show(false);panel?.show('canvas');board.focus([n.id])}})).filter(t=>t.name):[]
  let elsewhere=[]
  // Draws a conversation, or an object an agent proposed.
  function instrument(box,node){
    if(node.kind==='chat'){
      const words=chat(box,node.thread,{scope,place,things:onBoard})
      if(node.thread===scope.state.desk) deskControls(box,words,scope,keepNote)
      chats.set(node.thread,words)
      return ()=>{words.destroy();if(chats.get(node.thread)===words) chats.delete(node.thread)}
    }
    return drawObject(box,node,{board:()=>board,study,
      say:(text,ids)=>{asking(ids);talkAbout(text,[],board.getNodes().filter(n=>ids.includes(n.id)))}})
  }

  // -- documents joined to one task ---------------------------------------------------------------
  // Adds a card with an arrow from each document: below a row of them, beside a column.
  function connect(nodes){
    const from=nodes.filter(n=>!['chat','study','arrow','stroke'].includes(n.kind)), id='b-'+crypto.randomUUID()
    const left=Math.min(...from.map(n=>n.x)), right=Math.max(...from.map(n=>n.x+n.w)), top=Math.min(...from.map(n=>n.y)), low=Math.max(...from.map(n=>n.y+n.h))
    const under=right-left>=low-top
    board.addAll([{id,kind:'study',title:'Together',text:'',x:under?(left+right)/2-170:right+130,y:under?low+110:(top+low)/2-132,w:340,h:264},
      ...from.map(n=>({kind:'arrow',color:'#b8dcfc',from:{id:n.id,u:.5,v:.5},to:{id,u:.5,v:.5}}))])
    board.focus([id,...from.map(n=>n.id)],false)
    requestAnimationFrame(()=>$(`.tb-item[data-id="${id}"] textarea`,area)?.focus({preventScroll:true}))
  }
  // Sends what is joined to a card, with the owner's words, to whoever leads here.
  async function study(node,text){
    const to=lead()
    if(!to) return scope.start(world)
    const all=joined(board.getNodes(),node.id), files=all.filter(n=>n.kind==='file'), words=all.filter(n=>n.text?.trim())
    if(!all.length) throw Error('Draw an arrow from a document to this card first.')
    board.tune(node.id,{[node.id]:{text,asked:new Date().toISOString()}},true)
    await store.flush()
    await api.saveSpace({world,board:sheetId,asking:[node.id,...all.map(n=>n.id)].slice(0,40)})
    await api.post(to.thread,[text,...words.map(n=>`> ${n.text.trim().replace(/\n/g,'\n> ')}`),
      `These ${all.length} are connected on the canvas${where()}. Put what you make there too, connected from their card.`].join('\n\n'),null,
      files.slice(0,10).map(n=>({path:n.path})))
    pendingTool(all,'Working on '+all.length+' together')
  }
  // Names this canvas in a message to an agent.
  const where=()=>sheetId===world?'':` “${space.canvases.find(c=>c.id===sheetId)?.name}” (board ${sheetId})`

  // -- talking about what is here -----------------------------------------------------------------
  // The thread that leads here: Main's desk, or the project's room.
  function lead(){
    if(world==='desk') return scope.state.main&&scope.state.desk?{thread:scope.state.desk}:null
    const room=scope.state.rooms.find(r=>r.world===world&&r.project)
    return room?{thread:room.id}:null
  }
  function talkAbout(text,files=[],about=[]){
    if(!lead()) return scope.start(world)
    talk.quote(text,files)
    if(about.length&&!narrow.matches) board.focus(about.map(n=>n.id),false)
  }
  // Tells the host which objects the owner means; agents read them as robin_asked_about in read_space.
  const asking=ids=>{if(!trial) store.flush().then(()=>api.saveSpace({world,board:sheetId,asking:ids.slice(0,40)})).catch(()=>{})}
  // Puts the selected objects in the message as text and files, readable without the board.
  function ask(nodes){
    const files=nodes.filter(n=>n.kind==='file').map(n=>n.path)
    const words=nodes.filter(n=>n.text?.trim()||isDated(n)).map(n=>`> ${isDated(n)?'board':n.kind}: ${(isDated(n)?`${n.title||'no name'} (${dayOf(n)}, id ${n.id})`:n.text.trim()).replace(/\n/g,'\n> ')}`)
    asking(nodes.filter(n=>n.kind!=='chat').map(n=>n.id))
    talkAbout([...words,'About '+(nodes.length>1?'these':'this')+' on the canvas'+where()+': '].join('\n\n').trimStart(),files,nodes.filter(n=>n.kind!=='chat'))
  }
  // Asks the project's lead for a panel for the selected objects.
  function shape(nodes){
    $('.shape',stage)?.remove()
    const to=lead()
    if(!to) return scope.start(world)
    const files=nodes.filter(n=>n.kind==='file'), pictures=files.filter(n=>['image','video'].includes(kindOf(n.path)))
    const words=nodes.filter(n=>['note','text','rect','ellipse'].includes(n.kind))
    const ideas=[pictures.length&&'Try different light and colour',pictures.length===1&&'Find the strongest crop',
      nodes.length>2&&'Compare layouts',words.length&&'Try type sizes and weights'].filter(Boolean).slice(0,3)
    const write=input('What do you want to try or decide?'), box=el('form','glass shape')
    const close=()=>box.remove()
    const make=async text=>{
      if(!text.trim()){write.focus();return}
      await store.flush()
      await api.saveSpace({world,board:sheetId,asking:nodes.map(n=>n.id).slice(0,40)})
      await api.post(to.thread,
        text.trim()+`\n\nMake me a panel for this on the canvas${where()}, beside ${nodes.length>1?'the '+nodes.length+' objects':'the object'} I selected.`,
        null,files.slice(0,10).map(n=>({path:n.path})))
      close()
      pendingTool(nodes)
    }
    box.onsubmit=e=>{e.preventDefault();make(write.value).catch(fail)}
    box.onkeydown=e=>{if(e.key==='Escape'){e.stopPropagation();close()}}
    const go=btn('Ask for it',()=>make(write.value),'send','pill primary')
    box.append(row(el('h2','','A tool for '+(nodes.length>1?'these '+nodes.length:'this')),grow(),action('Close','close',close)),row(write,go))
    if(ideas.length) box.append(row(...ideas.map(text=>btn(text,()=>{write.value=text;write.focus()}))))
    box.lastChild.classList.add('wrap')
    stage.append(box)
    write.focus()
  }

  // -- what agents did here -----------------------------------------------------------------------
  const edits=el('section','edits')
  edits.setAttribute('aria-label','Agents on this canvas')
  stage.append(edits)
  let waitingNote, toolFor=[]
  // A card that stays until the lead's next edit arrives.
  function pendingTool(nodes,doing){
    const lead=world==='desk'?scope.state.agents.find(a=>a.id===scope.state.main):scope.state.agents.find(a=>a.world===world&&a.role==='pm')
    const me=who(lead?.id||world)
    waitingNote?.remove()
    toolFor=nodes.map(n=>n.id)
    waitingNote=el('article','glass edit-note waiting')
    waitingNote.style.setProperty('--tone',me.color)
    waitingNote.append(row(el('b','',lead?.name||'The lead'),grow(),action('Close','close',()=>waitingNote.remove())),
      el('p','',doing||'Making a tool for '+(nodes.length>1?nodes.length+' objects':'this')))
    edits.prepend(waitingNote)
  }
  // One card per edit, with Show and Undo; the newest three stay.
  function noteEdit(edit,earlier){
    const me=who(edit.by), card=el('article','glass edit-note')
    card.style.setProperty('--tone',me.color)
    card.append(row(el('b','',me.name),earlier?label('while you were away'):null,grow(),action('Close','close',()=>card.remove())),
      el('p','',edit.note||'Changed the canvas'),
      row(btn('Show',()=>board.focus(edit.ids)),btn('Undo',async()=>{
        await store.undoEdit(edit.revision)
        card.remove()
        toast('Undone. '+me.name+' can see that you undid it.')
      })))
    edits.prepend(card)
    while(edits.childElementCount>3) edits.lastChild.remove()
  }
  const seenAt=id=>{try{return Number(localStorage.getItem(SEEN+id)??Infinity)}catch{return Infinity}}
  const seen=()=>{try{localStorage.setItem(SEEN+sheetId,store.data().revision)}catch{}}
  // Shows what agents just saved. A new panel is framed two frames later, once it has measured its controls.
  function arrived(list){
    if(!board||!scope.current()) return
    if(list.length) waitingNote?.remove()
    points()
    recount()
    const ids=list.flatMap(e=>e.ids), work=board.getNodes().filter(n=>n.kind!=='chat')
    if(work.length&&work.every(n=>ids.includes(n.id))) board.focus(ids,false)
    if(toolFor.length&&work.some(n=>n.kind==='panel'&&ids.includes(n.id))){
      const target=board, group=[...toolFor,...ids]
      toolFor=[]
      requestAnimationFrame(()=>requestAnimationFrame(()=>{
        if(scope.current()&&target===board)board.focus(group,false)
      }))
    }
    here.edits(list)
    if(list.length)panel?.news()
    company()
    talk?.repoint()
    report()
    for(const edit of list){
      noteEdit(edit)
      board.visit({id:edit.by,...who(edit.by),ids:edit.ids}).catch(()=>{})
    }
    seen()
  }
  // -- the files beside it ------------------------------------------------------------------------
  // The switch that lets agents edit this project's canvases.
  function permission(){
    let on=space.agents_edit!==false
    const b=el('button','switch')
    b.type='button'
    b.setAttribute('role','switch')
    b.append(el('span','muted','Agents can edit'),el('i',''))
    const draw=()=>b.setAttribute('aria-checked',String(on))
    b.title='Project agents can read shared board objects. This switch controls editing.'
    b.onclick=async()=>{
      b.disabled=true
      try{
        await store.flush()
        const result=await api.saveSpace({world,agents:!on})
        on=result.agents_edit
        draw()
      }catch(err){fail(err)}finally{b.disabled=false}
    }
    draw()
    const line=el('div','permission')
    line.append(b)
    return line
  }
  const fold=on=>{side.classList.toggle('folded',on);toggle.setAttribute('aria-expanded',String(!on));report()}
  // Small, the rail shows only the list of conversations. The owner's choice holds from one project to the next.
  const toggle=action(main?'Show or hide names':'Show or hide files','panel',()=>{
    const on=!side.classList.contains('folded')
    if(!narrow.matches)try{localStorage.setItem(SMALL,on?'1':'0')}catch{}
    fold(on)
  })
  // Main has no page of its own, so its agreements open from here.
  const agreed=main?btn('What Main agreed',()=>openAgreed(world,name),'check','shelf-agreed'):null
  if(agreed){
    agreed.hidden=true
    read(world).then(items=>{agreed.hidden=!items.length}).catch(()=>{})
  }
  const projects=trial?null:threadList(world,{state:()=>scope.state,go:scope.open})
  const files=shelf(world,{scope,place,open})
  side.append(...[row(toggle,el('h2','',name),grow(),
    action('Open a project','plus',()=>scope.project())),
    projects,...main?[]:[files,permission(),row(grow(),saved)]].filter(Boolean))
  const narrow=matchMedia('(max-width:'+(NARROW-1)+'px)'),
    refold=()=>{let small=true;try{small=localStorage.getItem(SMALL)!=='0'}catch{};fold(narrow.matches||small)}
  narrow.addEventListener('change',refold)

  // -- what is in sight ---------------------------------------------------------------------------
  // The part of the page nothing covers, in pixels.
  function clear(){
    if(main)return {x:25,y:56,w:Math.max(160,area.clientWidth-50),h:Math.max(160,area.clientHeight-146)}
    const left=narrow.matches?0:side.offsetLeft+side.offsetWidth
    return {x:left+25,y:124,w:Math.max(160,area.clientWidth-left-50-(talk?.taken||0)),h:area.clientHeight-214}
  }
  // Tells the host which part of the canvas the owner sees and what covers it, for agents placing work.
  let telling, told=0
  function report(){
    clearTimeout(telling)
    telling=setTimeout(()=>{
      if(trial||!board||document.hidden||!scope.current()||panel&&!panel.canvas) return
      told=Date.now()
      const f=clear(), wide=area.clientWidth, top=main?0:74, all={x:0,y:top,w:wide,h:area.clientHeight-top}
      const covered=narrow.matches||main?[]:[{x:0,y:74,w:f.x-25,h:all.h},{x:wide-(talk?.taken||0),y:74,w:talk?.taken||0,h:all.h}]
      api.saveSpace({world,board:sheetId,view:board.onPage(all),taken:covered.filter(r=>r.w>0).map(board.onPage)}).catch(()=>{})
    },450)
  }
  refold()

  // -- the conversation beside it -----------------------------------------------------------------
  if(main){
    const tools=row(agreed,permission(),saved)
    tools.classList.add('main-tools')
    panel=mainPanel(whole,{scope,files,tools,board:stage,open,changed:report})
    if(comesTo(options))panel.show('canvas')
  }
  if(!trial) talk=dock(whole,{scope,world,name,place:path=>place(path),keep:keepNote,moved:()=>{if(talk)makeRoom()},
    talk:Boolean(options.talk||options.draft),work:comesTo(options),
    openNote:note=>{
      if(note.board!==sheetId)return goToNote(scope,world,note,place)
      panel?.show('canvas')
      return notes.show(note.id)
    },things:()=>[...onBoard(),...elsewhere]})
  if(talk) makeRoom()
  if(!trial) Promise.all([sheetId===world?{nodes:[]}:api.space(world),api.explore({commons:{}})]).then(([first,{pieces}])=>{
    if(!scope.current()) return
    elsewhere=[...first.nodes.map(n=>({id:n.id,name:nameOf(n),where:'On the first canvas',go:()=>scope.go('canvas',world,{board:world,focus:[n.id]})}))
      .filter(t=>t.name),
      ...pieces.map(p=>({id:p.id,name:p.title,quotedOnly:true,where:'In the Commons, by '+p.name,
        go:()=>scope.go('explore','desk',{side:'commons',piece:p.id})}))]
    talk.repoint()
  }).catch(()=>{})

  // -- canvases as tabs ---------------------------------------------------------------------------
  const tabs=el('nav','glass sheets')
  tabs.setAttribute('aria-label','Canvases')
  const change=async canvas=>(await api.saveSpace({world,canvas})).canvases
  // Each press goes to the next difference nobody has settled.
  const openPoints=btn('',()=>{
    const left=differences()
    if(!left.length) return
    const at=left[turn++%left.length]
    board.focus([at.id,at.anchor?.id].filter(Boolean),false)
    board.select([at.id])
  },null,'tab open-points')
  let turn=0
  const line=lineView(stage,{board:()=>board,who,inCommons:piece=>scope.go('explore','desk',{side:'commons',piece})})
  const replay=replayer(stage,{world,board:sheetId,who,flush:()=>store.flush(),current:()=>scope.current(),
    make:(box,nodes)=>createBoard(box,{nodes,quiet:true,tools:[],view:board.getView(),who,renderFile,hasSmall:small,renderCustom:instrument})})
  // Opens a copy of this canvas to try what an agent saw differently.
  async function tryWay(point){
    await store.flush()
    const words=(point.text||'').split(/[.!?\n]/)[0].trim()||'Another way'
    const made=await api.saveSpace({world,canvas:{id:sheetId,way:point.id,name:words.length>28?words.slice(0,27).trim()+'…':words}})
    await scope.go('canvas',world,{board:made.board})
  }
  const here=hereRow(stage,{scope,world,board:sheetId,profiles:()=>space.profiles,focus:ids=>board.focus(ids,false),
    exists:id=>board.getNodes().some(n=>n.id===id)})
  projects?.under(here.element)
  here.edits(space.history||[])
  const company=()=>board?.company(companyOf(scope.state,world,sheetId).map(a=>({...a,...who(a.id)})))
  function differences(){return board?board.getNodes().filter(n=>n.kind==='callout'&&n.stance==='differs'&&!n.settled):[]}
  points=()=>{
    const n=differences().length
    openPoints.hidden=!n
    openPoints.lastChild.textContent=n===1?'1 difference':n+' differences'
    openPoints.title='Show where agents see it differently'
  }
  points()
  // Draws the tabs again when the number of dated boards or anything about the canvases changed.
  let dated=0
  recount=(list=space.canvases)=>{
    const n=datedBoards(board?.getNodes()||[]).length
    if(n===dated&&JSON.stringify(list)===JSON.stringify(space.canvases)) return
    dated=n
    drawTabs(list)
  }
  function drawTabs(list){
    space.canvases=list
    const open=list.filter(c=>!c.closed)
    tabs.replaceChildren(...(open.length>1?open:[]).map(c=>{
      const tab=btn(c.name,()=>c.id===sheetId?rename(c):scope.go('canvas',world,{board:c.id}),null,'tab'), here=c.id===sheetId
      tab.title=here?'Rename or close '+c.name:c.name
      tab.setAttribute('aria-current',here?'page':'false')
      if(!here&&c.revision>seenAt(c.id)){
        tab.classList.add('changed')
        tab.title+=' · changed since you were there'
      }
      return tab
    }),world==='desk'?'':action('New canvas','plus',()=>newCanvas(board=>scope.go('canvas',world,{board}))),openPoints)
    if(dated>1) tabs.append(action('Boards by date','boards',chooseBoard))
    if((space.history||[]).length>1) tabs.append(action('Play back how it was made','play',()=>replay.play().catch(fail)))
    const shut=list.filter(c=>c.closed)
    if(shut.length) tabs.append(action('Closed canvases','history',()=>{
      const box=modal('Closed canvases')
      for(const c of shut) box.append(btn(c.name,async()=>{
        await change({id:c.id,closed:false})
        sheet.close()
        await scope.go('canvas',world,{board:c.id})
      },'canvas','list-item'))
    }))
  }
  // Asks for a name, adds a canvas, and hands over its id.
  function newCanvas(then,box=modal('New canvas'),{hint='Name, such as a film or a part of the project',done='Add'}={}){
    const name=input(hint), add=async()=>{
      if(!name.value.trim()){name.focus();return}
      const made=await api.saveSpace({world,canvas:{name:name.value.trim()}})
      sheet.close()
      await then(made.board)
    }
    name.maxLength=60
    name.onkeydown=e=>{if(e.key==='Enter') add().catch(fail)}
    box.append(name,row(grow(),btn(done,add,'check','pill primary')))
    name.focus()
  }
  // The dated boards, newest first, to go to one.
  function chooseBoard(){
    const box=modal('Boards by date'), nodes=board.getNodes()
    for(const s of datedBoards(nodes)){
      const n=inBoard(s,nodes).length, item=btn(s.title||'No name yet',()=>{sheet.close();board.focus([s.id],false)},'boards','list-item')
      item.append(label([dayOf(s),n+(n===1?' thing':' things')].filter(Boolean).join(' · ')))
      box.append(item)
    }
  }
  // Moves what is selected to another canvas of the project. It is put there first, so nothing is lost if a step fails.
  function toCanvas(nodes){
    const box=modal('Move to another canvas'), others=space.canvases.filter(c=>!c.closed&&c.id!==sheetId)
    const move=async to=>{
      await store.flush()
      const there=await api.space(world,undefined,to), name=there.canvases.find(c=>c.id===to).name
      const group=carried(nodes,there.nodes), taken=new Set(there.nodes.map(n=>n.id))
      if(group.some(n=>taken.has(n.id))) throw Error('Some of this is already on '+name+'.')
      await api.saveSpace({world,board:to,revision:there.revision,nodes:[...there.nodes,...group]})
      board.remove(nodes.map(n=>n.id))
      await store.flush()
      sheet.close()
      drawTabs((await api.space(world,undefined,sheetId)).canvases)
      toast(`Moved to “${name}”.`)
    }
    for(const c of others) box.append(btn(c.name,()=>move(c.id),'canvas','list-item'))
    newCanvas(move,box,{hint:'Or name a new canvas',done:'Move there'})
  }
  // Rename or close a canvas.
  function rename(c){
    const box=modal('Canvas'), name=input('Name'), save=async()=>{
      if(!name.value.trim()){name.focus();return}
      drawTabs(await change({id:c.id,name:name.value.trim()}))
      sheet.close()
    }
    name.value=c.name
    name.maxLength=60
    name.onkeydown=e=>{if(e.key==='Enter') save().catch(fail)}
    box.append(name,row(c.id===world?null:btn('Close this canvas',async()=>{
      await store.flush()
      await change({id:c.id,closed:true})
      sheet.close()
      await scope.go('canvas',world,{board:world})
      toast('Closed. It stays in Closed canvases.')
    },'close'),grow(),btn('Save',save,'check','pill primary')))
    name.select()
  }
  if(!trial){drawTabs(space.canvases);stage.append(tabs)}

  // -- another way of a canvas --------------------------------------------------------------------
  // Hold Compare to see the first canvas, then keep one of the two.
  const way=!trial&&space.canvases.find(c=>c.id===sheetId)?.from
  if(way){
    const bar=el('div','glass way'), first=space.canvases.find(c=>c.id===way.board)?.name||'the first'
    const compare=btn('Compare',()=>{},'canvas'), over=el('div','way-first')
    let held=null, asked=0
    const show=async()=>{
      const turn=++asked, other=await api.space(world,undefined,way.board)
      if(turn!==asked||!scope.current())return
      stage.append(over)
      held=createBoard(over,{nodes:other.nodes,view:board.getView(),quiet:true,who,renderFile,hasSmall:small,renderCustom:instrument})
      over.append(el('p','',first))
      compare.setAttribute('aria-pressed','true')
    }
    const hide=()=>{asked++;held?.destroy();held=null;over.replaceChildren();over.remove();compare.setAttribute('aria-pressed','false')}
    over.inert=true
    compare.title='Hold to see '+first
    compare.setAttribute('aria-pressed','false')
    compare.onpointerdown=e=>{compare.setPointerCapture(e.pointerId);show().catch(fail)}
    compare.onpointerup=compare.onpointercancel=compare.onblur=hide
    compare.onkeydown=e=>{if((e.key===' '||e.key==='Enter')&&!e.repeat){e.preventDefault();show().catch(fail)}}
    compare.onkeyup=hide
    const choose=async take=>{
      await store.flush()
      await api.saveSpace({world,canvas:{id:sheetId,take}})
      await scope.go('canvas',world,{board:way.board})
      toast(take?'This way is now '+first+'. The one before is in its history.':'Kept '+first+'. The copy is in Closed canvases.')
    }
    const words=el('p','',way.text)
    words.title=way.text
    bar.append(words,compare,btn('Keep the first',()=>choose(false)),btn('Take this way',()=>choose(true),'check','pill primary'))
    stage.append(bar)
  }

  // -- dropping files -----------------------------------------------------------------------------
  // From the shelf, or straight from the Mac.
  const accepts=e=>[DRAG,'Files'].some(t=>e.dataTransfer.types.includes(t))
  area.addEventListener('dragover',e=>{if(accepts(e)) e.preventDefault()})
  area.addEventListener('drop',async e=>{
    if(!accepts(e)) return
    e.preventDefault()
    const {clientX:x,clientY:y}=e, path=e.dataTransfer.getData(DRAG), dropped=[...e.dataTransfer.files]
    if(path) return place(path,x,y)
    if(world==='desk') return toast('Open a project’s canvas first, so the file has somewhere to live.')
    for(const [i,file] of dropped.entries()){
      try{
        const {result}=await api.upload(world,file)
        if(scope.current()) place(result.path,x+i*36,y+i*36)
      }catch(err){fail(err)}
    }
  })

  // -- opening ------------------------------------------------------------------------------------
  const base=space.nodes
  if(trial){
    const existing=new Set(base.map(n=>n.id))
    const additions=trial.nodes.filter(n=>!existing.has(n.id))
    const right=base.length?Math.max(...base.map(n=>n.x+n.w))+120:0
    const left=Math.min(0,...additions.map(n=>n.x))
    mount([...base,...additions.map(n=>({...n,x:n.x-left+right}))])
    const bar=el('div','glass trial')
    const caption=label('Preview · '+trial.title)
    bar.append(caption,btn('Keep',async()=>{
      store.change(board.getNodes())
      await store.flush()
      try{await api.saveSpace({world,experiment:trial.id,status:'kept'})}
      catch(err){
        caption.textContent='Board saved. Retry Keep to update Explore.'
        throw err
      }
      if(!scope.current())return
      toast('Kept on this canvas')
      await scope.go('canvas',world,{focus:trial.nodes.map(n=>n.id)})
    },'check','pill primary'),btn('Leave',()=>scope.go('explore',world)))
    stage.append(bar)
    board.focus(trial.nodes.map(n=>n.id),false)
  }else{
    mount(base)
    points()
    company()
    if(options.place) place(options.place)
    if(options.focus) board.focus(options.focus,false)
    else if(!remembered(sheetId)) board.fit()
    if(options.note) notes.show(options.note)
    if(options.draft) talk.quote(options.draft)
    if(options.history) store.history().catch(fail)
    report()
    const last=seenAt(sheetId)
    recount()
    for(const edit of space.history.filter(h=>h.by&&!h.undone&&h.revision>last).slice(0,3).reverse()) noteEdit(edit,true)
    seen()
  }
  let timer
  // Asks for agents' edits, and says what is in sight at least once a minute.
  function listen(){
    let asking=false
    clearInterval(timer)
    timer=setInterval(()=>{
      if(Date.now()-told>60000) report()
      if(asking||document.hidden||!scope.current()) return
      asking=true
      store.poll().catch(()=>{}).finally(()=>{asking=false})
    },POLL)
  }
  if(!trial) listen()

  // -- leaving and coming back --------------------------------------------------------------------
  // Up to three canvases rest with their DOM; the oldest is closed for good.
  const parked=document.createDocumentFragment()
  let editor
  const session={
    suspend(){
      if(!trial) seen()
      line.close()
      replay.close()
      if(trial) return session.destroy()
      clearInterval(timer)
      for(const media of whole.querySelectorAll('video,audio')) media.pause()
      talk.leave()
      panel?.leave()
      parked.append(...whole.childNodes)
      if(sheet.open&&sheet.classList.contains('file-sheet')){
        editor={css:sheet.className,children:[...sheet.childNodes]}
        sheet.replaceChildren()
      }
      resting.set(sheetId,session)
      if(resting.size>3){
        const [key,oldest]=resting.entries().next().value
        resting.delete(key)
        oldest.destroy()
      }
    },
    async resume(next,fresh){
      scope.current=next.current
      store.activate()
      whole.append(parked)
      refold()
      panel?.place()
      if(comesTo(next.options))panel?.show('canvas')
      talk.place()
      if(next.options.talk||next.options.draft) talk.show(true)
      if(next.options.draft) talk.quote(next.options.draft)
      if(next.options.history) store.history().catch(fail)
      report()
      drawTabs(fresh.canvases)
      listen()
      if(fresh.revision!==store.data().revision) await store.poll().catch(fail)
      if(next.options.place) place(next.options.place)
      if(next.options.focus) board.focus(next.options.focus,false)
      notes.load().then(()=>next.options.note&&notes.show(next.options.note)).catch(()=>{})
      if(editor&&!next.options.focus&&!next.options.place){
        sheet.className=editor.css
        sheet.replaceChildren(...editor.children)
        sheet.showModal()
        editor=null
      }
      session.refresh().catch(fail)
      return session
    },
    flush:()=>store.flush(),
    history(){panel?.show('canvas');return store.history()},
    async refresh(){
      projects?.refresh()
      here.refresh()
      company()
      await Promise.all([panel?.refresh(),files.refresh().catch(()=>{}),talk?.refresh(),...[...chats.values()].map(c=>c.refresh())])
    },
    destroy(){
      clearInterval(timer)
      clearTimeout(telling)
      talk?.leave()
      panel?.leave()
      talk?.destroy()
      line.close()
      replay.close()
      narrow.removeEventListener('change',refold)
      notes?.destroy()
      board?.destroy()
    }
  }
  return session
}
