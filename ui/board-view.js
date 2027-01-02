// The board's view: where it looks, page pixels as board places and back, and going somewhere smoothly.
import {limit,mid,bounds,at,centred,zoomed,distance,between} from './board-model.js';

// The view of `board` (board.js). Returns what the other parts call.
export function boardView(board) {
  const {root,opts,ground,still,entries}=board;
  function toWorld(x,y) {
    const b=root.getBoundingClientRect();
    return {x:(x-b.left-b.width/2-board.view.x)/board.view.scale,y:(y-b.top-b.height/2-board.view.y)/board.view.scale};
  }
  // The part of the page nothing covers, in pixels. Work is framed and placed there.
  function frame(){
    return opts.frame?.()||{x:25,y:124,w:root.clientWidth-50,h:root.clientHeight-214};
  }
  const onPage=r=>({x:(r.x-root.clientWidth/2-board.view.x)/board.view.scale,y:(r.y-root.clientHeight/2-board.view.y)/board.view.scale,
    w:r.w/board.view.scale,h:r.h/board.view.scale});
  function viewportCenter(){return mid(onPage(frame()));}
  // Where a note is on the page: on its object, or at its own place once that is gone. Null while it is out of sight.
  const spotOf=a=>{const n=a.node&&board.find(a.node);return n?at(a,n):{x:a.x,y:a.y};};
  function pixel(anchor) {
    const p=spotOf(anchor), x=p.x*board.view.scale+root.clientWidth/2+board.view.x, y=p.y*board.view.scale+root.clientHeight/2+board.view.y;
    return x<0||y<0||x>root.clientWidth||y>root.clientHeight?null:{x,y};
  }
  function look(anchor){
    const n=anchor.node&&board.find(anchor.node), p=spotOf(anchor);
    center(n?bounds([n]):{x:p.x-200,y:p.y-150,w:400,h:300},board.view.scale);
  }
  // Whether objects are all in sight, give or take six pixels.
  function inSight(group){
    const f=onPage(frame()), b=bounds(group), slack=6/board.view.scale;
    return b.x>=f.x-slack&&b.y>=f.y-slack&&b.x+b.w<=f.x+f.w+slack&&b.y+b.h<=f.y+f.h+slack;
  }
  function getView(){return {...board.view};}
  function setView(next,publish=true) {
    board.view={x:Number.isFinite(next.x)?next.x:0,y:Number.isFinite(next.y)?next.y:0,
      scale:limit(Number.isFinite(next.scale)?next.scale:1,.08,5)};
    ground.style.transform='translate('+board.view.x+'px,'+board.view.y+'px) scale('+board.view.scale+')';
    root.style.setProperty('--tb-inv',1/board.view.scale);
    board.percent.textContent=Math.round(board.view.scale*100)+'%';
    board.positionActions();
    board.watch();
    opts.moved?.();
    if(publish) opts.onViewChange?.(getView());
  }
  // Moves the view smoothly. Cancel `trip` before any other move, so the owner takes over at once.
  function travel(next) {
    cancelAnimationFrame(board.trip);
    if(still.matches||document.hidden||!entries.size||opts.still?.()) return setView(next);
    const from={...board.view}, began=performance.now(), far=distance(from,next);
    if(far<2) return setView(next);
    const long=limit(260+far*.35,320,820);
    const step=now=>{
      if(board.ended) return;
      const t=limit((now-began)/long,0,1);
      setView(between(from,next,t),t===1);
      if(t<1) board.trip=requestAnimationFrame(step);
    };
    board.trip=requestAnimationFrame(step);
  }
  function zoom(scale,center=viewportCenter()) {
    cancelAnimationFrame(board.trip);
    setView(zoomed(board.view,scale,center));
  }
  function center(box,preferred=1) {
    travel(centred(box,frame(),{w:root.clientWidth,h:root.clientHeight},preferred));
  }
  function fit(){
    if(board.nodes.length) center(bounds(board.nodes));
    else {
      const c=mid(frame());
      travel({x:c.x-root.clientWidth/2,y:c.y-root.clientHeight/2,scale:1});
    }
  }
  // Frames one object or several, and selects them unless `pick` is false.
  function focus(id,pick=true) {
    const group=[id].flat().map(board.find).filter(Boolean);
    if(group.length) { board.activate('select'); board.select(pick?group.map(n=>n.id):[]); center(bounds(group)); }
  }
  return {zoom,fit,frame,toWorld,viewportCenter,inSight,center,getView,setView,pixel,look,onPage,focus};
}
