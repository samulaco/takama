// What is selected on the board, and the bar of what can be done to it.
import {editable,clone,uid,shapeable,paintable,colorFor,bounds,withGroup,onScreen,barSpot} from './board-model.js';
import {el,button} from './board-kit.js';
import {isDated,withContents} from './dated-model.js';

// The selection of `board` (board.js). Returns what the other parts call.
export function boardSelection(board) {
  const {selected,entries,actions,opts,root}=board;
  function select(ids) {
    selected.clear();
    withGroup(board.nodes,ids).forEach(id=>selected.add(id));
    refreshSelection();
  }
  // Groups the selection, or takes the group apart.
  function bind(on) {
    const group=board.selection(), id=on?uid():null;
    for(const n of group) if(on) n.group=id; else delete n.group;
    board.commit();
    refreshSelection();
  }
  // Marks what is selected and builds the bar of what can be done to it.
  function refreshSelection(){
    entries.forEach(({box},id)=>box.classList.toggle('tb-picked',selected.has(id)));
    actions.replaceChildren();
    const group=board.selection(), n=group[0];
    if(n) {
      if(group.length===1&&(editable.has(n.kind)||isDated(n))) button(actions,'edit',isDated(n)?'Name this board':'Edit text',()=>board.edit(n));
      if(group.length===1) opts.docTools?.(actions,clone(n),button);
      if(group.length===1&&n.kind==='file'&&opts.openFile) button(actions,'open','Open file',()=>opts.openFile(n.path));
      if(opts.study&&group.filter(o=>o.kind==='file'||o.kind==='note'||o.kind==='text').length>1)
        button(actions,'link','Connect these to work on them together',()=>opts.study(board.getSelection()),'Connect');
      if(group.length===1&&n.kind==='callout'&&n.stance==='differs'&&n.by) {
        const settle=how=>()=>{if(how) n.settled=how; else delete n.settled;board.sync();board.commit();};
        if(n.settled) {
          if(opts.remember) button(actions,'agree','Agree on this for the whole project',()=>{
            const about=n.anchor&&board.find(n.anchor.id);
            opts.remember({text:n.settled==='kept'?about?.text||about?.title||'':n.text||'',why:n.settled==='both'?'Both can stand':''});
          },'Agree on this');
          button(actions,'undo','Open this again',settle(null),'Reopen');
        }
        else {
          button(actions,'agree','They are right',settle('agreed'),'Agree');
          button(actions,'settle','Keep it as it is',settle('kept'),'Keep as is');
          button(actions,'settle','Both can stand',settle('both'),'Both stand');
          if(opts.tryWay) button(actions,'duplicate','Try it on a copy of this canvas',()=>opts.tryWay(clone(n)),'Try it');
        }
      }
      if(opts.follow&&group.length===1&&opts.hasLine(board.nodes,n.id)) button(actions,'line','Follow where this came from and where it went',
        ()=>opts.follow(n.id),'Its line');
      if(opts.share&&group.length===1&&['note','text','palette','diagram','compare','chart','scene'].includes(n.kind))
        button(actions,'share','Share this in the Open Studio',()=>opts.share(clone(n)),'Share');
      if(opts.ask) button(actions,'ask','Ask about selection',()=>opts.ask(board.getSelection()),'Ask');
      if(opts.shape&&group.some(shapeable)) button(actions,'tool','Have an agent make a tool for this',()=>opts.shape(board.getSelection()),'Tool');
      if(paintable(group).length) {
        const hue=button(actions,'palette','Change color',()=> {
          swatches.hidden=!swatches.hidden;
          positionActions();
        });
        hue.style.color=colorFor(n);
        const swatches=el('div','tb-swatches tb-glass',actions);
        swatches.hidden=true;
        board.swatchRow(swatches,shade=>{board.setInk(shade);board.paint(group,shade);},()=>colorFor(n));
      }
      if(group.length>1) {
        const one=n.group&&group.every(o=>o.group===n.group);
        button(actions,'group',one?'Ungroup':'Group',()=>bind(!one));
      }
      if(opts.toCanvas&&group.every(o=>o.kind!=='chat')) button(actions,'move','Move to another canvas',
        ()=>opts.toCanvas(clone(withContents(group,board.nodes))));
      if(group.every(o=>o.kind!=='chat'&&!isDated(o))) button(actions,'duplicate','Duplicate (⌘D)',board.duplicate);
      button(actions,'remove','Remove from canvas',()=>board.remove());
    }
    positionActions();
  }
  // Puts the bar above the selection, or below it, inside frame(). A lone conversation has none.
  function positionActions() {
    const group=board.selection();
    actions.hidden=!!board.gesture||!!board.editing||!group.length||(group.length===1&&group[0].kind==='chat');
    if(actions.hidden) return;
    const page={w:root.clientWidth,h:root.clientHeight}, box=onScreen(bounds(group),board.view,page);
    if(box.right<0||box.bottom<0||box.left>page.w||box.top>page.h){actions.hidden=true; return;}
    const f=board.frame();
    actions.style.maxWidth=Math.max(200,f.w+38)+'px';
    const spot=barSpot(box,f,{w:actions.offsetWidth,h:actions.offsetHeight});
    actions.style.left=spot.left+'px';
    actions.style.top=spot.top+'px';
  }
  return {select,positionActions,refreshSelection};
}
