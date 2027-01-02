// An agent's real terminal, viewed in the browser. The host owns it; this page only shows it.
// Output comes by long reads from an absolute offset, and input goes in order while this view holds the lease.
// Keep the owner's token in sessionStorage and the Authorization header, never in a URL.
(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  // Inside a window of TAKAMA (terminals.js), which sends open and detach.
  var asked = new URLSearchParams(location.search), embedded = asked.get("embed") === "1" && window.parent !== window;
  if (embedded) document.documentElement.classList.add("embed");
  // solo: no agent tabs
  if (embedded && asked.get("solo") === "1") document.documentElement.classList.add("solo");
  function tellParent(msg) {
    if (embedded) { try { window.parent.postMessage(msg, location.origin); } catch (e) {} }
  }

  // -- token and viewer id ------------------------------------------------------------------------
  var token = null;
  try {
    var m = /(?:^#|&)k=([^&]+)/.exec(location.hash || "");
    if (m) { sessionStorage.setItem("takama.k", decodeURIComponent(m[1])); history.replaceState(null, "", location.pathname + location.search); }
    token = sessionStorage.getItem("takama.k");
  } catch (e) {}
  var viewer;
  try {
    viewer = sessionStorage.getItem("takama.termViewer");
    if (!viewer) {
      viewer = "v" + Math.random().toString(36).slice(2, 12) + Date.now().toString(36);
      sessionStorage.setItem("takama.termViewer", viewer);
    }
  } catch (e) { viewer = "v" + Math.random().toString(36).slice(2, 12); }

  function api(method, path, body, opts) {
    var init = {method: method, headers: {"Authorization": "Bearer " + token}, cache: "no-store"};
    if (body !== undefined) { init.headers["Content-Type"] = "application/json"; init.body = JSON.stringify(body); }
    if (opts && opts.keepalive) init.keepalive = true;
    return fetch(path, init).then(function (res) {
      return res.json().catch(function () { return {}; }).then(function (data) {
        if (!res.ok) { var err = new Error(data.error || ("HTTP " + res.status)); err.status = res.status; throw err; }
        return data;
      });
    });
  }

  // -- bytes and base64 ---------------------------------------------------------------------------
  var encoder = new TextEncoder();
  function b64FromText(text) {
    var bytes = encoder.encode(text), bin = "";
    for (var i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
    return btoa(bin);
  }
  function bytesFromB64(b64) {
    var bin = atob(b64), out = new Uint8Array(bin.length);
    for (var i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
    return out;
  }

  // -- agents and their state ---------------------------------------------------------------------
  // `current` is the open view: {agent, term, fit, offset, epoch, seq, queue, sending, ended, lostLease}.
  var state = null, current = null;

  function conn(text) { $("conn").textContent = text || ""; }

  function loadState() {
    if (!token) { conn("Open TAKAMA from the link the host printed."); return Promise.resolve(); }
    return api("GET", "/api/owner/state").then(function (s) { state = s; conn(""); renderTabs(); renderStrip(); },
      function (err) { conn(err.status === 401 ? "Open TAKAMA from the link the host printed." : "TAKAMA host not reachable, retrying."); });
  }

  function agentById(id) { return state && (state.agents || []).find(function (a) { return a.id === id; }); }

  function renderTabs() {
    var nav = $("tabs");
    var agents = (state.agents || []).filter(function (a) { return a.session; });
    var html = agents.map(function (a) {
      var off = a.state === "resting" || a.state === "stopped" || a.state === "failed";
      return '<button type="button" class="tab" data-agent="' + esc(a.id) + '"' + (current && current.agent === a.id ? ' aria-current="true"' : "") +
        (off ? " disabled" : "") + '><span class="dot ' + esc(a.state) + '"></span>' + esc(a.name) +
        ' <span style="opacity:.6">· ' + esc(a.provider) + (a.model ? " " + esc(a.model) : "") + "</span></button>";
    }).join("") || '<span class="tbar-note">No agent has a session yet. Start Main first.</span>';
    if (nav.dataset.html !== html) { nav.innerHTML = html; nav.dataset.html = html; }
  }

  // Keep the same words as terminals.js.
  var STATE_WORDS = {running: "Working", idle: "Ready", attached: "Terminal open", held: "On hold", resting: "Asleep", stopped: "Asleep",
    failed: "Failed", retired: "Closed"};

  function isPaused(a) { return !!a && a.state === "held" && (a.hold === "robin" || a.hold === "pm"); }

  function renderStrip() {
    var strip = $("strip");
    if (!current) { strip.hidden = true; return; }
    var a = agentById(current.agent);
    strip.hidden = false;
    tellParent({type: "takama-term", agent: current.agent, name: a ? a.name : current.agent, ended: !!current.ended});
    $("strip-name").textContent = a ? a.name : current.agent;
    $("strip-state").textContent = isPaused(a) ? "Paused" : a && a.asks ? "Waits for your choice" : a ? STATE_WORDS[a.state] || a.state : "";
    var msg = "";
    if (a && a.state === "attached" && a.provider === "claude") msg = "New messages wait until its current turn ends (Claude limit while a terminal is open).";
    if (a && a.state === "held") msg = isPaused(a) ? "Paused. Resume it in its conversation." : "On hold. Release it in Waiting for you.";
    if (current.ended) msg = "This terminal has ended. Pick the agent again to reopen it.";
    $("strip-msg").textContent = msg;
    $("takeover").hidden = !current.lostLease;
  }

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c];
    });
  }

  // -- open, read and type ------------------------------------------------------------------------
  // Opens a terminal. Output is shown as text only: no links open and nothing reaches the clipboard by itself.
  function open(agentId) {
    if (current && current.agent === agentId && !current.ended) return;
    closeView(false);
    $("empty").hidden = true;
    var view = {agent: agentId, offset: 0, epoch: null, seq: 0, queue: [], sending: false, ended: false, lostLease: false};
    current = view;
    renderTabs(); renderStrip();
    api("POST", "/api/owner/term/open", {agent: agentId, viewer: viewer}).then(function (res) {
      if (current !== view) return;
      var term = new window.Terminal({cursorBlink: true, convertEol: false, scrollback: 5000, fontSize: 13,
        fontFamily: 'ui-monospace, "SF Mono", Menlo, monospace', theme: {background: "#111214"}});
      var fit = new window.FitAddon.FitAddon();
      term.loadAddon(fit);
      term.open($("screen"));
      view.term = term; view.fit = fit; view.epoch = res.epoch; view.offset = res.start;
      term.onData(function (d) { send(view, d); });
      fitAndResize(view);
      term.focus();
      readLoop(view);
    }, function (err) {
      if (current !== view) return;
      view.ended = true;
      $("empty").hidden = false;
      $("empty").textContent = "Could not open this terminal: " + err.message;
      renderStrip();
    });
  }

  // Reads on from the last offset; a resync resets the screen. Ends when the terminal does.
  function readLoop(view) {
    if (current !== view || view.ended) return;
    var q = "?from=" + view.offset + "&wait=20" + (view.epoch ? "&epoch=" + view.epoch : "");
    api("GET", "/api/owner/term/" + encodeURIComponent(view.agent) + "/read" + q).then(function (r) {
      if (current !== view) return;
      if (r.resync) { view.term.reset(); showResync(); }
      if (r.data) view.term.write(bytesFromB64(r.data));
      view.offset = r.end; view.epoch = r.epoch;
      view.lostLease = r.lease !== viewer;
      if (r.exit) view.ended = true;
      renderStrip();
      if (!r.exit) readLoop(view);
    }, function (err) {
      if (current !== view) return;
      if (err.status === 409) { view.ended = true; renderStrip(); return; }
      conn("Reconnecting…");
      setTimeout(function () { readLoop(view); }, 1500);
    });
  }

  function showResync() {
    var tag = document.createElement("span");
    tag.className = "resync"; tag.textContent = "Screen resynced";
    $("screen").appendChild(tag);
    setTimeout(function () { tag.remove(); }, 2500);
  }

  // Sends input one request at a time. A failed one is retried with the same number, so it is typed at most once.
  function send(view, data) {
    view.queue.push(data);
    pumpInput(view);
  }
  function pumpInput(view) {
    if (view.sending || !view.queue.length || view.ended) return;
    view.sending = true;
    var data = view.queue[0], seq = view.seq + 1;
    api("POST", "/api/owner/term/" + encodeURIComponent(view.agent) + "/input", {viewer: viewer, seq: seq, data: b64FromText(data)})
      .then(function () {
        view.seq = seq; view.queue.shift(); view.sending = false; pumpInput(view);
      }, function (err) {
        view.sending = false;
        if (err.status === 409) { view.lostLease = true; view.queue = []; renderStrip(); return; }
        setTimeout(function () { pumpInput(view); }, 800);
      });
  }

  var resizeTimer = null;
  function fitAndResize(view) {
    if (!view || !view.fit) return;
    try { view.fit.fit(); } catch (e) { return; }
    var cols = Math.max(20, Math.min(400, view.term.cols)), rows = Math.max(5, Math.min(200, view.term.rows));
    api("POST", "/api/owner/term/" + encodeURIComponent(view.agent) + "/resize", {viewer: viewer, cols: cols, rows: rows}).catch(function () {});
  }
  window.addEventListener("resize", function () {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(function () { fitAndResize(current); }, 150);
  });

  function closeView(tellHost) {
    var view = current;
    if (!view) return;
    current = null;
    if (tellHost && !view.ended) api("POST", "/api/owner/term/" + encodeURIComponent(view.agent) + "/detach", {viewer: viewer}).catch(function () {});
    if (view.term) view.term.dispose();
  }

  // -- buttons and messages -----------------------------------------------------------------------
  $("tabs").addEventListener("click", function (ev) {
    var btn = ev.target.closest("[data-agent]");
    if (!btn || btn.disabled) return;
    if (current && current.agent !== btn.dataset.agent) closeView(true);
    open(btn.dataset.agent);
  });
  function detachHere() {
    closeView(true);
    $("empty").hidden = false;
    $("empty").textContent = "Detached. The agent keeps running. Pick it again to reconnect.";
    renderTabs(); renderStrip();
  }
  $("detach").addEventListener("click", detachHere);
  if (embedded) {
    window.addEventListener("message", function (ev) {
      if (ev.origin !== location.origin || ev.source !== window.parent || !ev.data) return;
      if (ev.data.type === "takama-open" && typeof ev.data.agent === "string") {
        if (current && current.agent !== ev.data.agent) closeView(true);
        loadState().then(function () { if (agentById(ev.data.agent)) open(ev.data.agent); });
      } else if (ev.data.type === "takama-detach") {
        if (current) detachHere();
      }
    });
  }
  $("takeover").addEventListener("click", function () {
    var view = current;
    if (!view) return;
    api("POST", "/api/owner/term/" + encodeURIComponent(view.agent) + "/takeover", {viewer: viewer}).then(function () {
      view.seq = 0; view.lostLease = false; renderStrip(); view.term && view.term.focus();
    });
  });
  $("stop").addEventListener("click", function () {
    var view = current;
    if (!view) return;
    var a = agentById(view.agent);
    if (!window.confirm("Stop " + (a ? a.name : "this agent") + "? Its session ends; TAKAMA will not wake it again until it is started.")) return;
    api("POST", "/api/owner/stop", {agent: view.agent}).then(function (res) {
      state = res.state; view.ended = true; renderTabs(); renderStrip();
    }, function (err) { conn("Stop failed: " + err.message); });
  });
  // leaving detaches this view; the agent keeps running
  window.addEventListener("pagehide", function () {
    if (current && !current.ended) {
      api("POST", "/api/owner/term/" + encodeURIComponent(current.agent) + "/detach", {viewer: viewer}, {keepalive: true}).catch(function () {});
    }
  });

  loadState().then(function () {
    var want = asked.get("agent");
    if (want && agentById(want)) open(want);
  });
  setInterval(function () { if (!document.hidden) loadState(); }, 3000);
}());
