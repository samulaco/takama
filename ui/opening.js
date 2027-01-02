// Says whether the page is opening for the first time today, and remembers the day.
const KEY='takama.opened'

// True the first time it is asked on a day. `store` is localStorage or anything like it; one that fails counts as a first time.
export function firstToday(store,now=new Date()){
  const day=now.toDateString()
  try{
    if(store.getItem(KEY)===day)return false
    store.setItem(KEY,day)
  }catch{}
  return true
}
