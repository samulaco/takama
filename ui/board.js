// The canvas itself: makes a board from its parts and holds what they share. Its rules are in board-model.js.
import {palette,clone,normalizeNode,bounds} from './board-model.js';
import {el} from './board-kit.js';
import {boardView} from './board-view.js';
import {boardSight} from './board-sight.js';
import {boardTools,ownInk} from './board-tools.js';
import {boardSelection} from './board-selection.js';
import {boardObjects} from './board-objects.js';
import {boardDated} from './board-dated.js';
import {boardEdits} from './board-edits.js';
import {boardAgents} from './board-agents.js';
import {boardGestures} from './board-gestures.js';
import {boardKeys} from './board-keys.js';

// A board in `container`. `opts` holds its nodes, view and tools, and what the page does for it. `quiet` hides the
// controls. The last lines of this function list what it returns.
export function createBoard(container,opts={}) {
  // -- elements and lists -------------------------------------------------------------------------
  const root=el('div','tb-root'+(opts.quiet?' tb-quiet':''),container);
  root.tabIndex=0;
  root.setAttribute('role','region');
  root.setAttribute('aria-label','Creative canvas');
  const ground=el('div','tb-plane',root);
  const guides=el('svg','tb-svg tb-guides',ground);
  const marquee=el('div','tb-marquee',ground);
  marquee.hidden=true;
  const empty=el('div','tb-empty',root);
  el('p','',empty,'Start anywhere');
  el('span','',empty,'Drop a file here or double-click to write.');
  const hint=el('div','tb-hint tb-glass',root);
  hint.setAttribute('role','status');

  const pins=el('div','tb-pins',root);   // the owner's notes (notes-board.js)
  const controls=el('div','tb-controls',root);
  const toolsBar=el('div','tb-glass tb-tools',controls);
  const actions=el('div','tb-glass tb-actions',root);
  const zoomBar=el('div','tb-glass tb-zoom',controls);
  const buttons={};
  const entries=new Map();
  const selected=new Set();
  const undoStack=[],redoStack=[];
  const still=matchMedia('(prefers-reduced-motion:reduce)');
  const abort=new AbortController();
  const listen=(target,event,fn,options={})=>target.addEventListener(event,fn,{signal:abort.signal,...options});

  // -- what the parts share -----------------------------------------------------------------------
  // `board` holds the elements and lists above, which stay the same and which a part takes by name; then what changes
  // while the board is open, always read and set through `board`; then each part's functions, called through `board`.
  // test/board-parts.test.mjs checks that every name taken from it is one it holds.
  const board={opts,root,ground,guides,marquee,hint,toolsBar,actions,zoomBar,buttons,entries,selected,undoStack,redoStack,still,listen};
  board.nodes=(opts.nodes||[]).map(normalizeNode);   // every object, the last one on top
  board.view={x:0,y:0,scale:1};
  board.tool='select';
  board.gesture=null;                                // what the pointer is doing, from press to release
  board.holdingSpace=false;
  board.editing=null;                                // the text field being written in
  board.ended=false;
  board.tuning=false;                                // a panel is changing other objects
  board.previous=JSON.stringify(board.nodes);        // the objects as last saved
  board.ink=ownInk();                                // the owner's colour. None: each kind keeps its own
  board.strokeColor=board.ink||palette[0];
  board.textTimer=0;
  board.trip=0;                                      // the frame of a view on its way
  board.traced=null;                                 // the line being followed: {ids,edges}

  // -- nodes, saving and undo ---------------------------------------------------------------------
  function find(id){return board.nodes.find(n=>n.id===id);}
  function getNodes(){return clone(board.nodes);}
  function selection(){return board.nodes.filter(n=>selected.has(n.id));}
  function getSelection(){return clone(selection());}
  function controlsState() {
    board.undoBtn.disabled=!undoStack.length;
    board.redoBtn.disabled=!redoStack.length;
    empty.hidden=board.nodes.length>0||opts.quiet===true;
  }
  // One step to undo, and a save, when anything changed.
  function commit() {
    if(board.ended) return;
    const next=JSON.stringify(board.nodes);
    if(next===board.previous) return;
    undoStack.push(board.previous);
    if(undoStack.length>60) undoStack.shift();
    redoStack.length=0;
    board.previous=next;
    controlsState();
    opts.onChange?.(getNodes());
  }
  function history(steps,future) {
    if(board.gesture) return;
    board.editing?.blur();
    if(!steps.length)return;
    future.push(board.previous);
    board.previous=steps.pop();
    board.nodes=JSON.parse(board.previous);
    board.activate('select');
    selected.clear();
    board.sync();
    opts.onChange?.(getNodes());
  }
  function undo(){history(undoStack,redoStack);}
  function redo(){history(redoStack,undoStack);}
  Object.assign(board,{find,selection,getSelection,controlsState,commit,undo,redo});

  // -- the parts ----------------------------------------------------------------------------------
  // The tool bar holds the view's `fit`, so the view comes first. The pointer listens before the keys.
  for(const part of [boardView,boardSight,boardTools,boardSelection,boardObjects,boardDated,boardEdits,boardAgents,boardGestures,boardKeys]) {
    Object.assign(board,part(board));
  }

  // -- start and end ------------------------------------------------------------------------------
  const observer=new ResizeObserver(()=>{board.positionActions();board.watch();});
  observer.observe(root);
  board.activate('select');
  board.sync();
  board.setView(opts.view||board.view,false);
  function destroy() {
    if(board.ended)return;
    board.editing?.blur();
    clearTimeout(board.textTimer);
    board.ended=true;
    cancelAnimationFrame(board.trip);
    abort.abort();
    observer.disconnect();
    for(const id of entries.keys())board.unmount(id);
    root.remove();
  }
  const {pixel,look,add,onPage,inSight,select,getView,setView,fit,focus,receive,visit,company,tune,fitHeight,fitRatio,mark,trace,remove}=board;
  return {
    pins,pixel,look,add,addAll:group=>board.insert(group.map(normalizeNode)),onPage,inSight,busy:board.busyHere,select,
    getBounds:()=>board.nodes.length?bounds(board.nodes):null,getNodes,getView,setView,destroy,fit,focus,receive,visit,company,
    tune,fitHeight,fitRatio,mark,trace,remove
  };
}
