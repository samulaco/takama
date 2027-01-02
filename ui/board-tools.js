// The board's tool bar: the tools, the colour of new marks, undo and redo, and zoom.
import {palette,limit,paintable} from './board-model.js';
import {el,button} from './board-kit.js';

// Each tool: its name in the code, its name on the page, and its key.
const tools = [
  ['select','Select','V'],['hand','Pan','H'],['note','Note','N'],['text','Text','T'],
  ['rect','Rectangle','R'],['ellipse','Ellipse','O'],['arrow','Connect','A'],
  ['stroke','Pencil','P'],['comment','Comment','C']
];
const shadeNames = ['Blue','White','Mint','Amber','Rose','Lilac'];   // the palette's colours, in its order
const INK = 'takama.space.ink';   // the owner's last colour, on this device
export const ownInk = ()=>{try{const c=localStorage.getItem(INK);return /^#[\da-f]{6}$/i.test(c)?c:null}catch{return null}};

// Builds the bar of `board` (board.js), after the view: a button holds its `fit`. Returns what the other parts call.
export function boardTools(board) {
  const {buttons,toolsBar,root,zoomBar,opts,hint}=board;
  const mine=tools.filter(t=>(!opts.tools||opts.tools.includes(t[0]))&&(t[0]!=='comment'||opts.comment));
  for (const [id,label,shortcut] of mine) {
    buttons[id]=button(toolsBar,id,label+' ('+shortcut+')',()=>activate(id));
  }
  if(opts.dated) button(toolsBar,'board','New board for this session (B)',()=>board.addBoard());
  // The colour of the next marks, and of what is selected now.
  const inkBtn=button(toolsBar,'ink','Color for new marks',()=>{
    inks.hidden=!inks.hidden;
    inkBtn.setAttribute('aria-expanded',String(!inks.hidden));
    const a=inkBtn.getBoundingClientRect(), b=root.getBoundingClientRect();
    inks.style.left=limit(a.left+a.width/2-b.left,inks.offsetWidth/2+8,root.clientWidth-inks.offsetWidth/2-8)+'px';
    inks.style.bottom=b.bottom-a.top+12+'px';
  });
  inkBtn.setAttribute('aria-expanded','false');
  const inks=el('div','tb-glass tb-inks',root);
  inks.hidden=true;
  swatchRow(inks,shade=>{
    setInk(shade);
    if(paintable(board.selection()).length){paint(board.selection(),shade);}
  },()=>board.strokeColor);
  function closeInks(){
    inks.hidden=true;
    inkBtn.setAttribute('aria-expanded','false');
  }
  function setInk(shade){
    board.ink=board.strokeColor=shade;
    inkBtn.style.setProperty('--tb-swatch',shade);
    try{localStorage.setItem(INK,shade);}catch{}
  }
  inkBtn.style.setProperty('--tb-swatch',board.strokeColor);
  function swatchRow(bar,choose,now){
    palette.forEach((shade,i)=>{
      const sample=button(bar,'swatch',shadeNames[i],()=>choose(shade));
      sample.style.setProperty('--tb-swatch',shade);
    });
    const any=el('label','tb-btn tb-any',bar);
    any.title='Any color';
    const well=el('input','',any);
    well.type='color';
    well.setAttribute('aria-label','Any color');
    well.value=now();
    well.onchange=()=>choose(well.value);
  }
  function paint(group,shade){
    for(const o of paintable(group)) o.color=shade;
    board.sync(); board.commit();
  }
  const steps=innerWidth<640&&mine.length>8?zoomBar:toolsBar;
  const undoBtn=button(steps,'undo','Undo (⌘Z)',()=>board.undo());
  const redoBtn=button(steps,'redo','Redo (⇧⌘Z)',()=>board.redo());
  if(opts.history) button(steps,'history','Canvas history',opts.history);
  button(zoomBar,'smaller','Zoom out',()=>board.zoom(board.view.scale/1.2));
  const percent=button(zoomBar,'percent','Actual size',()=>board.zoom(1));
  button(zoomBar,'larger','Zoom in',()=>board.zoom(board.view.scale*1.2));
  button(zoomBar,'fit','Fit to view (F)',board.fit);
  // Picks a tool, says how to use it, and clears the selection.
  function activate(id) {
    closeInks();
    board.tool=id;
    root.dataset.tbTool=id;
    for(const [name,b] of Object.entries(buttons)) b.setAttribute('aria-pressed',String(id===name));
    const tips={
      comment:'Press where something should change · Esc to finish',arrow:'Drag between two objects to connect them',
      stroke:'Draw on the canvas · Esc to finish',hand:'Drag to pan · Esc to finish',
      note:'Click to place a note',text:'Click to write',
      rect:'Click or drag to draw a rectangle',ellipse:'Click or drag to draw an ellipse'
    };
    hint.hidden=!tips[id];
    hint.textContent=tips[id]||'';
    if(id!=='select') board.select([]);
  }
  return {percent,activate,undoBtn,redoBtn,swatchRow,setInk,paint,inks,closeInks,mine};
}
