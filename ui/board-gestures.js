// The pointer on the board: selecting, moving, resizing, panning, drawing, and the wheel.
import {limit,isVector,normalizeNode,rect,intersects,holds,anchorAt,line,packArrow,strokeOf} from './board-model.js';
import {setBox,path,arrow} from './board-kit.js';
import {isDated,withContents} from './dated-model.js';

// Listens to the pointer on `board` (board.js). The listeners run in the order they are added here, before the keys'.
export function boardGestures(board) {
  const {root,selected,entries,marquee,guides,opts,listen}=board;
  function setGesture(e,g) {
    const capture=e.target.closest('.tb-item')||root;
    capture.setPointerCapture(e.pointerId);
    board.gesture={...g,capture,pointer:e.pointerId,cx:e.clientX,cy:e.clientY,start:board.toWorld(e.clientX,e.clientY)};
    root.dataset.tbDrag=g.type;
    board.positionActions();
  }
  // The control or content under the pointer that takes it for itself. A picture never does.
  function inEditor(target) {
    if(target.closest('.tb-content')?.querySelector(':scope > img.media')) return null;
    return target.closest('input,textarea:not([readonly]),select,[contenteditable=true],.tb-content,iframe');
  }
  function nodeAt(p) {
    return [...board.nodes].reverse().find(n=>!isVector(n)&&!isDated(n)&&intersects(n,{...p,w:0,h:0}));
  }
  // Moves from `initial` places. Callouts follow what they are anchored to.
  function moveGroup(dx,dy,initial) {
    const moved=new Set(initial.keys());
    for(const n of board.nodes) {
      if(n.kind==='callout'&&moved.has(n.anchor?.id)&&!moved.has(n.id)){
        initial.set(n.id,{...n});
      }
      const start=initial.get(n.id);
      if(!start) continue;
      n.x=start.x+dx; n.y=start.y+dy;
      board.layout(n);
    }
    board.drawLinks();
  }
  function currentPositions() {
    cancelAnimationFrame(board.trip);
    return new Map(withContents(board.selection(),board.nodes).map(n=>[n.id,{...n}]));
  }
  function down(e) {
    if(board.gesture||e.button>1||e.target.closest('.tb-controls,.tb-actions,.tb-inks'))return;
    const pan=e.button===1||board.holdingSpace||board.tool==='hand';
    const box=e.target.closest('.tb-item');
    const n=board.find(box?.dataset.id);
    const p=board.toWorld(e.clientX,e.clientY);
    const plus=e.shiftKey||e.metaKey||e.ctrlKey;
    if(!pan&&board.tool==='select'&&inEditor(e.target)) {
      if(n&&plus) {
        const next=new Set(selected);
        if(!next.delete(n.id)) next.add(n.id);
        board.select([...next]);
      } else if(n&&!selected.has(n.id)) board.select([n.id]);
      return;
    }
    if(!pan&&e.target.closest('button'))return;
    e.preventDefault();
    cancelAnimationFrame(board.trip);
    root.focus({preventScroll:true});
    if(pan) {
      setGesture(e,{type:'pan',view:board.getView()});
    } else if(board.tool==='arrow'||board.tool==='stroke') {
      setGesture(e,{type:board.tool,host:nodeAt(p),points:[[p.x,p.y]]});
    } else if(board.tool!=='select') {
      setGesture(e,{type:board.tool==='comment'?'comment':'create',host:nodeAt(p)});
    } else if(!n) {
      if(!plus)board.select([]);
      setGesture(e,{type:'marquee',initial:new Set(selected)});
    } else if(e.target.closest('.tb-size')) {
      setGesture(e,{type:'size',n,w:n.w,h:n.h});
    } else if(plus&&selected.has(n.id)){
      selected.delete(n.id);board.refreshSelection();
    } else {
      if(!selected.has(n.id)) board.select(plus?[...selected,n.id]:[n.id]);
      setGesture(e,{type:'move',initial:currentPositions(),n});
    }
  }
  function move(e) {
    const g=board.gesture;
    if(!g||g.pointer!==e.pointerId)return;
    const p=board.toWorld(e.clientX,e.clientY);
    const sx=e.clientX-g.cx,sy=e.clientY-g.cy;
    if(Math.hypot(sx,sy)<3&&!g.moved) return;
    g.moved=true;
    const r=rect(g.start,p);
    if(g.type==='pan') {
      board.setView({...g.view,x:g.view.x+sx,y:g.view.y+sy});
    } else if(g.type==='size') {
      const [w,h]=isDated(g.n)?[480,240]:entries.get(g.n.id).box.classList.contains('tb-panel')?[194,132]:[36,36];
      g.n.w=limit(g.w+sx/board.view.scale,w,100000);
      g.n.h=limit(g.h+sy/board.view.scale,h,100000);
      board.layout(g.n);board.drawLinks();
    } else if(g.type==='move'){
      moveGroup(sx/board.view.scale,sy/board.view.scale,g.initial);
    } else if(g.type==='marquee'||g.type==='create') {
      setBox(marquee,r);
      marquee.hidden=false;
      if(g.type==='marquee') {
        selected.clear();
        g.initial.forEach(id=>selected.add(id));
        board.nodes.forEach(n=>{
          if(isDated(n)?holds(r,n):intersects(n,r))selected.add(n.id);
          entries.get(n.id).box.classList.toggle('tb-picked',selected.has(n.id));
        });
      }
    } else {
      if(g.preview) g.preview.remove();
      if(g.type==='stroke') {
        g.points.push([p.x,p.y]);
        if(g.points.length>512) g.points=g.points.filter((_,i)=>i%2===0);
        g.preview=path(guides,line(g.points),board.strokeColor,2.35);
      } else g.preview=arrow(guides,g.start,p,board.strokeColor);
    }
  }
  // The note, text or shape just drawn, ready to write in.
  function newMark(g,p) {
    const base={kind:board.tool,text:'',...(board.ink?{color:board.ink}:{})};
    const n=normalizeNode(base);
    const r=rect(g.start,p);
    if(g.moved&&r.w>50&&r.h>40) Object.assign(n,r);
    else {
      n.x=p.x-n.w/2; n.y=p.y-n.h/2;
    }
    board.activate('select');
    if(!board.insert([n])) return;
    if(!board.inSight([n])) board.center(n,board.view.scale);
    if(['note','text'].includes(n.kind))board.edit(n);
  }
  function finish(e,cancel=false){
    const g=board.gesture;
    if(!g||e.pointerId!==g.pointer)return;
    board.gesture=null;
    delete root.dataset.tbDrag;
    if(g.capture.hasPointerCapture(g.pointer))g.capture.releasePointerCapture(g.pointer);
    marquee.hidden=true;
    g.preview?.remove();
    const p=board.toWorld(e.clientX,e.clientY);
    if(cancel){
      if(g.type==='move')moveGroup(0,0,g.initial);
      if(g.type==='size'){g.n.w=g.w;g.n.h=g.h;board.layout(g.n);board.drawLinks();}
      if(g.type==='pan')board.setView(g.view);
      if(g.type==='marquee')board.select([...g.initial]);
    } else if(g.type==='arrow') {
      board.activate('select');
      if(g.moved){
        const target=nodeAt(p);
        const n=normalizeNode({kind:'arrow',color:board.strokeColor,from:{},to:{}});
        if(g.host&&target!==g.host) n.from.id=g.host.id;
        if(target&&target!==g.host) n.to.id=target.id;
        packArrow(n,g.start,p);board.insert([n]);
      }
    } else if(g.type==='stroke') {
      if(g.moved) {
        board.insert([normalizeNode(strokeOf(g.points,board.strokeColor))]);
        selected.clear();
      }
    } else if(g.type==='create') newMark(g,p);
    else if(g.type==='comment') {
      const r=root.getBoundingClientRect(), {id,...on}=g.host?anchorAt(g.host,g.start):{};
      opts.comment({x:g.start.x,y:g.start.y,...(id?{node:id,...on}:{})},{x:g.cx-r.left,y:g.cy-r.top});
    }
    else if(g.type==='move'||g.type==='size') {board.growBoards();board.commit();}
    board.refreshSelection();
  }

  listen(root,'pointerdown',e=>{if(!board.inks.hidden&&!e.target.closest('.tb-inks,.tb-ink-btn'))board.closeInks();},{capture:true});
  listen(root,'pointerdown',down);
  listen(root,'pointermove',move);
  listen(root,'pointerup',e=>finish(e));
  listen(root,'pointercancel',e=>finish(e,true));
  listen(root,'lostpointercapture',e=>finish(e,true));
  listen(root,'dblclick',e=>{
    if(board.tool!=='select'||board.holdingSpace||e.target.closest('.tb-item,.tb-controls,.tb-actions,.tb-inks'))return;
    const id=board.add({kind:'note'},e.clientX,e.clientY);
    if(id)board.edit(board.find(id));
  });
  listen(root,'wheel',e=>{
    const magnify=e.ctrlKey||e.metaKey;
    if(e.target.closest('.tb-controls,.tb-actions')||(!magnify&&inEditor(e.target)))return;
    e.preventDefault();
    if(board.gesture)return;
    const unit=e.deltaMode===1?18:e.deltaMode===2?root.clientHeight:1;
    if(magnify) board.zoom(board.view.scale*Math.exp(-e.deltaY*unit*.008),board.toWorld(e.clientX,e.clientY));
    else cancelAnimationFrame(board.trip),board.setView({...board.view,x:board.view.x-(e.shiftKey&&!e.deltaX?e.deltaY:e.deltaX)*unit,
      y:board.view.y-(e.shiftKey?0:e.deltaY)*unit});
  },{passive:false});
  return {inEditor,finish,moveGroup,currentPositions};
}
