// The astronaut: how Main, Hotaru and the others stand, breathe, look around, walk and land.
import {astronautRenderer} from './astronaut-mesh.js';

const ease=(from,to,dt,rate)=>from+(to-from)*(1-Math.exp(-rate*dt));
// One landing squash: a quick press down, then a soft rebound over about 0.5 s.
export const landSquash=age=>age<0?0:age<.07?age/.07:Math.exp(-(age-.07)*7)*Math.cos(Math.max(0,age-.07)*5);
const clamp=(v,lo,hi)=>Math.min(hi,Math.max(lo,v));

// Smooth noise: a slow wander that never repeats.
const speck=(i,seed)=>{const v=Math.sin(i*127.1+seed*311.7)*43758.5453;return (v-Math.floor(v))*2-1};
function wander(t,seed){
  let sum=0, size=1;
  for(const rate of [1,2.17]){
    const x=t*rate, i=Math.floor(x), f=x-i, k=f*f*f*(f*(f*6-15)+10);
    sum+=size*(speck(i,seed+rate)*(1-k)+speck(i+1,seed+rate)*k);
    size*=.34;
  }
  return sum/1.34;
}
// One step of floating: the body drifts and turns, and its loose limbs follow late.
// `push` is a nudge from whoever is near, -1 to 1 each way.
export function stepFloat(m,dt,now,on=true,push=[0,0]){
  const f=m.fl, slow=now*.17;
  f.on=ease(f.on,on?1:0,dt,1.6);
  const pull=(p,v,to,k,c)=>{const a=(to-p)*k-v*c;v+=a*dt;return [p+v*dt,v]};
  const was=[f.x,f.y];
  [f.x,f.vx]=pull(f.x,f.vx,wander(slow,1)*.8+push[0]*.5,1.5,1.5);
  [f.y,f.vy]=pull(f.y,f.vy,wander(slow*1.18,2)*.8+push[1]*.35,1.5,1.5);
  const vx=dt?(f.x-was[0])/dt:0, vy=dt?(f.y-was[1])/dt:0;
  [f.roll,f.vr]=pull(f.roll,f.vr,wander(slow*.8,3)*.75-vx*1.3,1.1,1.15);
  [f.pitch,f.vp]=pull(f.pitch,f.vp,wander(slow*.7,4)*.8+vy*1.1,1.1,1.15);
  f.yaw=wander(slow*.52,5);
  const limb=(i,rest,drag)=>{[f.limbs[i],f.vl[i]]=pull(f.limbs[i],f.vl[i],rest-drag,3.2,1.25)};
  limb(0,.55+.35*wander(slow*1.5,6),vy*2.6+f.vr*.9);
  limb(1,.55+.35*wander(slow*1.4,7),vy*2.6-f.vr*.9);
  limb(2,.1+.5*wander(slow*1.2,8),f.vp*1.6+vx*1.6);
  limb(3,.1+.5*wander(slow*1.1,9),f.vp*1.6-vx*1.2);
  return m;
}

// One step of `dt` seconds toward the targets, with the breathing and glances that go on even when still.
// It works on plain objects only, so tests run it without WebGL. `now` is in seconds.
export function stepMotion(m,target,dt,now,resting=false){
  const walking=Boolean(target.walking);
  m.stride=ease(m.stride,walking?1:0,dt,walking?6:5);
  if(walking||m.stride>.02)m.walk=(m.walk+dt*Math.PI*(target.pace||2))%(Math.PI*2);
  m.face=ease(m.face,clamp(+target.face||0,-1,1),dt,walking?7:3.2);

  m.crouch=ease(m.crouch,clamp(+target.crouch||0,0,1),dt,10);
  if(target.land){m.landAge=0;target.land=false}
  if(m.landAge<Infinity)m.landAge+=dt;
  m.squash=m.landAge>1?0:clamp(landSquash(m.landAge),-.3,1);
  const calm=resting?1:0;
  m.breathe=.5+.5*Math.sin(now*Math.PI*2/(resting?5.5:3.4));
  const wander=(1-calm)*(1-.7*m.stride)*(.5*Math.sin(now*.37)+.35*Math.sin(now*.91+1.3));
  m.look=ease(m.look,clamp((+target.look||0)+wander*.6,-1,1),dt,7);
  const nodIdle=.12*Math.sin(now*.53+.4)*(1-calm);
  m.nod=ease(m.nod,clamp(calm*.7+nodIdle+.25*m.crouch-.15*m.stride*Math.abs(Math.sin(m.walk)),-1,1),dt,4);
  m.shift=ease(m.shift,(1-m.stride)*(1-.6*m.crouch)*(1-calm)*Math.sin(now*.43)*Math.sin(now*.17+.8),dt,3);
  return m;
}
// An astronaut at rest.
export const still=()=>({walk:0,stride:0,look:0,nod:0,crouch:0,squash:0,breathe:.5,shift:0,face:0,landAge:Infinity,
  fl:{on:0,x:0,y:0,vx:0,vy:0,roll:0,vr:0,pitch:0,vp:0,yaw:0,limbs:[.5,.5,0,0],vl:[0,0,0,0]}});

// One portrait that travels between places: the mesh for Main, and a picture for the others or while the mesh is missing.
export function createAstronaut(){
  const element=document.createElement('div');
  element.className='astronaut-model';
  element.setAttribute('aria-hidden','true');
  const image=document.createElement('img'), canvas=document.createElement('canvas');
  image.alt='';
  canvas.hidden=true;
  element.append(image,canvas);
  const reduced=matchMedia('(prefers-reduced-motion: reduce)');
  let main, resting, paint, loading, frame=0, last=-Infinity, version=0, before=0;
  const m=still(), target={walking:false,look:0,crouch:0,land:false,face:0,pace:2}, push=[0,0];
  let floats=false;

  // One frame, at most every 30 ms. With reduced motion it is one still pose.
  function draw(now){
    frame=0;
    if(!paint||!main||!element.isConnected||document.hidden||!element.clientWidth)return;
    if(now-last>=30||reduced.matches){
      const dpr=Math.min(2,devicePixelRatio||1);
      const width=Math.round(element.clientWidth*dpr), height=Math.round(element.clientHeight*dpr);
      if(canvas.width!==width||canvas.height!==height){canvas.width=width;canvas.height=height}
      const t=now*.001, dt=clamp((now-(before||now))*.001,0,.1);
      before=now;
      let drift=1;
      if(reduced.matches){
        Object.assign(m,still(),{crouch:clamp(+target.crouch||0,0,1),face:clamp(+target.face||0,-1,1),nod:resting?.7:0});
        drift=0;
      }else{
        stepMotion(m,target,dt,t,resting);
        if(resting)drift=.35;
        stepFloat(m,dt,t*(resting?.6:1),floats,push);
        push[0]*=Math.exp(-dt*.8);push[1]*=Math.exp(-dt*.8);
        drift*=1-m.fl.on;
      }
      const f=m.fl;
      if(f.on>.01)paint([-m.face*1.05*(1-f.on)+drift*.35*Math.sin(t*.56)+f.on*.62*f.yaw,drift*.046*Math.sin(t*.71)+f.on*.2*f.roll,
        drift*.056*Math.sin(t*.84)+f.on*.075*f.y],m);
      else paint([-m.face*1.05+drift*(1-Math.abs(m.face)*.7)*.35*Math.sin(t*.56),drift*.046*Math.sin(t*.71),drift*.056*Math.sin(t*.84)],m);
      last=now;
      canvas.hidden=false;
      image.hidden=true;
    }
    if(!reduced.matches){before=before||now;request()}else before=0;
  }
  function request(){
    if(!frame&&paint&&main&&element.isConnected&&!document.hidden&&element.clientWidth)frame=requestAnimationFrame(draw);
  }
  function load(){
    if(loading)return;
    const generation=++version;
    loading=astronautRenderer(canvas).then(drawMesh=>{
      if(generation===version){paint=drawMesh;request()}
    }).catch(()=>{});
  }
  canvas.addEventListener('webglcontextlost',event=>{
    event.preventDefault();
    ++version;
    paint=null;
    canvas.hidden=true;
    image.hidden=false;
  });
  canvas.addEventListener('webglcontextrestored',()=>{
    loading=null;
    if(main)load();
  });
  new ResizeObserver(()=>{last=-Infinity;request()}).observe(element);
  reduced.addEventListener('change',request);
  document.addEventListener('visibilitychange',request);

  return {element,
  // Sets targets, which the figure eases toward. `pace` is steps a second.
  act(a={}){
    if('walking' in a)target.walking=Boolean(a.walking);
    if('look' in a)target.look=clamp(+a.look||0,-1,1);
    if('crouch' in a)target.crouch=clamp(+a.crouch||0,0,1);
    if('face' in a)target.face=clamp(+a.face||0,-1,1);
    if('float' in a)floats=Boolean(a.float);
    if(a.push){push[0]=clamp(push[0]+a.push[0],-1,1);push[1]=clamp(push[1]+a.push[1],-1,1)}
    if('pace' in a)target.pace=clamp(+a.pace||2,.8,3.4);
    if(a.land)target.land=true;
    if(paint&&main){last=-Infinity;request()}
  },set(agent=null){
    main=!agent||agent.role==='main';
    resting=Boolean(agent?.asleep||agent?.state==='resting');
    const picture=window.TAKAMA_MODEL.avatarPath(agent);
    if(image.getAttribute('src')!==picture)image.src=picture;
    element.classList.toggle('resting',resting);
    if(!main||!paint){
      image.hidden=false;
      canvas.hidden=true;
    }
    if(main){
      load();
      last=-Infinity;
      request();
    }
  }};
}
