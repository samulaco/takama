// Closes a Terminal window TAKAMA opened, once its command has ended, and Aki's tabs in the default browser.
// Usage: osascript -l JavaScript close_window.js <address> <tty>. An empty address leaves the browser alone.
// It closes only tabs at Aki's address, and a Terminal window only when nothing runs in it. A refusal changes nothing.
ObjC.import('AppKit')

function browser(url) {
  const app = $.NSWorkspace.sharedWorkspace.URLForApplicationToOpenURL($.NSURL.URLWithString(url))
  const name = app.isNil() ? '' : ObjC.unwrap(app.lastPathComponent).replace(/\.app$/, '')
  return name && Application(name).running() ? Application(name) : null
}

function closeTabs(app, url) {
  for (let left = 12; left > 0; left--) {
    let found = null
    for (const w of app.windows()) {
      let tabs = []
      try { tabs = w.tabs() } catch (e) { continue }
      found = tabs.find(t => String(t.url() || '').startsWith(url + '/'))
      if (found) break
    }
    if (!found) return
    found.close()
    delay(0.2)
  }
}

function run([url, tty]) {
  const terminal = tty && Application('Terminal').running() ? Application('Terminal') : null
  let id = null
  if (terminal) try {
    for (const w of terminal.windows()) {
      let tabs = []
      try { tabs = w.tabs() } catch (e) { continue }
      if (tabs.length === 1 && tabs[0].tty() === tty) id = w.id()
    }
  } catch (e) {}
  try {
    const app = url ? browser(url) : null
    if (app) closeTabs(app, url)
  } catch (e) {}
  for (let i = 0; id !== null && i < 40; i++) {
    delay(0.25)
    const w = terminal.windows.byId(id)
    if (!w.exists()) return
    if (w.tabs[0].processes().length) continue
    w.close()
    return
  }
}
