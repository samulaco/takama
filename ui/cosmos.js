// TAKAMA's backdrop of dust: the form of each place, and how the dust travels from one place to the next.
// Both renderers use the same points: a live one on the GPU, and a still one without it.

// -- forms of dust --------------------------------------------------------------------------------
const TAU = 2 * Math.PI;
const {sin, cos, sqrt, max, min} = Math;
const clamp = n => max(0, min(1, n));
// Types: 0 sky, 1 cloud, 2 crystal, 3 orbit, 4 wave, 5 planet, 6 traveling dust, 7 astronaut, 8 vortex.
const forms = {mist: 1, cloud: 1, crystal: 2, prism: 2, orbit: 3, wave: 4, tide: 4, astronaut: 7};
const patches = ['star','ring','wave','cross','moon'], movements = ['calm','drift','pulse','spin'];
const backdrop = 'radial-gradient(ellipse at 50% 42%, #0e141b, #07090d 45%, #040507 84%)';

function random(seed) {
  return () => (seed = (Math.imul(seed,1664525) + 1013904223) >>> 0) / 4294967296;
}

// Seven values per point: x, y, z, light, diameter, phase, blur.
// The astronaut also keeps a grain's part in its phase's whole number, and the way it faces packed into its blur.
function astronaut(count) {
  const points = new Float32Array(count * 7), rand = random(70121);
  const ball = () => { const v=rand()*2-1, a=TAU*rand(), r=sqrt(1-v*v); return [r*cos(a),v,r*sin(a)]; };
  const unit = ([x,y,z]) => { const l=Math.hypot(x,y,z)||1; return [x/l,y/l,z/l]; };
  const egg = ([cx,cy,cz],[a,b,c],box=1) => {
    let n=ball();
    if (box<1) n=n.map(v=>Math.sign(v)*Math.abs(v)**box);
    return [[cx+n[0]*a,cy+n[1]*b,cz+n[2]*c],unit([n[0]/a,n[1]/b,n[2]/c])];
  };
  // a soft tube through three joints
  const limb = (joints,width) => {
    const k=rand()*2, i=k<1?0:1, f=k-i, a=joints[i], b=joints[i+1], d=unit(b.map((v,n)=>v-a[n]));
    const side=unit([d[1]-d[2],d[2]-d[0],d[0]-d[1]]), up=[d[1]*side[2]-d[2]*side[1],d[2]*side[0]-d[0]*side[2],d[0]*side[1]-d[1]*side[0]];
    const t=TAU*rand(), n=side.map((v,j)=>v*cos(t)+up[j]*sin(t)), w=width*(1+.07*sin(k*26))*(1.08-.1*k);
    return [a.map((v,j)=>v+(b[j]-v)*f+n[j]*w),n,abs(sin(k*13))>.97?1:0];
  };
  const abs=Math.abs;
  for (let i=0,j=0; i<count; i++, j+=7) {
    const pick=rand(), side=rand()<.5?-1:1, size=rand()**5;
    let part=0, p, n, fold=0;
    if (pick<.25) {
      n=ball();
      const glass=n[2]>.4 && abs(n[1]-.03)<.6 && abs(n[0])<.82, rim=!glass && n[2]>.32 && abs(n[1]-.03)<.68 && abs(n[0])<.88;
      p=[n[0]*.35*(glass?1.03:1),-.5+n[1]*.34,n[2]*.35*(glass?1.05:1)];
      part=glass?1:0; fold=rim?1:0;
    } else if (pick<.47) { [p,n]=egg([0,.1,0],[.3,.34,.215],.8); fold=abs(p[1]-.36)<.012||abs(p[1]+.17)<.012?1:0; }
    else if (pick<.58) [p,n]=egg([0,.03,-.27],[.25,.31,.13],.45);
    else if (pick<.75) {
      part=side<0?2:3;
      if (rand()<.18) [p,n]=egg([side*.6,.31,.21],[.088,.095,.088]);
      else [p,n,fold]=limb([[side*.29,-.1,0],[side*.5,.1,.03],[side*.6,.26,.19]],.092);
    } else if (pick<.93) {
      if (rand()<.22) [p,n]=egg([side*.2,.93,.04],[.11,.075,.165],.8);
      else [p,n,fold]=limb([[side*.145,.36,0],[side*.2,.62,.07],[side*.2,.88,-.02]],.122);
    } else if (pick<.965) {
      // the patch, cut to shape by the shader
      part=4;
      const u=rand()*2-1, v=rand()*2-1;
      p=[u*.105,.06+v*.105,.222]; n=[u*.2,v*.2,1];
    } else {
      // a line drifting off behind
      part=5;
      const k=rand(), a=k*4.2;
      p=[.1+.62*k+.12*sin(a*1.7),.2-.95*k*k+.16*sin(a*2.1),-.36-.2*k]; p=p.map(v=>v+(rand()-.5)*.012); n=[0,0,1];
    }
    points[j]=p[0]; points[j+1]=p[1]; points[j+2]=p[2];
    points[j+3]=(.5+.5*size)*(fold?1.6:1);
    points[j+4]=1.05+1.1*size;
    points[j+5]=part+rand()*.999;
    points[j+6]=Math.floor((Math.atan2(n[2],n[0])/TAU+.5)*1023)*1024+Math.floor((n[1]*.5+.5)*1023);
  }
  return points;
}

// The vortex: streaks around a dark core, ten samples each on one orbit.
// Per sample: x = orbit radius, y = starting angle, z = height above the disk.
const STREAK=10, tail=R=>.014+.012/(R+.2)+.045*R;
function vortex(count) {
  const points = new Float32Array(count * 7), rand = random(31337);
  for (let i = 0, j = 0; i < count; i++, j += 7) {
    if (i % STREAK === 0) {
      const glow = rand() < .1, ring = !glow && rand() < .09, spritz = glow ? 0 : rand() ** 14, size = rand() ** 5;
      const R = glow ? .12 + .2 * rand() ** 1.6 : ring ? .15 + .03 * rand() : .17 + 1.2 * rand() ** 2.2;
      const flare = (rand() + rand() - 1) * .05 * (.35 + R);
      points[j] = R; points[j+1] = TAU * rand(); points[j+2] = flare;
      points[j+3] = glow ? .025 + .035 * rand() : (.1 + .34 * rand()) * (ring ? 1.4 : 1) * (1 + 3.2 * spritz);
      points[j+4] = glow ? 3 + 3 * rand() : (.6 + .55 * size + 1.1 * spritz) * (1 - .4 * min(R, 1));
      points[j+5] = rand();
      points[j+6] = glow ? .9 : .06 + .3 * min(R, 1);
    } else for (let k = 0; k < 7; k++) points[j+k] = points[j-7+k];
  }
  return points;
}

// The points of one type.
function geometry(type, count) {
  if (type===7) return astronaut(count);
  if (type===8) return vortex(count);
  const points = new Float32Array(count * 7);
  const rand = random(70121);
  for (let i = 0, j = 0; i < count; i++, j += 7) {
    const phase = rand(), size = rand() ** 5, spritz = rand() ** 12;
    let x, y, z, light, blur, diameter;
    if (type === 0) {
      x = rand() * 1.2 - .6;
      y = rand() * 1.2 - .6;
      z = rand() ** 4;
      light = (.13 + .67*size) * (.45 + .55*rand());
      diameter = .75 + .9 * z + 1.3 * size;
      blur = rand() < .028 ? .9 : .22;
      if (blur > .8) light *= .28;
    } else {
      // some grains line up into tracer lines
      const band = rand() * 2 - 1;
      const u = TAU * rand();
      const tracer = type===1 && phase<.108;
      const v = tracer ? Math.round(band*31)/31 : band;
      const r = sqrt(1-v*v);
      x = r*cos(u); y = v; z = r*sin(u);
      const grain = (rand()-.5) * (tracer ? .006 : .034 + .36*spritz);
      diameter = 1.04 + 1.37*size;
      blur = .05;
      if (type === 5) {
        const detail = sin(x*18 + y*10 + 4*sin(z*7+y*6))
          + cos(y*27 + 4*sin(x*11+z*13)) + .51*sin(y*91+x*45+2*sin(z*67));
        const radius = .96 + grain*.2 + .011*detail;
        x *= radius; y *= radius; z *= radius;
        light = .5 + detail * .135;
        diameter *= 1.25;
      } else if (type === 3) {
        const ring = i%4, a = u + ring, b = TAU*rand();
        const s = .76 + .09*cos(2*u) + .06*cos(b) + grain;
        const w = s*sin(a), h = .038*sin(b)+grain*.32;
        const tilt = .47 + ring*1.5;
        x = s*cos(a);
        y = w*cos(tilt)-h*sin(tilt);
        z = w*sin(tilt)+h*cos(tilt);
        light = .38 + .57*size;
      } else if (type === 2) {
        const s = .92 / (Math.abs(x)+Math.abs(y)+Math.abs(z)) + grain;
        x *= s; y *= s; z *= s;
        light = .26 + .72 * (Math.abs(x*y*z)<.003 ? 1 : size);
      } else if (type === 4) {
        const flow = sin(v*4.2+u*2)*.12 + sin(u*3)*.08;
        const s = .67+v*.27+flow+grain*.35;
        x = cos(u)*s; y = sin(u)*s;
        z = v*.5 + .33*cos(2*u+v*1.2);
        light = .43+.46*sin(10*v+2*u)**2;
      } else {
        // the cloud: a corrugated shell, folded over itself
        const a = sin(3.4*y + 1.9*x + 2.7*z);
        const b = cos(4.1*x - 2.3*z + 1.6*a);
        const c = sin(4.3*z + 4.7*y + 1.8*b);
        const d = cos(7*x + 9*y + 2.7*c - 4*z);
        const e = sin(19*y + 9*z - 7*x + 2.4*b + 1.9*d);
        const f = cos(24*x - 16*y + 9*z + 2.4*c + 2.1*e);
        const s = .815 + .105*a + .087*b + .07*c + .051*d + .026*e + .012*f + grain;
        const angle = .83*y + .19*c;
        const w = x*cos(angle) - z*sin(angle);
        z = (x*sin(angle) + z*cos(angle))*s + .08*b;
        x = w*s + .13*a;
        y = y*s + .12*b + .054*c;
        const ridge = clamp(.49+.27*d+.17*a+.11*e+.09*f+.27*c);
        light = .09+.83*ridge*ridge;
        diameter *= .82 + .35*ridge;
        if (tracer) light += .18;
        // a few loose flecks around the outline
        if (spritz > .86 && !tracer) {
          const drift = (spritz-.86)*2.55;
          x += drift*(1.1*x+.24*sin(5*y));
          y += drift*.8*y;
          z += drift*.95*z;
          light = (.1+.66*size)*(1-drift);
          diameter *= 1.05+size*.92;
        }
      }
      light *= .74+.46*rand();
      if (phase > .986) {
        diameter *= 1.27;
        light += .59;
      }
      if (type!==5 && spritz>.88) blur=.35;
    }
    points[j] = x;
    points[j+1] = y;
    points[j+2] = z;
    points[j+3] = light;
    points[j+4] = diameter;
    points[j+5] = phase;
    points[j+6] = blur;
  }
  return points;
}

// -- shaders --------------------------------------------------------------------------------------
const vertex = `#version 300 es
precision highp float;
layout(location=0) in vec3 position;
layout(location=1) in vec4 optics;
uniform vec2 screen, pointer;
uniform vec3 body, tint;
uniform float dpr, age, seed, energy, dispersal, density;
uniform int type, restCount, spotCount;
uniform vec3 suit, visor;
uniform int badge, motion;
uniform vec3 stir;        // where the mouse is, in pixels, and how much it disturbs
uniform vec4 rest[12];    // type 6 lies along these windows
uniform vec4 spots[12];   // where this body's dust goes, or came from: x, y, width, height; or x, y, radius, -1
out vec3 hue;
out float opacity, fuzz;
mat2 rotate(float a) {
  float c=cos(a), s=sin(a);
  return mat2(c,s,-s,c);
}
float chance(uint n) {
  uint k=uint(gl_VertexID)*31u+n;
  k^=k>>16; k*=0x7feb352du; k^=k>>15; k*=0x846ca68bu; k^=k>>16;
  return float(k>>8)/16777216.;
}
vec2 spot(vec4 s, vec3 p) {
  if(s.w<0.) return s.xy+s.z*p.xy*.96;
  float d=chance(1u)*2.*(s.z+s.w), off=(chance(2u)-.5)*(5.+90.*pow(chance(3u),9.));
  if(d<s.z) return s.xy+vec2(d,off);
  d-=s.z; if(d<s.w) return s.xy+vec2(s.z+off,d);
  d-=s.w; if(d<s.z) return s.xy+vec2(s.z-d,s.w+off);
  return s.xy+vec2(off,s.w-d+s.z);
}
void main() {
  vec3 p=position;
  vec2 pixel;
  float light=optics.x;
  float size=optics.y;
  float phase=optics.z;
  float t=age+seed;
  fuzz=optics.w;
  if (type == 0) {
    pixel=(p.xy+.5)*screen + pointer*(3.+16.*p.z);
    pixel.x+=sin(age*.04+phase*11.)*p.z*9.;
    pixel.y+=cos(age*.056+phase*5.)*p.z*6.;
    light*=density*(.9+.1*sin(age*.8+phase*100.));
    hue=mix(vec3(.64,.78,.93),vec3(1.,.96,.93),phase);
  } else {
    float part=0.;
    if(type == 7) {
      part=floor(phase); phase-=part;
      float turn=(floor(fuzz/1024.)/1023.-.5)*6.28318, ny=mod(fuzz,1024.)/1023.*2.-1.;
      vec3 n=vec3(cos(turn),0.,sin(turn))*sqrt(max(0.,1.-ny*ny)); n.y=ny;
      fuzz=.04;
      if(part==4.) {
        vec2 q=(p.xy-vec2(0.,.06))/.105; float r=length(q), a=atan(q.y,q.x);
        bool on=badge==0 ? r<.42+.5*pow(abs(cos(a*2.5+.785)),3.) : badge==1 ? abs(r-.68)<.2
          : badge==2 ? abs(q.y-.35*sin(q.x*5.))<.17||abs(q.y-.5-.35*sin(q.x*5.))<.1 : badge==3 ? (abs(q.x)<.2||abs(q.y)<.2)&&r<.92
          : r<.85&&length(q-vec2(.38,-.2))>.68;
        if(!on) light*=.16;
      }
      // the free arm greets now and then
      if(part==3.) {
        float wave=smoothstep(.55,1.,sin(t*.31+seed))*1.9+.1*sin(t*.7);
        vec3 c=vec3(.29,-.1,0.), d=p-c;
        d.xy=rotate(wave*(1.+.12*sin(t*3.2)))*d.xy; n.xy=rotate(wave)*n.xy; p=c+d;
      } else if(part==2.) { vec3 c=vec3(-.29,-.1,0.); float s=.12*sin(t*.5); p.xy=c.xy+rotate(s)*(p.xy-c.xy); }
      if(part==5.) p.xy+=.05*vec2(sin(t*.8+p.x*6.),cos(t*.6+p.x*5.));
      float yaw=-(.42*sin(t*.23)+pointer.x*.5)+(motion==3?t*.5:0.), nod=.1*sin(t*.31)+pointer.y*.16;
      p.xz=rotate(yaw)*p.xz; n.xz=rotate(yaw)*n.xz;
      p.yz=rotate(nod)*p.yz; n.yz=rotate(nod)*n.yz;
      float lean=-.12+.1*sin(t*.19);
      p.xy=rotate(lean)*p.xy; n.xy=rotate(lean)*n.xy;
      if(part!=5. && n.z<-.04) { gl_Position=vec4(2.,2.,2.,1.); gl_PointSize=1.; return; }
      p.xy/=1.-.13*p.z;
      float sun=max(0.,dot(n,normalize(vec3(-.5,-.62,.6)))), rim=pow(1.-clamp(n.z,0.,1.),2.5);
      light*=part==5. ? .5 : .1+.95*sun*sun+.5*rim;
      vec3 base=part==1. ? visor : part>=4. ? tint : suit;
      if(part==1.) light=light*.55+1.3*pow(sun,14.)+.1;
      if(part==4.) light*=1.5;
      hue=mix(base*(part==1.?.85:.72),vec3(1.),smoothstep(.55,1.3,light));
    } else if(type == 8) {
      // Inner grains orbit faster (Keplerian), and each one is drawn as a short arc along its orbit.
      float R=p.x, id=float(gl_VertexID%1000), kk=clamp((float(gl_VertexID%10)+.9*(fract(sin(id*12.9898)*43758.5453)-.5))/9.,0.,1.);
      float th=p.y+t*.006*pow(R,-1.5)-kk*(.014+.012/(R+.2)+.045*R)/R;
      float a=R*cos(th), b=R*sin(th);
      // light from the far side is bent up and over the core: there the disk looks closer to face-on
      float lens=exp(-R*3.2)*step(b,0.);
      vec2 v=rotate(-.3)*vec2(a, b*mix(.34,1.,lens)+p.z);
      p.xy=v;
      float ring=exp(-pow((R-.165)/.018,2.));
      light*=(.3+1.5*exp(-(R-.15)*7.)+1.6*ring)*(1.-.8*kk)*(1.-.25*cos(th))*(1.-smoothstep(.95,1.32,R));
      vec2 here=body.xy+body.z*v;
      light*=mix(.22,1.,smoothstep(.5,1.25,length(here-screen*vec2(.5,.46))/max(120.,min(screen.x,screen.y)*.27)));
      hue=mix(mix(vec3(.6,.66,.74),vec3(.72,.86,.99),phase),vec3(.98,.99,1.),smoothstep(.5,1.1,light));
    } else if(type == 6) {
      fuzz+=.1;
      hue=mix(.75*tint,vec3(.98,1.,1.),smoothstep(.1,.8,light));
    } else if(type == 5) {
      // From its ID, a world keeps one of four looks: plain, ringed, banded, or with a moon.
      int kind=int(seed*71.3)&3;
      vec3 q=p;
      bool ring=kind==1 && phase<.2, moon=kind==3 && phase<.05;
      p.xy=rotate(seed*5.)*p.xy;
      p.xz=rotate(.021*t+pointer.x*.08)*p.xz;
      if(ring) {
        float a=chance(8u)*6.2832+t*.05, rr=1.2+.34*sqrt(chance(9u))*(chance(10u)<.2?.4:1.);
        p=vec3(cos(a)*rr,sin(a)*rr*.24,sin(a)*rr);
        p.xy=rotate(-.36)*p.xy;
      } else if(moon) p=normalize(q)*.15+vec3(1.28*cos(t*.07),-.5+.12*sin(t*.07),.5*sin(t*.07)+.6);
      if(kind==2) light*=.62+.6*smoothstep(-.4,.7,sin(q.y*15.+1.2*sin(q.x*5.)));
      if(ring ? p.z<0. && length(p.xy)<.97 : moon ? normalize(q).z<0. : p.z<0.) { gl_Position=vec4(2.,2.,2.,1.); gl_PointSize=1.; return; }
      float sun=ring ? .55 : max(0.,dot(normalize(moon?q:p),vec3(-.59,-.68,.43)));
      float rim=ring||moon ? .1 : pow(max(0.,1.-p.z),3.);
      light=(.048+.97*sun*sun+.57*rim)*light;
      hue=mix(tint,vec3(.98),clamp(light*.54+rim*.21,0.,1.));
      size*=1.08;
    } else {
      if(type == 1) {
        p+=.068*sin(3.4*p.yzx + 1.4*p.zxy + t*.46);
        p+=.025*sin(6.*p.zxy - 3.*p.yzx - t*.6);
      }
      if(motion==3) p.xz=rotate(t*.42)*p.xz;
      p.xz=rotate(t*.139+pointer.x*.19)*p.xz;
      p.yz=rotate(.23*sin(.26*t)-pointer.y*.18)*p.yz;
      p.xy=rotate(-.29+.14*sin(t*.16))*p.xy;
      p.xy/=1.-.13*p.z;
      float focus=smoothstep(.07,1.22,abs(p.z-.53));
      fuzz+=focus*.55;
      light*=clamp(.82+.56*p.z-.18*p.y,.2,1.35);
      light*=.96+.04*sin(phase*111.+age*1.3);
      hue=mix(.6*tint,vec3(.98,1.,1.),smoothstep(.19,1.07,light));
    }
    if(motion==2) p.xy*=1.+.05*sin(t*1.5-length(p.xy)*2.);
    if(motion==1) p.xy+=vec2(.07*sin(t*.37),.09*sin(t*.53+1.));
    float dissolve=smoothstep(phase*.36,.66+phase*.34,dispersal);
    if(spotCount>0) {
      // Every grain leaves and arrives in its own time, and swings a little on the way.
      float e=clamp(dispersal*1.5-.5*chance(4u),0.,1.);
      e=e*e*e*(e*(6.*e-15.)+10.);
      vec2 from=type==6 ? spot(rest[int(chance(5u)*float(restCount))],p) : body.xy+body.z*p.xy;
      vec2 to=spot(spots[int(chance(6u)*float(spotCount))],p), way=to-from;
      float arc=sin(3.14159*e);
      pixel=mix(from,to,e)+arc*(vec2(-way.y,way.x)*(chance(7u)-.5)*.42+18.*vec2(sin(phase*40.+age),cos(phase*57.+age)));
      fuzz+=arc*.16;
      light*=density*(.98+.15*energy)*(1.-.35*arc);
    } else {
      float spin=phase*61.73+1.47*dissolve+sin(5.*p.y);
      p.xy+=dissolve*(p.xy*.35+vec2(cos(spin),sin(spin))*(.14+phase*.83));
      pixel=body.xy+body.z*p.xy;
      pixel+=dissolve*dissolve*(.5*screen-body.xy)*phase;
      light*=density*(1.-dissolve)*(.98+.15*energy);
    }
    vec2 away=pixel-stir.xy;
    float reach=type==5 ? 46. : 60.+body.z*.28;
    float push=stir.z*exp(-dot(away,away)/(2.*reach*reach))*(.35+.95*phase)*(type==5 ? .3 : 1.);
    vec2 out1=away/(length(away)+9.);
    pixel+=push*(out1*reach*.5+vec2(-out1.y,out1.x)*reach*.42);
    light*=1.+push*.5;
    size*=clamp(.71+body.z*.0016,.8,1.61);
  }
  float diameter=size*(1.+fuzz*2.4);
  gl_PointSize=max(1.,diameter*dpr);
  opacity=clamp(light*(1.-fuzz*.72),0.,1.);
  gl_Position=vec4((pixel/screen*2.-1.)*vec2(1.,-1.),0.,1.);
}`;

const fragment = `#version 300 es
precision mediump float;
in vec3 hue;
in float opacity, fuzz;
out vec4 color;
void main(){
  vec2 uv=gl_PointCoord*2.-1.;
  float r=dot(uv,uv);
  float grain=1.-smoothstep(.1,.96,r);
  float soft=exp(-4.3*r);
  float light=opacity*mix(grain,soft,min(1.,fuzz*1.75));
  color=vec4(hue*light,light*.64);
}`;

// -- live renderer --------------------------------------------------------------------------------
function rendererGL(gl) {
  const program = gl.createProgram();
  const buffers = new Map();
  gl.attachShader(program, compile(gl.VERTEX_SHADER, vertex));
  gl.attachShader(program, compile(gl.FRAGMENT_SHADER, fragment));
  gl.linkProgram(program);
  for (const shader of gl.getAttachedShaders(program)) gl.deleteShader(shader);
  if (!gl.getProgramParameter(program,gl.LINK_STATUS)) throw Error(gl.getProgramInfoLog(program));
  function compile(type,source) {
    const shader = gl.createShader(type);
    gl.shaderSource(shader,source);
    gl.compileShader(shader);
    if (!gl.getShaderParameter(shader,gl.COMPILE_STATUS)) throw Error(gl.getShaderInfoLog(shader));
    return shader;
  }
  const u = {};
  for (const name of ['screen','pointer','body','tint','seed','type','age','energy','dispersal','dpr','density','stir','restCount','spotCount','rest','spots',
    'suit','visor','badge','motion'])
    u[name] = gl.getUniformLocation(program,name);
  gl.useProgram(program);
  gl.enable(gl.BLEND);
  gl.blendFunc(gl.ONE,gl.ONE_MINUS_SRC_ALPHA);
  gl.enableVertexAttribArray(0);
  gl.enableVertexAttribArray(1);
  return {
    begin(w,h,dpr,x,y,t,stir) {
      gl.uniform3fv(u.stir,stir);
      gl.viewport(0,0,gl.canvas.width,gl.canvas.height);
      gl.clear(gl.COLOR_BUFFER_BIT);
      gl.uniform2f(u.screen,w,h);
      gl.uniform2f(u.pointer,x,y);
      gl.uniform1f(u.dpr,dpr);
      gl.uniform1f(u.age,t);
    },
    draw(body,count,dispersal,density,spots) {
      const {type,x,y,r,seed,rgb,active,rest} = body;
      gl.uniform1i(u.spotCount,spots?.length/4||0);
      if (spots?.length) gl.uniform4fv(u.spots,spots);
      gl.uniform1i(u.restCount,rest?.length/4||0);
      if (rest?.length) gl.uniform4fv(u.rest,rest);
      let record = buffers.get(type);
      if (!record || record.count < count) {
        const amount = type===0 ? 2000 : max(18000,Math.ceil(count/18000)*18000);
        if (!record) record = {buffer: gl.createBuffer()};
        gl.bindBuffer(gl.ARRAY_BUFFER,record.buffer);
        gl.bufferData(gl.ARRAY_BUFFER,geometry(type,amount),gl.STATIC_DRAW);
        record.count = amount;
        buffers.set(type,record);
      } else {
        gl.bindBuffer(gl.ARRAY_BUFFER,record.buffer);
      }
      gl.vertexAttribPointer(0,3,gl.FLOAT,false,28,0);
      gl.vertexAttribPointer(1,4,gl.FLOAT,false,28,12);
      gl.uniform1i(u.type,type);
      gl.uniform3f(u.body,x,y,r);
      gl.uniform3fv(u.tint,rgb);
      gl.uniform1i(u.motion,body.motion||0);
      if (type===7) { gl.uniform3fv(u.suit,body.suit); gl.uniform3fv(u.visor,body.visor); gl.uniform1i(u.badge,body.badge); }
      gl.uniform1f(u.seed,seed);
      gl.uniform1f(u.energy,active?1:0);
      gl.uniform1f(u.dispersal,dispersal);
      gl.uniform1f(u.density,density);
      gl.drawArrays(gl.POINTS,0,count);
    },
  };
}

// -- still renderer -------------------------------------------------------------------------------
// Draws each body once and keeps the picture. Traveling dust is left out, so places simply fade.
function renderer2D(canvas) {
  const ctx = canvas.getContext('2d');
  const plates = new Map(), meshes = new Map();
  let cacheArea=0;
  // The kept picture of one body, with a soft spot for every grain.
  function plate(body,count,dpr,density,w2,h2) {
    const {type,seed,rgb,r} = body;
    const width = min(1200, max(128, Math.round(2.8*r*dpr/16)*16));
    const key = [width,seed,type,rgb,dpr,type===8?w2+'x'+h2:''].join(':');
    if (plates.has(key)) {
      const cached=plates.get(key);
      plates.delete(key);
      plates.set(key,cached);
      return cached;
    }
    const el = document.createElement('canvas');
    el.width = el.height = width;
    const c = el.getContext('2d');
    const image = c.createImageData(width,width);
    const bytes = image.data;
    if (!meshes.has(type) || meshes.get(type).length < count*7) {
      meshes.set(type, geometry(type,max(18000,count)));
    }
    const pts = meshes.get(type);
    const scale = width / 2.8;
    const a = seed*5, b = seed*.056;
    const sa = sin(a), ca = cos(a), sb = sin(b), cb = cos(b);
    const spin = -.29+seed*.139;
    const s = sin(spin), co = cos(spin);
    for (let i = 0; i < count*7; i+=7) {
      let x = pts[i], y = pts[i+1], z = pts[i+2], l = pts[i+3], fuzz = pts[i+6];
      let mix;
      if (type === 8) {
        const R=x, th=y, id=(i/7)%1000, kk=clamp(((i/7)%STREAK+.9*(((sin(id*12.9898)*43758.5453)%1+1)%1-.5))/(STREAK-1),0,1), b0=R*sin(th-kk*tail(R)/R);
        const a=R*cos(th-kk*tail(R)/R), lens=b0<0?Math.exp(-R*3.2):0, flare=z;
        const sy=b0*(.34+.66*lens)+flare;
        x=a*cos(.3)+sy*sin(.3); y=-a*sin(.3)+sy*cos(.3);
        const ring=Math.exp(-(((R-.165)/.018)**2));
        l*=(.3+1.5*Math.exp(-(R-.15)*7)+1.6*ring)*(1-.8*kk)*(1-.25*cos(th))*(1-clamp((R-.95)/.37));
        const d=Math.hypot(body.x+r*x-w2*.5,body.y+r*y-h2*.46)/max(120,min(w2,h2)*.27);
        l*=.22+.78*clamp((d-.5)/.75);
        mix=clamp((l-.5)/.6);
      } else if (type === 7) {
        const turn=(Math.floor(fuzz/1024)/1023-.5)*TAU, ny=fuzz%1024/1023*2-1, flat=sqrt(max(0,1-ny*ny));
        if (sin(turn)*flat<0) continue;
        const sun=max(0,-.5*cos(turn)*flat-.62*ny+.6*sin(turn)*flat);
        fuzz=.04;
        l*=.12+.9*sun*sun;
        mix=clamp(l*.8);
      } else if (type === 5) {
        const q = ca*x-sa*y;
        y = sa*x+ca*y;
        x = cb*q-sb*z;
        z = sb*q+cb*z;
        if (z < 0) continue;
        const sun = max(0,(-.59*x-.68*y+.43*z)*1.03);
        const rim = (1-z)**3;
        l *= .048+.97*sun*sun+.57*rim;
        mix = clamp(l*.54+rim*.21);
      } else {
        if (type === 1) {
          x += .068*sin(3.4*y+1.4*z+seed*.46);
          y += .068*sin(3.4*z+1.4*x+seed*.46);
        }
        const q = (x*co-y*s)/(1-.13*z);
        y = (x*s+y*co)/(1-.13*z);
        x = q;
        const f = clamp((Math.abs(z-.53)-.07)/1.15);
        fuzz += .55*f*f*(3-2*f);
        l *= max(.2,min(1.35,.82+.56*z-.18*y));
        mix = clamp((l-.19)/.88);
      }
      l = clamp(l * density * (1-fuzz*.72));
      const power = type===5||type===8 ? 1 : .6;
      const red = 255 * (rgb[0]*power*(1-mix)+mix);
      const green = 255 * (rgb[1]*power*(1-mix)+mix);
      const blue = 255 * (rgb[2]*power*(1-mix)+mix);
      const radius = max(.8,pts[i+4]*(1+fuzz*2.4)*(.71+r*.0016)*scale/r*.51);
      const px = width*.5+x*scale, py = width*.5+y*scale;
      for (let yy = max(0,Math.ceil(py-radius)); yy<=py+radius && yy<width; yy++) {
        for (let xx = max(0,Math.ceil(px-radius)); xx<=px+radius && xx<width; xx++) {
          const d = ((xx-px)**2+(yy-py)**2)/(radius*radius);
          if (d>=1) continue;
          const strength = l*(1-d)*(1-d);
          const inv = 1-strength*.64;
          const j = (yy*width+xx)*4;
          bytes[j] = red*strength+inv*bytes[j];
          bytes[j+1] = green*strength+inv*bytes[j+1];
          bytes[j+2] = blue*strength+inv*bytes[j+2];
          bytes[j+3] = 255*strength+inv*bytes[j+3];
        }
      }
    }
    // Canvas2D takes unpremultiplied color
    for (let i=0;i<bytes.length;i+=4) {
      if (!bytes[i+3]) continue;
      const multiplier=255/bytes[i+3];
      for (let k=i;k<i+3;k++) bytes[k] *= multiplier;
    }
    c.putImageData(image,0,0);
    cacheArea+=width*width;
    while (plates.size && cacheArea>12000000) {
      const oldest=plates.keys().next().value;
      cacheArea-=plates.get(oldest).width**2;
      plates.delete(oldest);
    }
    plates.set(key, el);
    return el;
  }
  let dpr, width, height, pointerX, pointerY;
  const stars=geometry(0,2000);
  return {
    begin(w,h,ratio,x,y) {
      width=w; height=h; dpr=ratio; pointerX=x; pointerY=y;
      ctx.setTransform(dpr,0,0,dpr,0,0);
      ctx.clearRect(0,0,w,h);
    },
    draw(body,count,dispersal,density) {
      if (body.type===0) {
        ctx.fillStyle = '#cedff4';
        for(let i=0;i<count*7;i+=7) {
          const depth=stars[i+2]*16+3;
          ctx.globalAlpha=stars[i+3]*density;
          const size=stars[i+4]*.68;
          ctx.fillRect(width*(.5+stars[i])+pointerX*depth,height*(.5+stars[i+1])+pointerY*depth,size,size);
        }
        ctx.globalAlpha=1;
        return;
      }
      if (body.type===6) return;
      const texture=plate(body,count,dpr,density,width,height);
      const half=1.4*body.r*(1+dispersal*.28);
      ctx.globalAlpha=clamp(1-dispersal);
      ctx.drawImage(texture,body.x-half,body.y-half,half*2,half*2);
      ctx.globalAlpha=1;
    },
  };
}

// -- what a place shows ---------------------------------------------------------------------------
function color(hex) {
  if (!/^#[0-9a-f]{6}$/i.test(hex)) return [.53,.78,1];
  return [1,3,5].map(i => parseInt(hex.slice(i,i+2),16)/255);
}

// Twelve spots for the grains to choose from, as many as the shader's arrays hold. Long edges and large worlds get more.
function places(list) {
  const all = list.slice(0,12).map(t => t.w===undefined ? {at:[t.x,t.y,t.r,-1],size:t.r*4} : {at:[t.x,t.y,t.w,t.h],size:t.w+t.h});
  if (!all.length) return null;
  const share = all.map(() => 1);
  for (let left=12-all.length; left>0; left--) {
    const i = all.reduce((best,a,n) => a.size/share[n] > all[best].size/share[best] ? n : best, 0);
    share[i]++;
  }
  return new Float32Array(all.flatMap((a,i) => Array(share[i]).fill(a.at).flat()));
}

// The bodies of a place: the vortex on Home, planets in Worlds, forms in Explore.
function targetsFor(mode,targets,w,h) {
  if (mode === 'home') return [{x:w*(w<600?.76:.72),y:h*(w<600?.15:.27),r:Math.hypot(w,h)*(w<600?.6:.97),seed:0,
    rgb:[.6,.72,.85],active:true,type:8,vortex:true}];
  if (mode !== 'worlds' && mode !== 'explore') return [];
  return targets.filter(t => t && Number.isFinite(t.x) && Number.isFinite(t.y)
      && Number.isFinite(t.r) && t.r>0 && t.x+t.r*1.3>=0 && t.x-t.r*1.3<=w
      && t.y+t.r*1.3>=0 && t.y-t.r*1.3<=h)
    .map(t => ({
      x:t.x,y:t.y,r:t.r,rgb:color(t.color),active:!!t.active,
      seed: ((t.seed|0) * 0.61803398875 % 1)*TAU,
      type: mode==='worlds' ? 5 : (Object.hasOwn(forms,t.form) ? forms[t.form] : 1),
      suit:color(t.suit||'#dfe4ea'), visor:color(t.visor||'#e7b661'),
      badge:max(0,patches.indexOf(t.patch)), motion:max(0,movements.indexOf(t.movement))
    }));
}

// -- the sky --------------------------------------------------------------------------------------
const OPENING=3600, BRIEF=1100, TRAVEL=1500;    // milliseconds, each different from the others

// The sky on `canvas`. `brief`: its opening is the short one.
export function createCosmos(canvas,brief=false) {
  const first = brief ? BRIEF : OPENING;
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)');
  canvas.style.background = backdrop;
  let gl, renderer, spare = null, frame = 0, timer = 0;
  let w, h, dpr, mode='', bodies = [], prior=[], source=[];
  let x=0,y=0,aimX=0,aimY=0;
  let change=-1000, last=0, time=0;
  // how long this change takes, and its wait
  let span=first, waiting=0;
  // the windows here, and in the place before
  let windows=[], left=[];
  const mouse={x:-999,y:-999,power:0,aimX:-999,aimY:-999,aim:0};
  // the opening waits for the GPU's first frame
  let ready=false, warming=null;
  // Goes over to the still renderer. A canvas keeps its first context type, so a spare one stands over it,
  // and the original stays to hear when the GPU comes back.
  function fallback() {
    canvas.dataset.renderer='still';
    if (gl) {
      if (!spare) {
        spare = document.createElement('canvas');
        spare.setAttribute('aria-hidden','true');
        spare.style.cssText = 'position:fixed;inset:0;width:100%;height:100%;pointer-events:none';
        spare.style.zIndex = getComputedStyle(canvas).zIndex;
        canvas.after(spare);
      }
      renderer = renderer2D(spare);
    } else renderer = renderer2D(canvas);
  }
  // Starts the live renderer, or the still one. The browser check reads `data-renderer`: a shader error shows only there.
  function initialize() {
    try {
      gl=canvas.getContext('webgl2',{alpha:true,antialias:false,depth:false,stencil:false,powerPreference:'low-power'});
      if (!gl) return fallback();
      renderer = rendererGL(gl);
      canvas.dataset.renderer='live';
      spare?.remove();
      spare=null;
    } catch (e) {
      console.error('TAKAMA · using static particles',e);
      fallback();
    }
  }
  function lost(event) {
    ready=true;
    event.preventDefault();
    fallback();
    resize();
  }
  function restored() {
    initialize();
    resize();
  }
  function resize() {
    w=window.innerWidth;
    h=window.innerHeight;
    dpr=min(2,window.devicePixelRatio||1,Math.sqrt(4500000/max(1,w*h)));
    for (const el of [canvas,spare]) if (el) {
      el.width=Math.round(w*dpr); el.height=Math.round(h*dpr);
    }
    bodies=targetsFor(mode,source,w,h);
    prior=[];
    request();
  }
  function point(e) {
    if (reduced.matches || e.pointerType==='touch') return;
    aimX=2*e.clientX/w-1; aimY=2*e.clientY/h-1;
    if (mouse.aimX<-900) { mouse.x=e.clientX; mouse.y=e.clientY; }
    mouse.aim=min(1.5,mouse.aim+.012*Math.hypot(e.clientX-mouse.aimX,e.clientY-mouse.aimY)+.02);
    mouse.aimX=e.clientX; mouse.aimY=e.clientY;
    request();
  }
  function request() {
    if (frame || document.hidden) return;
    clearTimeout(timer);
    frame=requestAnimationFrame(render);
  }
  const sky = {type:0,x:0,y:0,r:0,rgb:[1,1,1],seed:0,active:false};
  function render(now) {
    frame=0;
    if (document.hidden) return;
    const dt = min(60,now-last);
    last=now;
    const still = reduced.matches;
    if (!still) time+=dt*.001;
    const ease = 1-Math.exp(-dt*.006);
    x=still?0:x+(aimX-x)*ease;
    y=still?0:y+(aimY-y)*ease;
    // the stir trails the mouse and calms slowly
    const follow=1-Math.exp(-dt*.009);
    mouse.x+=(mouse.aimX-mouse.x)*follow; mouse.y+=(mouse.aimY-mouse.y)*follow;
    mouse.aim*=Math.exp(-dt*.0011);
    mouse.power+=(mouse.aim-mouse.power)*(1-Math.exp(-dt*.005));
    const moving=Math.abs(x-aimX)+Math.abs(y-aimY)>.005||(bodies.length>0&&mouse.power>.02);
    if (!ready) {
      if (!gl || spare || (warming && gl.getSyncParameter(warming,gl.SYNC_STATUS)===gl.SIGNALED)) ready=true;
      change=now;
    }
    // nothing leaves until there is somewhere to go
    if (waiting && now<waiting) change=now;
    const transition=still?1:clamp((now-change)/span);
    const staticRender=!gl || !!spare;
    renderer.begin(w,h,dpr,x,y,time,[mouse.x,mouse.y,still||span===first&&transition<1?0:mouse.power]);
    const quiet = mode==='comms'||mode==='canvas'||mode==='world';
    renderer.draw(sky,min(2000,max(500,Math.floor(w*h/900))),0,quiet ? .54 : 1);
    function group(items,scatter,strength=1,spots=null) {
      if (!items.length || strength<=0 || (!spots && scatter>=1)) return;
      const budget=Math.max(1,Math.floor(180000/items.length));
      for(const b of items) {
        const count = b.type===8 ? (staticRender ? 42000 : 150000) : b.type===6 ? 30000 : min(budget,max(4600,Math.floor(b.r*b.r*2.8)));
        const density = b.type===8 ? 1 : b.type===6 ? .62
          : min(1.4, (b.type===5 ? 1.1 : .75)*2.8*b.r*b.r/count);
        renderer.draw(b,count,scatter,density*strength,spots);
      }
    }
    if (transition<1 && !still) {
      const opening=span===first;
      if (bodies.length) {
        // the old form gives way to what arrives
        const from=opening||staticRender ? null : places(prior.length?prior:left);
        if (prior.length) group(prior,staticRender?clamp(transition*1.65):0,1-clamp(transition/.3));
        group(bodies,1-(opening?transition**.8:transition),from?clamp(transition/.22):1,from);
      } else {
        const to=staticRender ? null : places(windows), dust=prior.length ? prior : left.length&&to ? [dustOf(left)] : [];
        group(dust,to?transition:clamp(transition*1.65),to?1-clamp((transition-.62)/.38):1,to);
      }
    } else group(bodies,0);
    if (transition===1) { prior=[]; waiting=0; }
    if (!ready && !warming) { warming=gl.fenceSync(gl.SYNC_GPU_COMMANDS_COMPLETE,0); gl.flush(); }
    if (!still) {
      if (transition<1 || moving) request();
      else if (!staticRender) timer=setTimeout(request,bodies[0]?.vortex?16:bodies.length?22:95);
    }
  }
  const dustOf=list=>({type:6,x:0,y:0,r:200,seed:0,rgb:[.56,.79,1],active:false,rest:places(list)});
  // Goes to a place and its bodies. `again`: the same place shows something else, and its dust goes over to it.
  // Interrupted early, what was leaving turns around instead of jumping.
  function set(next,targets=[],again=false) {
    if (again && mode===next) {
      prior=bodies; left=[]; windows=[];
      span=TRAVEL; change=performance.now(); waiting=0;
    }
    if (mode!==next) {
      const now=performance.now(), early=now-change<span*.4 && prior.length;
      if (!early) { prior=bodies; left=bodies.length?[]:windows; }
      span=mode ? TRAVEL : first;
      change=mode ? now : -1000;
      waiting=mode ? now+900 : 0;
      windows=[];
      mode=next;
    }
    source=targets;
    bodies=targetsFor(mode,source,w,h);
    if (waiting && bodies.length) waiting=1;
    request();
  }
  // Takes the windows that just arrived, as rectangles on screen; the dust settles along them.
  function settle(list) {
    windows=list.filter(r => r.w>30 && r.h>14 && r.x<w && r.y<h && r.x+r.w>0 && r.y+r.h>0);
    if (waiting) waiting=1;
    request();
  }
  for (const [el,name,fn] of [
    [canvas,'webglcontextlost',lost], [canvas,'webglcontextrestored',restored],
    [window,'resize',resize], [window,'pointermove',point],
    [document,'visibilitychange',request], [reduced,'change',request]
  ]) el.addEventListener(name,fn);
  initialize();
  resize();
  return {set,settle};
}

