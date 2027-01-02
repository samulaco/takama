// Dated boards: frames on a canvas for one work session or checkpoint each (kind `section`). A board fills from top to
// bottom and grows, and the next one goes to its right. What lies in one is found by place: whatever has its middle there.
// The host places what agents add by the same rules (tables/dated_boards.py).
import {bounds,intersects,isVector,mid,without} from './board-model.js';

const PAD=40, GAP=140, W=1600, H=640, ROOM=2400;   // ROOM: the height kept free below, for a board to grow into
export const isDated=n=>n.kind==='section';
export const datedBoards=nodes=>nodes.filter(isDated).sort((a,b)=>String(b.at||'').localeCompare(String(a.at||'')));
export const inBoard=(s,nodes)=>nodes.filter(n=>{
  const c=mid(n);
  return !isDated(n)&&c.x>=s.x&&c.x<=s.x+s.w&&c.y>=s.y&&c.y<=s.y+s.h;
});
// The place of the next board: right of the last one and level with it, past anything in the way.
export function nextBoard(nodes) {
  const solid=nodes.filter(n=>!isVector(n)), last=nodes.filter(isDated).sort((a,b)=>a.x+a.w-b.x-b.w).at(-1);
  if(!solid.length) return {x:-W/2,y:-H/2,w:W,h:H};
  const all=bounds(solid), spot={x:(last?last.x+last.w:all.x+all.w)+GAP,y:last?last.y:all.y,w:W,h:H};
  for(;;) {
    const taken=solid.filter(n=>intersects(n,{...spot,h:ROOM}));
    if(!taken.length) return spot;
    spot.x=Math.max(...taken.map(n=>n.x+n.w))+GAP;
  }
}
// The height each board needs for what lies in it, where that is more than it has.
export const taller=nodes=>nodes.filter(isDated).flatMap(s=>{
  const low=Math.max(...inBoard(s,nodes).filter(n=>!isVector(n)).map(n=>n.y+n.h))+PAD;
  return low>s.y+s.h?[[s,Math.round(low-s.y)]]:[];
});
// A selection with what lies in its boards, and the comments on any of it.
export function withContents(group,nodes) {
  const ids=new Set(group.flatMap(n=>[n.id,...isDated(n)?inBoard(n,nodes).map(o=>o.id):[]]));
  for(const n of nodes) if(n.kind==='callout'&&ids.has(n.anchor?.id)) ids.add(n.id);
  return nodes.filter(n=>ids.has(n.id));
}
// `group` as it goes on another canvas that holds `there`: right of everything, level with it, tied only to what comes along.
export function carried(group,there) {
  const ids=new Set(group.map(n=>n.id)), solid=there.filter(n=>!isVector(n)), from=bounds(group);
  const to=solid.length?bounds(solid):null, dx=to?to.x+to.w+GAP-from.x:0, dy=to?to.y-from.y:0;
  const away=new Set(group.flatMap(n=>[n.anchor?.id,n.from?.id,n.to?.id]).filter(id=>id&&!ids.has(id)));
  return without(structuredClone(group),away).left.map(n=>({...n,x:n.x+dx,y:n.y+dy}));
}
export const dayOf=n=>n.at?new Date(n.at).toLocaleString(undefined,{month:'short',day:'numeric',hour:'numeric',minute:'2-digit'}):'';
