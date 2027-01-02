// The board's objects on the page: each one's element, kept in step with its data, and writing in it.
import {styleOf,editable,clone,isVector,tied,colorFor,identity,at,edge,line,endpoints,packArrow,thread} from './board-model.js';
import {el,drawIcon,button,setBox,path,arrow} from './board-kit.js';
import {heavy} from './board-sight.js';
import {isDated,dayOf} from './dated-model.js';

// What draws the objects of `board` (board.js). Returns what the other parts call.
export function boardObjects(board) {
  const {entries,root,ground,opts,guides,selected}=board;
  // -- writing -----------------------------------------------------------------------------------
  function edit(n) {
    const input=entries.get(n.id)?.input;
    if(!input)return;
    board.editing=input;
    input.readOnly=false;
    board.positionActions();
    input.focus({preventScroll:true});
    input.select();
  }
  // The field an object's own words are in: a dated board has a name, the others text.
  const wordsOf=n=>isDated(n)?'title':'text';
  function addText(box,n) {
    const input=el('textarea','tb-writing',box), field=wordsOf(n);
    input.setAttribute('aria-label',isDated(n)?'board name':n.kind+' text');
    input.readOnly=true;
    input.placeholder={note:'Write a note…',text:'Type here…',callout:'Leave a comment…',section:'Name this board'}[n.kind]||'';
    input.maxLength=20000;
    input.tabIndex=-1;
    input.value=n[field]||'';
    input.oninput=()=>{
      n[field]=input.value;
      box.setAttribute('aria-label',String(n[field]||n.kind).slice(0,140));
      clearTimeout(board.textTimer);
      board.textTimer=setTimeout(board.commit,780);
    };
    input.onblur=()=>{
      clearTimeout(board.textTimer);
      input.readOnly=true;
      board.editing=null;
      board.commit();
      board.positionActions();
    };
    input.onkeydown=e=>{
      if(e.key==='Escape'||(e.key==='Enter'&&(e.metaKey||e.ctrlKey||isDated(n)))) {
        e.preventDefault(); e.stopPropagation(); input.blur(); root.focus({preventScroll:true});
      }
    };
    box.ondblclick=()=>{ if(board.tool==='select'&&board.editing!==input) edit(n); };
    return input;
  }
  // -- drawing objects ---------------------------------------------------------------------------
  // The object's element: ink, an arrow or stroke, or a panel the page fills.
  function buildEntry(n){
    const box=el('div','tb-item',ground);
    box.dataset.id=n.id;
    box.dataset.kind=n.kind;
    box.tabIndex=0;
    box.setAttribute('role','group');
    const entry={box,n,key:identity(n)};
    if(editable.has(n.kind)) {
      box.classList.add('tb-ink','tb-'+n.kind);
      if(n.kind==='callout') entry.tag=el('span','tb-tag',box);
      entry.input=addText(box,n);
    } else if(isDated(n)) {
      box.classList.add('tb-dated');
      const head=el('div','tb-dated-name',box);
      entry.day=el('span','',head);
      entry.input=addText(head,n);
      head.ondblclick=()=>{ if(board.tool==='select'&&board.editing!==entry.input) edit(n); };
    } else if(isVector(n)) {
      box.classList.add('tb-vector');
      entry.svg=el('svg','tb-svg',box);
    } else {
      box.classList.add('tb-panel');
      const head=el('div','tb-title',box);
      drawIcon(head,'grip');
      el('span','',head,n.title||n.path?.split?.('/').pop()||n.kind);
      if(n.kind==='file'&&opts.openFile) {
        button(head,'open','Open file',()=>opts.openFile(n.path));
        box.title='Double-click to open';
        box.ondblclick=e=>{ if(board.tool==='select'&&!e.target.closest('button,input,textarea,select,a,audio')) opts.openFile(n.path); };
      }
      if(n.kind==='chat') button(head,'close','Close this window',()=>board.remove(n.id));
      const content=el('div','tb-content',box);
      const render=n.kind==='file'?opts.renderFile:opts.renderCustom;
      if(!render) content.textContent=n.text||n.path||n.title||n.kind;
      else if(!heavy(n)) fill(entry,content,render,2);
      else {
        // The view decides when this is loaded, and lets it go again unless the owner has used it (board-sight.js).
        entry.level=0;
        entry.small=n.kind==='file'&&Boolean(opts.hasSmall?.(n));
        entry.fill=level=>fill(entry,content,render,level);
        for(const event of ['pointerdown','focusin'])
          content.addEventListener(event,e=>{if(!e.target.matches('img.media')) entry.used=true;},{capture:true});
      }
    }
    if(n.kind!=='arrow'||(!n.from?.id&&!n.to?.id)) {
      el('span','tb-size',box).title='Resize';
    }
    const maker=n.by&&opts.who?.(n.by);
    if(maker&&!isVector(n)) {
      const tag=el('span','tb-by',box,maker.name);
      tag.style.setProperty('--tb-who',maker.color);
    }
    return entry;
  }
  // Shows an object's content: all of it, a small copy, or none. An answer that comes after a later call is dropped.
  function fill(entry,content,render,level) {
    const turn=entry.turn=(entry.turn||0)+1, late=()=>entry.disposed||turn!==entry.turn;
    const empty=()=>{
      for(const media of content.querySelectorAll('video,audio')) {media.pause();media.removeAttribute('src');media.load();}
      content.replaceChildren();
    };
    entry.level=level;
    entry.dispose?.();
    entry.dispose=null;
    if(!level) return empty();
    const failure=()=>{if(!late()) content.textContent='Unable to open this item.';};
    try {
      Promise.resolve(render(content,clone(entry.n),{small:level===1})).then(dispose=>{
        const own=typeof dispose==='function'?dispose:null;
        if(!late()) entry.dispose=own;
        else {own?.();if(!entry.level) empty();}
      }).catch(failure);
    } catch {failure();}
  }
  function unmount(id) {
    const entry=entries.get(id);
    if(!entry)return;
    entry.disposed=true;
    entry.dispose?.();
    entry.box.remove();
    entries.delete(id);
  }
  // Updates an object's element: place, colour, words and look.
  function layout(n) {
    const entry=entries.get(n.id);
    if(!entry) return;
    const {box,svg,input}=entry;
    if(input&&input!==board.editing&&input.value!==(n[wordsOf(n)]||'')) input.value=n[wordsOf(n)]||'';
    if(entry.day) entry.day.textContent=dayOf(n);
    if(svg) {
      svg.replaceChildren();
      if(n.kind==='stroke'){
        const points=Array.isArray(n.points)?n.points.filter(Array.isArray).map(([x,y])=>[x*n.w,y*n.h]):[];
        path(svg,line(points),colorFor(n),2.35);
      } else {
        const [a,b]=endpoints(n,board.find);
        if(n.from?.id||n.to?.id) packArrow(n,a,b);
        arrow(svg,{x:a.x-n.x,y:a.y-n.y},{x:b.x-n.x,y:b.y-n.y},colorFor(n));
      }
    }
    box.style.setProperty('--tb-color',colorFor(n));
    if(entry.tag) {
      const took={adds:'Adds',asks:'Asks',differs:'Differs'}[n.stance];
      entry.tag.textContent=(took||'Callout')+({agreed:' · You agreed',kept:' · You kept it as it was',both:' · Both stand'}[n.settled]||'');
      box.dataset.stance=n.stance||'';
      box.classList.toggle('tb-settled',Boolean(n.settled));
    }
    paintLook(box,n,input);
    box.setAttribute('aria-label',String(n.title||n.text||n.kind).slice(0,140));
    setBox(box,n);
  }
  // A look changes how something is shown here; its file stays as it is.
  function paintLook(box,n,input) {
    if(!n.look&&!box.dataset.look) return;
    box.dataset.look=n.look?'on':'';
    const s=styleOf(n.look);
    for(const [name,value] of [['filter',s.filter],['fade',s.opacity],['tint',s.tint],['tint-by',s.tintOpacity],['frame',s.transform]])
      box.style.setProperty('--look-'+name,value);
    if(input) {
      input.style.fontSize=n.look?.size?n.look.size+'px':'';
      input.style.fontWeight=n.look?.weight||'';
      input.style.letterSpacing=n.look?.tracking!=null?n.look.tracking+'em':'';
      input.style.lineHeight=n.look?.leading||'';
    }
  }
  // Tied arrows, callout lines, and the thread along a traced line. An SVG without a size draws nothing (board.css).
  function drawLinks() {
    guides.replaceChildren();
    for(const n of board.nodes){
      if(tied(n)) layout(n);
      if(n.kind!=='callout') continue;
      const host=board.find(n.anchor?.id);
      if(!host||board.traced&&!board.traced.ids.has(n.id))continue;
      const a=at(n.anchor,host), b=edge(n,a);
      const shade=colorFor(n);
      path(guides,'M'+a.x+','+a.y+'L'+b.x+','+b.y,shade);
      path(guides,'M'+a.x+','+a.y+'h.01',shade,9);
    }
    for(const [one,two] of board.traced?.edges||[]) {
      const p=board.find(one), q=board.find(two);
      if(!p||!q)continue;
      const {d,b}=thread(p,q);
      path(guides,d,'#dcefff',2);
      path(guides,`M${b.x},${b.y}h.01`,'#f4faff',9);
    }
    opts.moved?.();
  }
  // Brings the page in line with `nodes`.
  function sync() {
    const ids=new Set(board.nodes.map(n=>n.id));
    for(const id of entries.keys()) if(!ids.has(id)) unmount(id);
    for(const id of selected) if(!ids.has(id)) selected.delete(id);
    board.nodes.forEach((n,index)=>{
      const old=entries.get(n.id);
      if(old&&(old.key!==identity(n)||(old.input&&old.n!==n))) unmount(n.id);
      if(!entries.has(n.id)) entries.set(n.id,buildEntry(n));
      const entry=entries.get(n.id);
      entry.n=n;
      entry.box.style.zIndex=isDated(n)?0:index+1;
      if(!tied(n)) layout(n);
    });
    drawLinks();
    board.controlsState();
    board.refreshSelection();
    board.watch();
  }
  return {sync,edit,layout,drawLinks,unmount};
}
