// What changed between two versions of a writing, word by word.
const LIMIT=6e6   // cells in the comparison table

// Steps from `a` to `b` by longest common subsequence, or null past LIMIT.
function compare(a,b){
  let start=0, end=0
  while(start<a.length&&start<b.length&&a[start]===b[start]) start++
  while(end<a.length-start&&end<b.length-start&&a[a.length-1-end]===b[b.length-1-end]) end++
  const x=a.slice(start,a.length-end), y=b.slice(start,b.length-end)
  if(x.length*y.length>LIMIT) return null
  const wide=y.length+1, best=new Uint32Array((x.length+1)*wide)
  for(let i=x.length-1;i>=0;i--) for(let j=y.length-1;j>=0;j--)
    best[i*wide+j]=x[i]===y[j]?best[(i+1)*wide+j+1]+1:Math.max(best[(i+1)*wide+j],best[i*wide+j+1])
  const out=a.slice(0,start).map(t=>[' ',t])
  let i=0, j=0
  while(i<x.length||j<y.length){
    if(i<x.length&&j<y.length&&x[i]===y[j]){out.push([' ',x[i++]]);j++}
    else if(j>=y.length||(i<x.length&&best[(i+1)*wide+j]>=best[i*wide+j+1])) out.push(['-',x[i++]])
    else out.push(['+',y[j++]])
  }
  return out.concat(a.slice(a.length-end).map(t=>[' ',t]))
}

// Runs of [sign, text]: ' ' kept, '-' taken out, '+' put in. Compares words, or lines when there are too many.
// A lone space between two changes belongs to the change, so a rewritten phrase reads as one.
export function redline(before,after){
  const words=text=>text.match(/\s+|\S+/g)||[], lines=text=>text.match(/[^\n]*\n|[^\n]+$/g)||[]
  const steps=compare(words(before),words(after))||compare(lines(before),lines(after))||[['-',before],['+',after]]
  const runs=[]
  let out='', put=''
  const settle=()=>{
    if(out) runs.push(['-',out])
    if(put) runs.push(['+',put])
    out=put=''
  }
  steps.forEach(([sign,text],i)=>{
    if(sign==='-') out+=text
    else if(sign==='+') put+=text
    else if((out||put)&&/^ +$/.test(text)&&steps[i+1]&&steps[i+1][0]!==' '){out+=text;put+=text}
    else{
      settle()
      if(runs.at(-1)?.[0]===' ') runs.at(-1)[1]+=text
      else runs.push([' ',text])
    }
  })
  settle()
  return runs
}
