// The astronaut's mesh, from one bundled GLB: its head, torso, arms and legs bend without a rig.

// Where the parts meet, as fractions of this one mesh's height: 0 = feet, 1 = antenna.
const PARTS={neck:.34,hip:.17,armX:.115,shoulder:.29,hands:.10};
const vertex=(y0,y1)=>`#version 300 es
layout(location=0) in vec3 position;
layout(location=1) in vec3 normal;
layout(location=2) in vec2 uv;
uniform vec2 scale;
uniform vec3 pose;
uniform vec4 gait;   // walk phase, stride, look, nod
uniform vec4 body;   // crouch, squash, breathe, shift
uniform vec4 limbs;  // weightless: each arm's lift, each leg's swing
uniform vec3 air;    // weightless: how much, drift sideways, pitch
out vec2 texCoord;
out vec3 direction;
out vec3 parts;
const float Y0=${y0.toFixed(5)}, H=${(y1-y0).toFixed(5)};
const float NECK=${PARTS.neck}, HIP=${PARTS.hip}, ARMX=${PARTS.armX}, SHOULDER=${PARTS.shoulder}, HANDS=${PARTS.hands};
mat2 turn(float angle) {
  float c=cos(angle),s=sin(angle);
  return mat2(c,s,-s,c);
}
void main(){
  vec3 p=position,n=normal;
  float h=(p.y-Y0)/H, ax=abs(p.x);
  float head=smoothstep(NECK-.05,NECK+.04,h);
  float arm=smoothstep(ARMX-.02,ARMX+.035,ax)*smoothstep(HANDS-.05,HANDS+.03,h)*(1.-head);
  float leg=(1.-smoothstep(HIP-.04,HIP+.03,h))*(1.-arm);
  float torso=max(1.-head-arm-leg,0.);
  float side=smoothstep(-.035,.035,p.x)*2.-1.;
  float walk=gait.x, stride=gait.y, crouch=body.x, squash=body.y, breathe=body.z, shift=body.w;
  parts=vec3(head,arm,leg);
  // Crouch: the legs fold, the body drops onto them, the knees come forward.
  float legH=min(h,HIP), upH=max(h-HIP,0.);
  float folded=Y0+H*(legH*(1.-.42*crouch)+upH*(1.-.05*crouch));
  p.y=folded;
  p.z+=crouch*(.055*leg*sin(3.14159*clamp(h/HIP,0.,1.))+.03*head+.012*torso);
  p.x+=crouch*.03*side*leg*sin(3.14159*clamp(h/HIP,0.,1.));
  // Breathing swells the chest and lifts the head a hair.
  p.xz*=1.+.016*breathe*torso;
  p.y+=.004*breathe*(head+.5*torso);
  // Idle weight shift: hips slide, shoulders and head lean the other way.
  p.x+=shift*(.014*(leg+torso*.6)-.010*(head+arm*.6));
  p.y-=.006*abs(shift)*leg;
  // Walk: legs lift and swing, arms swing against them, the body bobs.
  float st=sin(walk), co=sin(walk+3.14159);
  float legPhase=side>0.?st:co;
  p.y+=stride*(.07*leg*max(legPhase,0.)*(1.-clamp(h/HIP,0.,1.)*.6)+.012*(1.-leg)*abs(cos(walk)));
  p.z+=stride*.07*leg*legPhase*(1.-clamp(h/HIP,0.,1.)*.5);
  p.x+=stride*.016*sin(walk)*(torso+head*.7);
  vec2 shoulder=vec2(side*ARMX*.9,Y0+H*SHOULDER);
  float armSwing=-stride*.55*(side>0.?st:co)*arm;
  vec2 q=p.yz-vec2(shoulder.y,0.);
  q=turn(armSwing)*q;
  p.yz=q+vec2(shoulder.y,0.);
  p.x+=side*arm*(.008+.02*stride*abs(st)+.012*breathe);
  // Weightless: arms drift up and out from the shoulder, legs trail from the hip, knees a little bent.
  float lift=air.x*(side>0.?limbs.y:limbs.x), trail=air.x*(side>0.?limbs.w:limbs.z);
  vec2 joint=p.xy-shoulder;
  joint=turn(side*lift*.62*arm)*joint;
  p.xy=joint+shoulder;
  p.yz=turn(-lift*.22*arm)*(p.yz-vec2(shoulder.y,0.))+vec2(shoulder.y,0.);
  float hipY=Y0+H*HIP, low=clamp((HIP-h)/HIP,0.,1.);
  p.yz=turn((trail*.5+air.x*.16*low)*leg)*(p.yz-vec2(hipY,0.))+vec2(hipY,0.);
  p.x+=air.x*side*leg*low*(.018+.012*trail);
  // Head: look left and right and nod, turning about the neck.
  vec2 neck=vec2(0.,Y0+H*NECK);
  float look=gait.z*.38*head, nod=gait.w*.2*head;
  vec2 hz=turn(look)*p.xz; n.xz=turn(look*head)*n.xz;
  p.xz=mix(p.xz,hz,step(.0001,head));
  vec2 ny=turn(nod)*(p.yz-vec2(neck.y,.03))+vec2(neck.y,.03);
  p.yz=mix(p.yz,ny,step(.0001,head));
  // Landing squash: everything flattens toward the feet and bulges.
  p.y=Y0+(p.y-Y0)*(1.-.14*squash);
  p.xz*=1.+.07*squash;
  p.xy=turn(stride*.025*sin(walk))*p.xy;
  p.yz=turn(air.z)*p.yz; n.yz=turn(air.z)*n.yz;
  p.xz=turn(pose.x)*p.xz; n.xz=turn(pose.x)*n.xz;
  p.xy=turn(pose.y)*p.xy; n.xy=turn(pose.y)*n.xy;
  p.y+=pose.z;
  p.x+=air.y;
  texCoord=uv;
  direction=n;
  gl_Position=vec4(p.xy*(1.+.13*p.z)*scale,-p.z,1.);
}`;

const fragment=`#version 300 es
precision mediump float;
in vec2 texCoord;
in vec3 direction;
uniform sampler2D albedo;
out vec4 pixel;
void main(){
  vec3 n=normalize(direction), key=normalize(vec3(-.43,.61,.67));
  float light=max(dot(n,key),0.);
  float rim=pow(1.-max(n.z,0.),3.);
  vec3 base=texture(albedo,texCoord).rgb;
  pixel=vec4(base*(.77+.26*light)+base*vec3(.03,.05,.08)*rim,1.);
}`;

// Reads the GLB: its model, mesh data and colour map.
function unpack(file){
  const header=new DataView(file);
  if(header.getUint32(0,true)!==0x46546c67||header.getUint32(4,true)!==2||
    header.getUint32(8,true)!==file.byteLength||header.getUint32(16,true)!==0x4e4f534a) throw Error('Invalid astronaut GLB');
  const length=header.getUint32(12,true), chunkStart=20+length;
  if(header.getUint32(chunkStart+4,true)!==0x004e4942)throw Error('Astronaut GLB is missing its mesh data');
  const model=JSON.parse(new TextDecoder().decode(new Uint8Array(file,20,length)));
  const start=chunkStart+8;
  const slice=id=>{
    const view=model.bufferViews[id];
    return new Uint8Array(file,start+(view.byteOffset||0),view.byteLength);
  };
  const mesh=model.meshes[0].primitives[0];
  const image=model.images[model.textures[model.materials[mesh.material].pbrMetallicRoughness.baseColorTexture.index].source];
  return {
    model,attribute:key=>{
      const accessor=model.accessors[key];
      return {data:slice(accessor.bufferView),accessor,stride:model.bufferViews[accessor.bufferView].byteStride||0};
    },mesh,
    texture:new Blob([slice(image.bufferView)],{type:image.mimeType}),
  };
}

function programFor(gl,bounds){
  const program=gl.createProgram();
  for(const [type,source] of [[gl.VERTEX_SHADER,vertex(...bounds)],[gl.FRAGMENT_SHADER,fragment]]){
    const shader=gl.createShader(type);
    gl.shaderSource(shader,source);
    gl.compileShader(shader);
    if(!gl.getShaderParameter(shader,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(shader));
    gl.attachShader(program,shader);
    gl.deleteShader(shader);
  }
  gl.linkProgram(program);
  if(!gl.getProgramParameter(program,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(program));
  return program;
}

let asset;
// Resolves to paint(pose, motion), or to null without WebGL.
export async function astronautRenderer(canvas){
  const gl=canvas.getContext('webgl2',{alpha:true,antialias:true,powerPreference:'low-power'});
  if(!gl)return null;
  asset??=fetch(new URL('assets/takama-v4-astronaut.glb',import.meta.url))
    .then(response=>{if(!response.ok)throw Error('Astronaut model unavailable');return response.arrayBuffer()})
    .then(unpack);
  const {attribute,mesh,texture,model}=await asset;
  const bitmap=await createImageBitmap(texture);
  if(gl.isContextLost()){bitmap.close();return null}
  const bounds=model.accessors[mesh.attributes.POSITION];
  const program=programFor(gl,[bounds.min[1],bounds.max[1]]);
  gl.useProgram(program);
  for(const [id,name,size] of [[0,'POSITION',3],[1,'NORMAL',3],[2,'TEXCOORD_0',2]]){
    const {data,accessor,stride}=attribute(mesh.attributes[name]);
    gl.bindBuffer(gl.ARRAY_BUFFER,gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER,data,gl.STATIC_DRAW);
    gl.enableVertexAttribArray(id);
    gl.vertexAttribPointer(id,size,accessor.componentType,false,stride,accessor.byteOffset||0);
  }
  const {data,accessor}=attribute(mesh.indices);
  gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,gl.createBuffer());
  gl.bufferData(gl.ELEMENT_ARRAY_BUFFER,data,gl.STATIC_DRAW);
  gl.activeTexture(gl.TEXTURE0);
  gl.bindTexture(gl.TEXTURE_2D,gl.createTexture());
  gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,bitmap);
  bitmap.close();
  gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR_MIPMAP_LINEAR);
  gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MAG_FILTER,gl.LINEAR);
  gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_S,gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE);
  gl.generateMipmap(gl.TEXTURE_2D);
  gl.uniform1i(gl.getUniformLocation(program,'albedo'),0);
  gl.enable(gl.DEPTH_TEST);
  const scale=gl.getUniformLocation(program,'scale'), pose=gl.getUniformLocation(program,'pose');
  const gait=gl.getUniformLocation(program,'gait'), body=gl.getUniformLocation(program,'body');
  const limbs=gl.getUniformLocation(program,'limbs'), air=gl.getUniformLocation(program,'air');
  return (angles,{walk,stride,look,nod,crouch,squash,breathe,shift,fl})=>{
    const {width,height}=canvas, span=Math.min(width,height)*.99;
    gl.viewport(0,0,width,height);
    gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
    gl.uniform2f(scale,2*span/width,2*span/height);
    gl.uniform3fv(pose,angles);
    gl.uniform4f(gait,walk,stride,-look,nod);   // a positive look is to the viewer's right
    gl.uniform4fv(limbs,fl.limbs);
    gl.uniform3f(air,fl.on,fl.on*.09*fl.x,fl.on*.2*fl.pitch);
    gl.uniform4f(body,crouch,squash,breathe,shift);
    gl.drawElements(gl.TRIANGLES,accessor.count,accessor.componentType,accessor.byteOffset||0);
  };
}
