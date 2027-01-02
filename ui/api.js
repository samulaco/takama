// Every request the page makes to the host, and the owner's token. OWNER_API.md describes each route and its fields.
// `window.TAKAMA_SOURCE` in the browser, `module.exports` in node; tests pass in a fake window and fetch.
(function (root, factory) {
  var mod = factory();
  if (typeof module === "object" && module.exports) {
    module.exports = mod;
  } else {
    root.TAKAMA_SOURCE = mod;
  }
}(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  // -- the owner's token --------------------------------------------------------------------------

  // The token from the link's #k=, kept in sessionStorage and removed from the address, or the one kept before.
  function readToken(win) {
    var loc = win.location || {};
    var hash = String(loc.hash || "");
    var m = /(?:^#|[#&])k=([^&]*)/.exec(hash);
    if (m) {
      var token = decodeURIComponent(m[1]);
      try { win.sessionStorage.setItem("takama.k", token); } catch (err) {}
      try {
        var rest = hash.replace(/(?:^#|[#&])k=[^&]*/, "").replace(/^#&/, "#").replace(/^#$/, "");
        var url = (loc.pathname || "") + (loc.search || "") + rest;
        win.history.replaceState(null, "", url);
      } catch (err) {}
      return token || null;
    }
    try { return win.sessionStorage.getItem("takama.k") || null; } catch (err) { return null; }
  }

  // -- asking the host ----------------------------------------------------------------------------

  // The requests, with the token on each. `opts` is {token, fetch, win}.
  function host(opts) {
    opts = opts || {};
    var win = opts.win || (typeof window !== "undefined" ? window : {});
    var fetchImpl = opts.fetch || (typeof fetch !== "undefined" ? fetch : (win.fetch ? win.fetch.bind(win) : null));
    var token = opts.token;

    // The last answer of each read the page repeats, by path, with the host's name for it. A dozen at most, oldest out first.
    var kept = new Map();
    function keep(path, tag, text) {
      kept.delete(path);
      kept.set(path, {tag: tag, text: text});
      if (kept.size > 12) kept.delete(kept.keys().next().value);
    }

    // One request. `again`: a read the page repeats. It names the answer it has, and a host that says "the same" (304)
    // sends nothing more; the answer kept is read again, so every call gives an object of its own.
    function call(path, options) {
      options = options || {};
      var headers = options.headers ? Object.assign({}, options.headers) : {};
      if (token) headers.Authorization = "Bearer " + token;
      if (options.body) headers["Content-Type"] = "application/json";
      var last = options.again ? kept.get(path) : null;
      if (options.again) headers["If-None-Match"] = last ? last.tag : '"-"';
      return fetchImpl(path, {method: options.method || "GET", headers: headers, body: options.body}).then(function (res) {
        if (res.status === 401) {
          var authErr = new Error("Open TAKAMA from the link the host printed.");
          authErr.status = 401;
          throw authErr;
        }
        if (res.status === 304 && last) return JSON.parse(last.text);
        var tag = options.again && res.ok && res.headers && res.headers.get("ETag");
        if (tag) {
          return res.text().then(function (text) {
            var answer = JSON.parse(text);
            keep(path, tag, text);
            return answer;
          });
        }
        return res.json().catch(function () { return {}; }).then(function (body) {
          if (!res.ok) {
            var err = new Error((body && body.error) || ("Request failed (" + res.status + ")."));
            err.status = res.status;
            throw err;
          }
          return body;
        });
      });
    }

    function post(path, body) { return call(path, {method: "POST", body: JSON.stringify(body)}); }
    function again(path) { return call(path, {again: true}); }

    return {
      // -- the canvas and Explore -----------------------------------------------------------------
      state: function () { return again("/api/owner/state"); },
      space: function (world, since, board) {
        return call("/api/owner/space?world=" + encodeURIComponent(world) + (since == null ? "" : "&since=" + since)
          + (board ? "&board=" + encodeURIComponent(board) : ""));
      },
      explore: function (body) { return post("/api/owner/explore", body); },
      saveSpace: function (body) { return post("/api/owner/space", body); },
      // -- editing files --------------------------------------------------------------------------
      pdf: function (path) { return call("/api/owner/pdf?path=" + encodeURIComponent(path)); },
      pdfPage: function (path, page, width) { return call("/api/owner/pdf?path=" + encodeURIComponent(path) + "&page=" + page + "&width=" + width); },
      pdfWords: function (path, page, rect) {
        return call("/api/owner/pdf?path=" + encodeURIComponent(path) + "&page=" + page + "&rect=" + encodeURIComponent(JSON.stringify(rect)));
      },
      markPdf: function (path, hash, marks) { return post("/api/owner/pdf", {path: path, hash: hash, marks: marks}); },
      document: function (path) { return call("/api/owner/document?path=" + encodeURIComponent(path)); },
      saveDocument: function (path, hash, changes) { return post("/api/owner/document", {path: path, hash: hash, changes: changes}); },
      // `data` is base64.
      picture: function (path) { return call("/api/owner/picture?path=" + encodeURIComponent(path)); },
      savePicture: function (path, hash, data) { return post("/api/owner/picture", {path: path, hash: hash, data: data}); },
      revise: function (path, text, hash) { return post("/api/owner/revise", {path: path, text: text, hash: hash}); },
      // -- conversations and reports --------------------------------------------------------------
      thread: function (id, since) {
        var q = "/api/owner/thread/" + encodeURIComponent(id) + (since ? "?since=" + encodeURIComponent(since) : "");
        return since ? call(q) : again(q);
      },
      post: function (threadId, text, replyTo, attachments) {
        var body = {thread: threadId, text: text};
        if (replyTo) body.reply_to = replyTo;
        if (attachments && attachments.length) body.attachments = attachments;
        return post("/api/owner/post", body);
      },
      decide: function (entryId, option, reason) {
        var body = {entry: entryId, option: option};
        var why = String(reason || "").trim();
        if (why) body.reason = why;
        return post("/api/owner/decide", body);
      },
      reportRead: function (entryId) { return post("/api/owner/report_read", {entry: entryId, earlier: true}); },
      reportAnswer: function (entryId, text) { return post("/api/owner/report_answer", {entry: entryId, text: text}); },
      reportDismiss: function (entryId) { return post("/api/owner/report_dismiss", {entry: entryId}); },
      askPlans: function () { return again("/api/owner/plans"); },
      context: function (agentId) { return again("/api/owner/context?agent=" + encodeURIComponent(agentId)); },
      group: function (world, here) { return again("/api/owner/group?" + (world ? "world=" + encodeURIComponent(world) : here ? "here=1" : "")); },
      groupPost: function (body) { return post("/api/owner/group_post", body); },
      seen: function (threadId, seq, entry) { return post("/api/owner/seen", {thread: threadId, seq: seq, entry: entry}); },
      question: function (entryId, what, text) { return post("/api/owner/question", {entry: entryId, do: what, text: text}); },
      reveal: function (path) { return post("/api/owner/reveal", {path: path}); },
      changes: function (entryId, text) { return post("/api/owner/changes", {entry: entryId, text: text}); },
      release: function (agentId) { return post("/api/owner/release", {agent: agentId}); },

      // -- Main and projects ----------------------------------------------------------------------
      providers: function () { return call("/api/owner/providers"); },
      skills: function (agentId) { return call("/api/owner/skills?agent=" + encodeURIComponent(agentId)); },
      projects: function () { return call("/api/owner/projects"); },
      cleanup: function (world) { return call("/api/owner/cleanup?world=" + encodeURIComponent(world)); },
      addWorld: function (folder) { return post("/api/owner/worlds", {folder: folder}); },
      createProject: function (name, about, template, lead) {
        var body = {name: name};
        if (about) body.about = about;
        if (template) body.template = template;
        if (lead) body.lead = lead;
        return post("/api/owner/worlds", body);
      },
      startMain: function (provider, modelName, effort) {
        var body = {provider: provider};
        if (modelName) body.model = modelName;
        if (effort) body.effort = effort;
        return post("/api/owner/main", body);
      },
      close: function (stopSessions) { return post("/api/owner/close", {stop_sessions: stopSessions}); },

      // -- a project's plan ------------------------------------------------------------------------
      plan: function (world) { return post("/api/owner/ledger", {world: world}); },

      // -- launches and workers -------------------------------------------------------------------
      launchApprove: function (request, revision) { return post("/api/owner/launch_approve", {request: request, revision: revision}); },
      launchDecline: function (request, revision) { return post("/api/owner/launch_decline", {request: request, revision: revision}); },
      launchChange: function (request, revision, changes) {
        return post("/api/owner/launch_change", {request: request, revision: revision, changes: changes});
      },
      stopAgent: function (agentId) { return post("/api/owner/stop", {agent: agentId}); },
      compact: function (agentId) { return post("/api/owner/handoff_ask", {agent: agentId, compact: true}); },
      startAgain: function (agentId) { return post("/api/owner/start_again", {agent: agentId}); },
      workerPause: function (agentId) { return post("/api/owner/worker_pause", {agent: agentId}); },
      workerResume: function (agentId) { return post("/api/owner/worker_resume", {agent: agentId}); },

      // -- files and rooms ------------------------------------------------------------------------
      templates: function () { return call("/api/owner/templates"); },
      project: function (worldId) { return call("/api/owner/project?world=" + encodeURIComponent(worldId)); },
      wall: function (worldId, limit) { return again("/api/owner/wall?world=" + encodeURIComponent(worldId) + (limit ? "&limit=" + limit : "")); },
      files: function (path) { return call("/api/owner/files?path=" + encodeURIComponent(path || "")); },
      file: function (path) { return call("/api/owner/file?path=" + encodeURIComponent(path)); },
      info: function (path) { return call("/api/owner/info?path=" + encodeURIComponent(path)); },
      resolve: function (link, near) {
        return call("/api/owner/resolve?link=" + encodeURIComponent(link) + (near != null ? "&near=" + encodeURIComponent(near) : ""));
      },
      view: function (path, scripts, notes) { return post("/api/owner/view", {path: path, scripts: !!scripts, notes: !!notes}); },
      direct: function (agentId) { return post("/api/owner/direct", {agent: agentId}); },
      note: function (path, text, about, to) {
        var body = {path: path, text: text, about: about || {}};
        if (to) body.to = to;
        return post("/api/owner/note", body);
      },
      // `plain` is the text as shown; past 20,000 characters the host reads the file itself.
      annotations: function (path, plain) {
        var body = {path: path};
        if (typeof plain === "string" && plain.length <= 20000) body.text = plain;
        return post("/api/owner/annotations", body);
      },
      projectNotes: function (world) { return post("/api/owner/project_notes", {world: world}); },
      addNote: function (path, anchor, text) { return post("/api/owner/annotate", {path: path, anchor: anchor, text: text}); },
      editNote: function (id, text) { return post("/api/owner/annotation_edit", {id: id, text: text}); },
      deleteNote: function (id) { return post("/api/owner/annotation_delete", {id: id}); },
      answerNote: function (id, text) { return post("/api/owner/annotation_reply", {id: id, text: text}); },
      resolveNote: function (id, done) { return post("/api/owner/annotation_resolve", {id: id, resolved: done}); },
      sendNotes: function (paths) { return post("/api/owner/send_review", {paths: paths}); },
      refUndo: function (ref) { return post("/api/owner/ref_undo", {ref: ref}); },
      mediaHelper: function (body) { return post("/api/owner/media_helper", body); },
      askLead: function (world, provider, modelName) {
        return post("/api/owner/lead", {world: world, provider: provider, model: modelName || null});
      },
      // -- brands, projects and uploads -----------------------------------------------------------
      brandsCheck: function () { return post("/api/owner/brands_check", {}); },
      editWorld: function (world, changes) { return post("/api/owner/world_edit", {world: world, changes: changes}); },
      closeWorld: function (world) { return post("/api/owner/world_close", {world: world}); },
      setSeat: function (agent, provider, modelName, effort) {
        var body = {agent: agent, provider: provider, rest: true};
        if (modelName) body.model = modelName;
        if (effort) body.effort = effort;
        return post("/api/owner/seat", body);
      },
      brandSignin: function (provider) { return post("/api/owner/brand_signin", {provider: provider}); },
      brandUpdate: function (provider) { return post("/api/owner/brand_update", {provider: provider}); },
      // One file as the raw request body, with progress where the browser reports it.
      upload: function (world, file, options, onProgress) {
        options = options || {};
        var q = "/api/owner/upload?world=" + encodeURIComponent(world) + "&name=" + encodeURIComponent(file.name || "pasted") +
          "&source=" + encodeURIComponent(options.source || "finder") + (options.note ? "&note=" + encodeURIComponent(options.note) : "");
        var XHR = win.XMLHttpRequest;
        if (!XHR) return call(q, {method: "POST", body: file});
        return new Promise(function (resolve, reject) {
          var xhr = new XHR();
          xhr.open("POST", q);
          if (token) xhr.setRequestHeader("Authorization", "Bearer " + token);
          if (xhr.upload && onProgress) xhr.upload.onprogress = function (ev) { if (ev.lengthComputable) onProgress(ev.loaded / ev.total); };
          xhr.onload = function () {
            var body = {};
            try { body = JSON.parse(xhr.responseText || "{}"); } catch (err) {}
            if (xhr.status >= 200 && xhr.status < 300) return resolve(body);
            var err = new Error(xhr.status === 401 ? "Open TAKAMA from the link the host printed." : (body.error || "Could not add " + file.name + "."));
            err.status = xhr.status;
            reject(err);
          };
          xhr.onerror = function () { reject(new Error("Could not reach TAKAMA to add " + file.name + ".")); };
          xhr.send(file);
        });
      }
    };
  }

  return {host: host, readToken: readToken};
}));
