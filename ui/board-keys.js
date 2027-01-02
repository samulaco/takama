// The board's keys: tools, undo, copying, removing, nudging, zoom, and Space to pan.
import {editable} from './board-model.js';
import {isDated} from './dated-model.js';

// Listens to the keys on `board` (board.js), after the pointer.
export function boardKeys(board) {
  const {listen,root,selected,opts}=board;
  listen(root,'keydown',e=>{
    if(e.defaultPrevented||e.isComposing||board.inEditor(e.target)||e.altKey)return;
    const key=e.key.toLowerCase(), mod=e.metaKey||e.ctrlKey;
    const shortcut=board.mine.find(t=>t[2].toLowerCase()===key);
    if(key==='escape') {
      if(board.gesture) board.finish({pointerId:board.gesture.pointer,clientX:board.gesture.cx,clientY:board.gesture.cy},true);
      board.select([]);board.activate('select');root.focus({preventScroll:true});
    } else if(board.gesture)return;
    else if(mod&&key==='z') e.shiftKey?board.redo():board.undo();
    else if(mod&&key==='y') board.redo();
    else if(mod&&key==='d') board.duplicate();
    else if(mod&&key==='a') board.select(board.nodes.map(n=>n.id));
    else if(mod)return;
    else if(['delete','backspace'].includes(key)&&selected.size) board.remove();
    else if(['arrowleft','arrowright','arrowup','arrowdown'].includes(key)&&selected.size) {
      const step=e.shiftKey?10:1;
      board.moveGroup(step*((key==='arrowright')-(key==='arrowleft')),
        step*((key==='arrowdown')-(key==='arrowup')),board.currentPositions());
      board.commit();board.positionActions();
    } else if(key==='f') board.fit();
    else if(key==='b'&&opts.dated) board.addBoard();
    else if(key==='0') board.zoom(1);
    else if(key==='+'||key==='=') board.zoom(board.view.scale*1.2);
    else if(key==='-') board.zoom(board.view.scale/1.2);
    else if(shortcut) board.activate(shortcut[0]);
    else if(e.target.closest('button'))return;
    else if(key===' ') {
      board.holdingSpace=true;
      root.classList.add('tb-panning');
    } else if(key==='enter') {
      const n=board.find(e.target.closest('.tb-item')?.dataset.id)||board.selection()[0];
      if(!n)return;
      board.select([n.id]);
      if(editable.has(n.kind)||isDated(n)) board.edit(n);
      if(n.kind==='file')opts.openFile?.(n.path);
    } else return;
    e.preventDefault();e.stopPropagation();
  });
  function releaseSpace() {
    board.holdingSpace=false;
    root.classList.remove('tb-panning');
  }
  listen(window,'keyup',e=>{if(e.key===' ')releaseSpace();});
  listen(window,'blur',releaseSpace);
}
