// The bare moon, drawn once on a canvas. What stands on it is Hotaru's (hotaru.js).

// Repeatable random numbers from a seed.
function random(seed){
  return ()=>{
    seed=seed+0x6d2b79f5|0
    let t=Math.imul(seed^seed>>>15,seed|1)
    t=t+Math.imul(t^t>>>7,t|61)^t
    return ((t^t>>>14)>>>0)/4294967296
  }
}
export function landscape(canvas,seed=7){
  const scale=Math.min(2,devicePixelRatio||1)
  canvas.width=640*scale
  canvas.height=560*scale
  const c=canvas.getContext('2d')
  c.scale(scale,scale)
  const r=random(seed)
  const stone=l=>`hsl(225 9% ${l}%)`
  function poly(fill,...pts){
    c.beginPath()
    pts.forEach(([x,y])=>c.lineTo(x,y))
    c.closePath()
    c.fillStyle=fill
    c.fill()
  }
  function oval(x,y,a,b,fill){
    c.beginPath()
    c.ellipse(x,y,a,b,0,0,2*Math.PI)
    c.fillStyle=fill
    c.fill()
  }
  function block(x,y,a,h,l){
    const u=a*.49
    poly(stone(l*.6),[x-a,y],[x,y+u],[x,y+u+h],[x-a,y+h])
    poly(stone(l*.29),[x+a,y],[x,y+u],[x,y+u+h],[x+a,y+h])
    poly(stone(l),[x-a,y],[x,y-u],[x+a,y],[x,y+u])
    for(let k=0;k<14;k++){
      const d=(r()*2-1)*a
      c.fillStyle=r()<.75?'#090c184d':'#ffffff26'
      c.fillRect(x+d,y+Math.max(0,h-5)*r()+Math.abs(a-Math.abs(d))*.49,1+r()*3,r()*5)
    }
  }
  // tiers, outcrops and satellites
  for(let layer=3;layer>=0;layer--){
    const n=layer===3?3:layer===2?4:5
    for(let k=0;k<=2*n-2;k++)for(let i=0;i<n;i++){
      const j=k-i
      if(j<0||j>=n)continue
      const x=320+(i-j)*44,y=211+(k-n+1)*21.56+layer*49
      block(x,y+(layer?r()*17:0),44.3,51+r()*24,46+r()*33)
    }
  }
  for(let side of [-1,1])for(let j=0;j<18;j++){
    const d=65+r()*164
    block(320+side*d,350-d*.47+r()*76,7+r()*23,13+r()*30,40+r()*38)
  }
  for(let i=0;i<15;i++){
    const x=320+(i%2?1:-1)*(229+r()*71)
    block(x,172+r()*216,3+r()**3*19,5+r()*15,44+r()*34)
  }
  // the ground, its craters and rocks
  const light=c.createLinearGradient(135,116,485,320)
  light.addColorStop(0,'#fff4de')
  light.addColorStop(.59,'#b8b6b5')
  light.addColorStop(1,'#737688')
  poly(light,[100,211],[320,103],[540,211],[320,319])
  function point(){
    const a=r()-.5,b=r()-.5
    return [320+(a-b)*218,211+(a+b)*107]
  }
  for(let i=0;i<2900;i++){
    const [x,y]=point(),a=r()**5*8+.4
    oval(x,y,a,a*.48,r()<.65?'#37354319':'#fffbe638')
  }
  for(let i=0;i<32;i++){
    const [x,y]=point(),a=i<2?19+r()*9:2+r()*9
    oval(x,y,a,a*.48,'#fff8e77d')
    oval(x,y-2,a*.91,a*.44,'#777480')
    oval(x+2,y,a*.78,a*.34,'#aaa6a5')
  }
  for(let i=0;i<110;i++){
    const [x,y]=point()
    if(Math.abs(x-320)<76||y>234)continue
    const a=1+r()**4*13
    oval(x+a,y,a*1.7,a*.49,'#24223255')
    block(x,y-a*.85,a,a,75+r()*23)
  }
}
