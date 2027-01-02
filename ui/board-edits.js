// Changes to the board's objects: adding, removing, copying, a panel's changes, measured sizes, and lighting a line.
import {uid,normalizeNode,identity,mid,freeSpot,copies,without} from './board-model.js';
import {isDated} from './dated-model.js';

// What changes the objects of `board` (board.js). Returns what the other parts call.
export function boardEdits(board) {
  const {opts,selected,entries,root}=board;
  // -- adding ------------------------------------------------------------------------------------
  function admit(count) {
    if(board.nodes.length+count<=2000) return true;
    opts.toast?.('This canvas has reached 2,000 items.');
    return false;
  }
  function insert(group) {
    if(!admit(group.length))return false;
    board.nodes.push(...group);
    selected.clear();
    group.forEach(n=>selected.add(n.id));
    board.growBoards();
    board.sync();
    board.commit();
    return true;
  }
  // Adds one object at a point on the page, at its own place, or in the nearest free spot in sight.
  function add(raw,clientX,clientY) {
    board.editing?.blur();
    const n=normalizeNode(raw);
    if(board.find(n.id)) n.id=uid();
    const explicit=Number.isFinite(clientX)&&Number.isFinite(clientY);
    if(explicit||!Number.isFinite(raw.x)||!Number.isFinite(raw.y)) {
      const point=explicit?board.toWorld(clientX,clientY):board.viewportCenter();
      n.x=point.x-n.w/2; n.y=point.y-n.h/2;
      if(!explicit) Object.assign(n,freeSpot(n,board.nodes));
    }
    if(!insert([n]))return null;
    if(!explicit&&!board.inSight([n])) board.center(n,board.view.scale);
    return n.id;
  }
  // -- changes to other objects ------------------------------------------------------------------

  // Changes objects from a panel's control. Nothing is saved until `done`, which is one step to undo.
  function tune(id,change,done) {
    const panel=board.find(id);
    if(!panel) return;
    board.tuning=!done;
    for(const [key,patch] of Object.entries(change)) {
      const n=board.find(key);
      if(!n) continue;
      for(const [field,value] of Object.entries(patch)) {
        if(value===undefined) delete n[field];
        else n[field]=value;
      }
      const entry=entries.get(key);
      if(entry) entry.key=identity(n);
      board.layout(n);
    }
    board.drawLinks();
    if(done) board.commit();
  }
  // Applies a measured size, which is never a step to undo.
  function measured(n,change) {
    const clean=JSON.stringify(board.nodes)===board.previous;
    change();
    board.layout(n);board.drawLinks();board.positionActions();
    if(clean) board.previous=JSON.stringify(board.nodes);
  }
  function fitHeight(id,h) {
    const n=board.find(id);
    if(n&&Math.abs(n.h-h)>=2) measured(n,()=>{n.h=h;});
  }
  // A picture's frame takes the picture's proportions, around the same centre.
  function fitRatio(id,ratio) {
    const n=board.find(id);
    if(!n||!(ratio>0)||Math.abs(n.w/n.h-ratio)<.02) return;
    const c=mid(n), w=Math.min(n.w,n.h*ratio);
    measured(n,()=>{
      n.w=Math.round(w); n.h=Math.round(w/ratio);
      n.x=c.x-n.w/2; n.y=c.y-n.h/2;
    });
  }
  // Lights only what belongs to one line, with a thread along it. Changes nothing.
  function trace(line) {
    board.traced=line;
    root.classList.toggle('tb-tracing',Boolean(line));
    entries.forEach(({box},id)=>box.classList.toggle('tb-on-line',Boolean(line?.ids.has(id))));
    board.drawLinks();
  }
  // Outlines objects while something elsewhere points at them.
  function mark(ids,on) {
    entries.forEach(({box},id)=>box.classList.toggle('tb-linked',on&&ids.includes(id)));
  }
  // Removes one object, several, or the selection, and frees what pointed at it.
  function remove(id) {
    const {left,loose}=without(board.nodes,new Set(id?[id].flat():selected));
    board.nodes=left;
    loose.forEach(board.unmount);
    board.sync();board.commit();
  }
  // Copies the selection with new ids, keeping the links inside it.
  function duplicate(){
    const group=board.getSelection();
    if(!group.length||group.some(n=>n.kind==='chat'||isDated(n)))return;
    insert(copies(group));
  }
  return {duplicate,remove,insert,add,tune,fitHeight,fitRatio,mark,trace};
}
