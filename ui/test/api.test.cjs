// Tests of ui/api.js: the owner's token and the requests host() makes, over a made-up window and fetch.
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const api = require("../api.js");

// -- the token ------------------------------------------------------------------------------------

function fakeWin(overrides) {
  const store = {};
  const historyCalls = [];
  return Object.assign({
    location: Object.assign({hash: "", search: "", protocol: "https:", pathname: "/", href: "https://x/"}, overrides && overrides.location),
    sessionStorage: {
      getItem: (k) => (Object.prototype.hasOwnProperty.call(store, k) ? store[k] : null),
      setItem: (k, v) => { store[k] = String(v); },
      removeItem: (k) => { delete store[k]; }
    },
    history: {replaceState: (...args) => historyCalls.push(args)},
    _historyCalls: historyCalls
  }, overrides);
}

test("readToken: reads k from the fragment, stashes it, and strips the fragment", () => {
  const win = fakeWin({location: {hash: "#k=abc123", search: "", protocol: "https:", pathname: "/", href: "https://x/#k=abc123"}});
  const token = api.readToken(win);
  assert.equal(token, "abc123");
  assert.equal(win.sessionStorage.getItem("takama.k"), "abc123");
  assert.equal(win._historyCalls.length, 1);
  assert.equal(win._historyCalls[0][2].includes("k=abc123"), false);
});

test("readToken: falls back to sessionStorage when there is no fragment", () => {
  const win = fakeWin();
  win.sessionStorage.setItem("takama.k", "stashed");
  assert.equal(api.readToken(win), "stashed");
});

// -- requests -------------------------------------------------------------------------------------

function fakeFetch(handler) {
  return (url, opts) => Promise.resolve(handler(url, opts));
}
function jsonResponse(status, body) {
  return {status: status, ok: status >= 200 && status < 300, json: () => Promise.resolve(body)};
}

test("host: sends the bearer token on every call", async () => {
  let seenHeaders = null;
  const fetchImpl = fakeFetch((url, opts) => { seenHeaders = opts.headers; return jsonResponse(200, {ok: true}); });
  const source = api.host({token: "tkn", fetch: fetchImpl, win: {}});
  await source.state();
  assert.equal(seenHeaders.Authorization, "Bearer tkn");
});

// A host that names its answers: 200 with the answer and its name, or 304 when the page names the one it has.
function namingHost(answers) {
  const seen = [];
  const fetchImpl = fakeFetch((url, opts) => {
    const answer = answers[url](), tag = '"' + JSON.stringify(answer).length + "-" + (answer.rev || 0) + '"';
    seen.push({url: url, has: opts.headers["If-None-Match"], method: opts.method});
    if (opts.headers["If-None-Match"] === tag) return {status: 304, ok: false, headers: {get: () => tag}};
    return {status: 200, ok: true, headers: {get: (name) => (name === "ETag" ? tag : null)},
      text: () => Promise.resolve(JSON.stringify(answer)), json: () => Promise.resolve(answer)};
  });
  return {seen: seen, fetchImpl: fetchImpl};
}

test("host: a repeated read names the answer it has, and an unchanged one is read from what was kept", async () => {
  let rev = 1;
  const {seen, fetchImpl} = namingHost({"/api/owner/state": () => ({rev: rev, agents: [{id: "a"}]})});
  const source = api.host({token: "tkn", fetch: fetchImpl, win: {}});
  const first = await source.state();
  const second = await source.state();
  assert.deepEqual(seen.map((s) => s.has), ['"-"', '"31-1"']);
  assert.deepEqual(second, first);
  assert.notEqual(second, first);
  assert.notEqual(second.agents, first.agents);
  rev = 2;
  const third = await source.state();
  assert.equal(third.rev, 2);
  await source.state();
  assert.deepEqual(seen.map((s) => s.has), ['"-"', '"31-1"', '"31-1"', '"31-2"']);
});

test("host: a host that names nothing is read as before", async () => {
  const seenHeaders = [];
  const fetchImpl = fakeFetch((url, opts) => { seenHeaders.push(opts.headers["If-None-Match"]); return jsonResponse(200, {agents: []}); });
  const source = api.host({token: "tkn", fetch: fetchImpl, win: {}});
  assert.deepEqual(await source.state(), {agents: []});
  assert.deepEqual(await source.state(), {agents: []});
  assert.deepEqual(seenHeaders, ['"-"', '"-"']);
});

test("host: only the reads the page repeats name an answer", async () => {
  const seen = [];
  const fetchImpl = fakeFetch((url, opts) => { seen.push([url, "If-None-Match" in opts.headers]); return jsonResponse(200, {state: {}}); });
  const source = api.host({token: "tkn", fetch: fetchImpl, win: {}});
  await source.state(); await source.group(null, true); await source.wall("w", 400); await source.thread("t1");
  await source.thread("t1", "evt_9"); await source.space("w"); await source.picture("a.png"); await source.seen("t1", 3);
  assert.deepEqual(seen.map((s) => s[1]), [true, true, true, true, false, false, false, false]);
});

test("host: 'the same' with nothing kept is an error, and a dozen answers are kept at most", async () => {
  const none = api.host({token: "tkn", fetch: fakeFetch(() => ({status: 304, ok: false, json: () => Promise.reject(Error("no body"))})), win: {}});
  await assert.rejects(() => none.state(), (err) => err.status === 304);
  const answers = {};
  for (let i = 0; i < 14; i++) answers["/api/owner/thread/t" + i] = () => ({rev: i});
  const {seen, fetchImpl} = namingHost(answers);
  const source = api.host({token: "tkn", fetch: fetchImpl, win: {}});
  for (let i = 0; i < 14; i++) await source.thread("t" + i);
  await source.thread("t13"); await source.thread("t0"); await source.thread("t5");
  assert.deepEqual(seen.slice(-3).map((s) => s.has !== '"-"'), [true, false, true]);
});

test("host: a 401 becomes the 'open from the link' error", async () => {
  const fetchImpl = fakeFetch(() => jsonResponse(401, {}));
  const source = api.host({token: "tkn", fetch: fetchImpl, win: {}});
  await assert.rejects(() => source.state(), (err) => err.status === 401 && /link the host printed/.test(err.message));
});

test("host: a non-ok response surfaces the server's error sentence", async () => {
  const fetchImpl = fakeFetch(() => jsonResponse(409, {error: "Already answered."}));
  const source = api.host({token: "tkn", fetch: fetchImpl, win: {}});
  await assert.rejects(() => source.decide("e1", 0), (err) => err.status === 409 && err.message === "Already answered.");
});

test("host: post-style actions send a JSON body with Content-Type", async () => {
  let seen = null;
  const fetchImpl = fakeFetch((url, opts) => { seen = {url, opts}; return jsonResponse(200, {result: {}, state: {}}); });
  const source = api.host({token: "tkn", fetch: fetchImpl, win: {}});
  await source.decide("evt_dec", 1);
  assert.equal(seen.url, "/api/owner/decide");
  assert.equal(seen.opts.method, "POST");
  assert.equal(seen.opts.headers["Content-Type"], "application/json");
  assert.deepEqual(JSON.parse(seen.opts.body), {entry: "evt_dec", option: 1});
});

// -- starting Main, opening projects --------------------------------------------------------------

test("host: projects calls GET /api/owner/projects", async () => {
  let seenUrl = null;
  const fetchImpl = fakeFetch((url) => { seenUrl = url; return jsonResponse(200, {projects: []}); });
  const source = api.host({token: "tkn", fetch: fetchImpl, win: {}});
  const res = await source.projects();
  assert.equal(seenUrl, "/api/owner/projects");
  assert.deepEqual(res, {projects: []});
});

test("host: addWorld posts {folder} to /api/owner/worlds", async () => {
  let seen = null;
  const fetchImpl = fakeFetch((url, opts) => { seen = {url, opts}; return jsonResponse(200, {result: {}, state: {}}); });
  const source = api.host({token: "tkn", fetch: fetchImpl, win: {}});
  await source.addWorld("Projects/Portfolio");
  assert.equal(seen.url, "/api/owner/worlds");
  assert.equal(seen.opts.method, "POST");
  assert.deepEqual(JSON.parse(seen.opts.body), {folder: "Projects/Portfolio"});
});

test("host: startMain posts provider and only includes model when given", async () => {
  let seen = null;
  const fetchImpl = fakeFetch((url, opts) => { seen = {url, opts}; return jsonResponse(200, {result: {}, state: {}}); });
  const source = api.host({token: "tkn", fetch: fetchImpl, win: {}});

  await source.startMain("claude", "opus");
  assert.equal(seen.url, "/api/owner/main");
  assert.deepEqual(JSON.parse(seen.opts.body), {provider: "claude", model: "opus"});

  await source.startMain("codex");
  assert.deepEqual(JSON.parse(seen.opts.body), {provider: "codex"});
});

// -- closing TAKAMA -------------------------------------------------------------------------------

test("host: close posts {stop_sessions} to /api/owner/close", async () => {
  let seen = null;
  const fetchImpl = fakeFetch((url, opts) => { seen = {url, opts}; return jsonResponse(200, {result: {}, state: {}}); });
  const source = api.host({token: "tkn", fetch: fetchImpl, win: {}});
  await source.close(true);
  assert.equal(seen.url, "/api/owner/close");
  assert.deepEqual(JSON.parse(seen.opts.body), {stop_sessions: true});
});

// -- launches and stopping ------------------------------------------------------------------------

test("host: launch approve/change/decline and stop post to their endpoints", async () => {
  const seen = [];
  const fetchImpl = fakeFetch((url, opts) => { seen.push([url, JSON.parse(opts.body)]); return jsonResponse(200, {result: {}, state: {}}); });
  const source = api.host({token: "tkn", fetch: fetchImpl, win: {}});
  await source.launchApprove("lnc_1", 2);
  await source.launchChange("lnc_1", 2, {grant: []});
  await source.launchDecline("lnc_1", 3);
  await source.stopAgent("agt_x");
  assert.deepEqual(seen, [
    ["/api/owner/launch_approve", {request: "lnc_1", revision: 2}],
    ["/api/owner/launch_change", {request: "lnc_1", revision: 2, changes: {grant: []}}],
    ["/api/owner/launch_decline", {request: "lnc_1", revision: 3}],
    ["/api/owner/stop", {agent: "agt_x"}]
  ]);
});

// -- decisions and reports ------------------------------------------------------------------------

test("host: decide sends reason only when Robin gave one", async () => {
  const bodies = [];
  const fetchImpl = fakeFetch((url, opts) => { bodies.push(JSON.parse(opts.body)); return jsonResponse(200, {result: {}, state: {}}); });
  const source = api.host({token: "tkn", fetch: fetchImpl, win: {}});
  await source.decide("evt_dec", 0, "the calmer one");
  await source.decide("evt_dec", 1, "   ");
  await source.decide("evt_dec", 2);
  assert.deepEqual(bodies, [{entry: "evt_dec", option: 0, reason: "the calmer one"}, {entry: "evt_dec", option: 1}, {entry: "evt_dec", option: 2}]);
});

test("host: opening a report marks it and its maker's earlier ones read", async () => {
  const calls = [];
  const fetchImpl = fakeFetch((url, opts) => {
    calls.push([url.replace(/^.*\/api/, "/api"), JSON.parse(opts.body)]);
    return jsonResponse(200, {result: {entry: "e1", status: "read"}, state: {}});
  });
  const res = await api.host({token: "tok", fetch: fetchImpl, win: {}}).reportRead("e1");
  assert.equal(res.result.status, "read");
  assert.deepEqual(calls, [["/api/owner/report_read", {entry: "e1", earlier: true}]]);
});

// -- comments on a file ---------------------------------------------------------------------------

test("host: reading the comments on a file sends its text only when it is short", async () => {
  const seen = [];
  const source = api.host({token: "t", win: {}, fetch: async (url, opts) => {
    seen.push([url.replace(/^.*\/api\/owner\//, ""), JSON.parse(opts.body)]);
    return {ok: true, status: 200, json: async () => ({result: {}})};
  }});
  await source.annotations("A/b.md", "short text");
  await source.annotations("A/b.md", "x".repeat(20001));
  await source.annotations("A/b.png");
  assert.deepEqual(seen, [
    ["annotations", {path: "A/b.md", text: "short text"}],
    ["annotations", {path: "A/b.md"}],
    ["annotations", {path: "A/b.png"}]
  ]);
});

test("host: reveal posts the path", async () => {
  let seen = null;
  const host = api.host({token: "t", win: {}, fetch: async (url, opts) => { seen = [url, JSON.parse(opts.body)]; return jsonResponse(200, {result: {}}); }});
  await host.reveal("Projects/a b/c.png");
  assert.deepEqual(seen, ["/api/owner/reveal", {path: "Projects/a b/c.png"}]);
});

test("host: launch_change goes to the owner route with the body the host reads", async () => {
  const seen = [];
  const fetchImpl = (url, opts) => { seen.push({url, body: JSON.parse(opts.body)});
    return Promise.resolve({status: 200, ok: true, json: () => Promise.resolve({result: {}, state: {}})}); };
  const source = api.host({token: "owner-tkn", fetch: fetchImpl, win: {}});
  await source.launchChange("lnc_1", 1, {koma: true});
  assert.match(seen[0].url, /\/api\/owner\/launch_change$/);
  assert.deepEqual(seen[0].body, {request: "lnc_1", revision: 1, changes: {koma: true}});
});

test("host: pausing and resuming a worker go to the owner routes with the bodies the host reads", async () => {
  const seen = [];
  const fetchImpl = (url, opts) => { seen.push({url, body: JSON.parse(opts.body)});
    return Promise.resolve({status: 200, ok: true, json: () => Promise.resolve({result: {}, state: {}})}); };
  const source = api.host({token: "owner-tkn", fetch: fetchImpl, win: {}});
  await source.workerPause("agt_w"); await source.workerResume("agt_w");
  assert.deepEqual(seen.map((s) => s.url.replace(/^.*\/api\/owner\//, "")),
    ["worker_pause", "worker_resume"]);
  assert.deepEqual(seen[0].body, {agent: "agt_w"});
});
