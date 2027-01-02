// What a canvas loads: files near the view, small while they look small, in full once they are large, and none far away.
import {intersects} from './board-model.js';

const LARGE=320;          // pixels on screen from which an object is shown in full
const NEAR=.5, FAR=2;     // screens around the view: loaded inside the first, let go outside the second
export const heavy=n=>n.kind==='file'||n.kind==='slides'||n.kind==='scene';

const around=(r,by)=>({x:r.x-r.w*by,y:r.y-r.h*by,w:r.w*(1+2*by),h:r.h*(1+2*by)});
// How much of an object to show: 0 nothing, 1 a small copy, 2 all of it. `now` is what it shows, `sight` the part of the
// canvas on screen, `small` whether it has a small copy. The gaps between the limits keep it from switching back and forth.
export function levelOf(n,now,{sight,scale,small}) {
  if(!intersects(n,around(sight,now?FAR:NEAR))) return 0;
  if(!small) return 2;
  const size=Math.max(n.w,n.h)*scale;
  if(size>=LARGE) return intersects(n,around(sight,NEAR))?2:now;
  return now===2&&size>=LARGE*.7?2:1;
}

// The sight of `board` (board.js). Returns what the other parts call.
export function boardSight(board) {
  const {root,entries}=board;
  let due=0, seen=0;
  function update() {
    due=0;
    seen=performance.now();
    const w=root.clientWidth, h=root.clientHeight;
    if(board.ended||!w||!h) return;
    const sight=board.onPage({x:0,y:0,w,h}), {scale}=board.view;
    for(const entry of entries.values()) {
      if(!entry.fill) continue;
      const level=levelOf(entry.n,entry.level,{sight,scale,small:entry.small});
      if(level!==entry.level&&(level>entry.level||!entry.used)) entry.fill(level);
    }
  }
  // Looks once the view rests, and now and then while it moves.
  function watch() {
    if(board.ended) return;
    clearTimeout(due);
    due=setTimeout(update,performance.now()-seen>400?0:90);
  }
  return {watch};
}
