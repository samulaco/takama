// Dated boards on a canvas (dated-model.js): starting one, and keeping each as tall as what lies in it.
import {normalizeNode} from './board-model.js';
import {nextBoard,taller} from './dated-model.js';

// The dated boards of `board` (board.js). Returns what the other parts call.
export function boardDated(board) {
  // Makes boards as tall as what lies in them. Called before a save.
  function growBoards() {
    for(const [s,h] of taller(board.nodes)) {s.h=h;board.layout(s);}
  }
  // Starts a board for now and asks for its name.
  function addBoard() {
    const n=normalizeNode({kind:'section',title:'',at:new Date().toISOString(),...nextBoard(board.nodes)});
    board.activate('select');
    if(!board.insert([n])) return;
    board.center(n);
    board.edit(n);
  }
  return {growBoards,addBoard};
}
