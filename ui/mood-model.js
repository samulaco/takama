// A project's mood, checked before the page wears it: sky colours, light and letters.
const hex=c=>/^#[0-9a-f]{6}$/i.test(c)?c:''
// What the page wears for a mood. Colors are checked again here; the rest are fixed words.
export function dress(mood){
  const sky=(mood?.sky||[]).slice(0,3).map(hex).filter(Boolean)
  return {colors:sky.length?[sky[0],sky[1]||sky[0],sky[2]||sky[1]||sky[0]]:null,
    light:['above','left','right','around'].includes(mood?.light)?mood.light:'below',
    voice:['serif','rounded','mono'].includes(mood?.voice)?mood.voice:'sans'}
}
