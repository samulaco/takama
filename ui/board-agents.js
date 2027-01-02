// Agents on the board: bringing in their changes, and the pointers that show where they work.
import {patchNodes,isVector,normalizeNode} from './board-model.js';
import {el,drawIcon} from './board-kit.js';

// The agents' side of `board` (board.js). Returns what the other parts call.
export function boardAgents(board) {
  const {undoStack,redoStack,entries,ground,still,root}=board;
  const busyHere=()=>Boolean(board.gesture||board.editing||board.tuning);
  // Brings in what changed between two saved boards; false while the owner is in the middle of something.
  // Undo steps get the change too, so undo only ever takes back the owner's own work.
  function receive(basis,remote,force=false) {
    if(busyHere()&&!force) return false;
    const before=new Map(board.nodes.map(n=>[n.id,n.x+','+n.y+','+n.w+','+n.h]));
    const patch=json=>JSON.stringify(patchNodes(JSON.parse(json),basis,remote).map(normalizeNode));
    undoStack.forEach((step,i)=>{undoStack[i]=patch(step);});
    redoStack.forEach((step,i)=>{redoStack[i]=patch(step);});
    board.nodes=patchNodes(board.nodes,basis,remote);
    for(const n of board.nodes) Object.assign(n,normalizeNode(n));
    const moved=board.nodes.filter(n=>before.has(n.id)&&before.get(n.id)!==n.x+','+n.y+','+n.w+','+n.h);
    for(const n of moved) {
      const box=entries.get(n.id)?.box;
      if(!box) continue;
      box.classList.add('tb-glide');
      setTimeout(()=>box.classList.remove('tb-glide'),900);
    }
    board.sync();
    board.previous=JSON.stringify(board.nodes);
    return true;
  }
  function pointerFor({name,color}) {
    const pointer=el('div','tb-visitor',ground);
    pointer.style.setProperty('--tb-who',color);
    drawIcon(pointer,'select');
    el('span','',pointer,name);
    return pointer;
  }
  const leave=pointer=>{pointer.classList.add('tb-leaving');setTimeout(()=>pointer.remove(),600);};
  const rest=(pointer,n,i=0)=>{pointer.style.left=n.x+Math.min(n.w*.7,n.w-18)-i*26+'px';pointer.style.top=n.y+Math.min(n.h*.6,n.h-18)+i*34+'px';};
  // Keeps a pointer for each working agent where it last worked, saying what it does.
  // `list`: {id,name,color,text,here}. One that has touched nothing here shows only while reading this board.
  const staying=new Map();
  function company(list) {
    if(board.ended) return;
    for(const [id,s] of staying) if(!list.some(a=>a.id===id)){staying.delete(id);if(!s.busy)leave(s.pointer);}
    const solid=board.nodes.filter(n=>!isVector(n));
    list.forEach((a,i)=>{
      const n=solid.findLast(n=>n.by===a.id)||(a.here?solid.at(-1):null);
      let s=staying.get(a.id);
      if(!s) {
        if(!n) return;
        s={pointer:pointerFor(a),at:n.id,busy:false};
        s.pointer.style.setProperty('--tb-step','700ms');
        s.pointer.classList.add('tb-staying');
        staying.set(a.id,s);
        rest(s.pointer,n,i);
      } else if(!s.busy) { const where=board.find(s.at)||n; if(where) rest(s.pointer,where,i); }
      const label=s.pointer.lastChild, words=a.name+(a.text?' · '+a.text:'');
      if(label.textContent!==words) label.textContent=words;
    });
  }
  // An agent's pointer crosses the board, and its new objects appear where it passes.
  async function visit({id,name,color,ids}) {
    const stops=ids.map(board.find).filter(n=>n&&!isVector(n));
    if(!stops.length||board.ended) return;
    const fresh=stops.filter(n=>n.by);
    const known=staying.get(id), own=known&&!known.busy?known:null, pointer=own?own.pointer:pointerFor({name,color});
    if(own) own.busy=true;
    const wait=ms=>new Promise(done=>setTimeout(done,still.matches?0:ms));
    const boxOf=n=>entries.get(n.id)?.box;
    if(!still.matches) fresh.forEach(n=>boxOf(n)?.classList.add('tb-coming'));
    if(!own) {
      const c=board.viewportCenter();
      pointer.style.left=c.x-root.clientWidth*.3/board.view.scale+'px';
      pointer.style.top=c.y+root.clientHeight*.4/board.view.scale+'px';
      await wait(40);
    }
    const step=Math.max(110,Math.min(560,2800/stops.length));
    pointer.style.setProperty('--tb-step',step+'ms');
    for(const n of stops) {
      if(board.ended) return;
      rest(pointer,n);
      await wait(step);
      const box=boxOf(n);
      box?.classList.remove('tb-coming');
      if(box) {box.classList.add('tb-touched');box.style.setProperty('--tb-who',color);setTimeout(()=>box.classList.remove('tb-touched'),2600);}
    }
    await new Promise(done=>setTimeout(done,1500));
    if(own) {
      own.busy=false;
      own.at=stops.at(-1).id;
      pointer.style.setProperty('--tb-step','700ms');
      if(staying.get(id)===own) return;
    }
    leave(pointer);
  }
  return {busyHere,receive,visit,company};
}
