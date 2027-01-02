// The board's small drawing helpers: elements, icons, buttons and SVG lines.
// Each icon as an SVG path, drawn in a box of 24.
const icons = {
  select: 'M5 3l15 10-7 1-3 7Z',
  hand: 'M7 12V6a1.5 1.5 0 013 0v5-7a1.5 1.5 0 013 0v7-6a1.5 1.5 0 013 0v7-4a1.5 1.5 0 013 0v6a7 7 0 01-12 5l-4-6q-1-3 2-2l2 3',
  note: 'M4 5q0-2 2-2h12q2 0 2 2v9l-7 7H6q-2 0-2-2ZM13 21v-5q0-2 2-2h5',
  text: 'M5 7V4h14v3M12 4v16m-4 0h8',
  rect: 'M6 4h12q2 0 2 2v12q0 2-2 2H6q-2 0-2-2V6q0-2 2-2Z',
  board: 'M4 8h16v12H4ZM4 4h9M14.500 14H9.500M12 11.500v5',
  move: 'M4 6h7v12H4ZM14 12h7m-3-3 3 3-3 3',
  ellipse: 'M21 12a9 9 0 11-18 0 9 9 0 0118 0Z',
  arrow: 'M4 20 20 4M9 4h11v11',
  stroke: 'm4 20 1.200-4.800L16 4.500a2 2 0 0 1 2.800 0l.8.8a2 2 0 0 1 0 2.800L8.800 18.800Zm10-13.500 3.600 3.600M4 20l2.500-.600',
  link: 'M10 14a4 4 0 0 0 6 .500l3.500-3.500a4 4 0 0 0-5.700-5.700L12.500 6.600M14 10a4 4 0 0 0-6-.500L4.500 13a4 4 0 0 0 5.700 5.700l1.300-1.300',
  group: 'M4 8V4h4m8 0h4v4m0 8v4h-4m-8 0H4v-4M8 8h5v5H8Zm3 5v3h5v-5h-3',
  brush: 'M20 4 10.500 13.500m0 0c-2-1-4.500 0-5 2.500S4 19.500 3 20c4 1 8 .5 8.500-3 .2-1.500 0-2.500-1-3.500Z',
  mirror: 'M12 3v18M9 7 3 17h6Zm6 0 6 10h-6Z',
  light: 'M12 8a4 4 0 1 1 0 8 4 4 0 0 1 0-8ZM12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.400 1.400m11.200 11.200L19 19M5 19l1.400-1.400M17.600 6.400 19 5',
  more: 'M6 12h.1m5.900 0h.1m5.900 0h.1',
  comment: 'M12 3a9 9 0 1 1 0 18H4.500q-1.500 0-1.500-1.500V12a9 9 0 0 1 9-9Z',
  undo: 'M8 5 3 10l5 5m-5-5h12a5 5 0 110 10h-2',
  redo: 'M16 5l5 5-5 5m5-5H9a5 5 0 100 10h2',
  history: 'M3 11a9 9 0 1 1 2 7M3 5v6h6M12 7v6l4 2',
  fit: 'M4 9V5h5m6 0h5v4m0 6v4h-5m-6 0H4v-4',
  smaller: 'M5 12h14', larger: 'M5 12h14M12 5v14',
  remove: 'M3 6h18m-15 0 1 15h10l1-15M9 6V3h6v3m-5 4v7m4-7v7',
  duplicate: 'M9 9h11v12H9ZM15 6V3H4v12h2',
  ask: 'M4 5h16v12H9l-5 4ZM9 9l-1 2 1 1m6-3v3m-3-4v6',
  share: 'M12 15V3m-4 4 4-4 4 4M6 11H5v9h14v-9h-1',
  agree: 'm4 12 5 5L20 6',
  line: 'M6 4a2 2 0 110 4 2 2 0 010-4Zm12 12a2 2 0 110 4 2 2 0 010-4ZM6 8v3q0 3 3 3h6q3 0 3 2',
  edit: 'm4 16 12-12 4 4L8 20l-5 1Zm10-10 4 4',
  open: 'M10 4H5v15h15v-5M10 14 20 4m-7 0h7v7',
  close: 'M6 6l12 12M18 6 6 18',
  tool: 'M4 7h9m5 0h2M4 17h2m5 0h9M15.5 4.5a2.5 2.5 0 110 5 2.5 2.5 0 010-5ZM8.500 14.500a2.500 2.500 0 110 5 2.500 2.500 0 010-5Z',
  grip: 'M9 6v.5m6-.5v.5M9 12v.5m6-.5v.5M9 18v.5m6-.5v.5',
  palette: 'M21 12a9 9 0 1 0-9 9q3 0 2-3t3-3q4 0 4-3ZM7 11v.1m4-3v.1m5 1v.1'
};
const svgNS = 'http://www.w3.org/2000/svg';
// An element with a class, in `parent` when there is one, with text when given. `svg` and `path` are made as SVG.
export const el = (tag,css,parent,txt)=>{
  const result = tag==='svg'||tag==='path'?document.createElementNS(svgNS,tag):document.createElement(tag);
  result.setAttribute('class',css);
  if (txt!=null) result.textContent=txt;
  parent?.append(result);
  return result;
};
export function drawIcon(parent,name) {
  const svg=el('svg','tb-icon',parent);
  svg.setAttribute('viewBox','0 0 24 24');
  el('path','',svg).setAttribute('d',icons[name]);
  return svg;
}
// A button with a title, the icon of that name when there is one, and words when given.
export function button(parent,icon,label,fn,txt) {
  const b=el('button','tb-btn tb-'+icon+'-btn',parent);
  b.title=label;
  b.type='button';
  b.setAttribute('aria-label',label);
  if(icons[icon]) drawIcon(b,icon).setAttribute('aria-hidden','true');
  if(txt) el('span','',b,txt);
  b.onclick=fn;
  return b;
}
// Gives an element an object's place and size.
export function setBox(item,n) {
  item.style.left=n.x+'px'; item.style.top=n.y+'px';
  item.style.width=n.w+'px'; item.style.height=n.h+'px';
}
// A line on an SVG, in a colour.
export function path(svg,d,shade,width=1.7) {
  const p=el('path','',svg);
  p.setAttribute('d',d);
  p.setAttribute('stroke',shade);
  p.setAttribute('stroke-width',width);
  return p;
}
// A line from `a` to `b` with a head at `b`.
export function arrow(svg,a,b,shade) {
  const angle=Math.atan2(b.y-a.y,b.x-a.x);
  const tip=sign=>(b.x-12*Math.cos(angle+sign*.48))+','+(b.y-12*Math.sin(angle+sign*.48));
  return path(svg,'M'+a.x+','+a.y+'L'+b.x+','+b.y+'M'+tip(1)+'L'+b.x+','+b.y+'L'+tip(-1),shade,2);
}
