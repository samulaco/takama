// Words and pictures for what the host reports: brands, faces, planets and kinds of file.
// `window.TAKAMA_MODEL` in the browser, `module.exports` in node. No DOM.
(function (root, factory) {
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    root.TAKAMA_MODEL = factory();
  }
}(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  // Agent states drawn as working.
  var WORKING_AGENT_STATES = {running: true, launching: true, attached: true, background: true};

  // The six planet pictures in ui/assets/.
  var PLANETS = [
    "planet-ringed-takama", "planet-cratered-takama", "planet-banded-takama",
    "planet-lagoon-v2", "planet-ocean-takama", "planet-dune-v2"
  ];

  function cap(s) { return s ? s.charAt(0).toUpperCase() + s.slice(1) : ""; }

  // An agent's picture: its brand's working or idle one, or the neutral suit for Main and other brands.
  function avatarPath(agent) {
    if (!agent || agent.role === "main" || !/^(claude|codex|hermes)$/.test(agent.provider)) return "assets/astronaut-neutral-takama.png";
    return "assets/astronaut-" + agent.provider + "-" + (WORKING_AGENT_STATES[agent.state] ? "working" : "idle") + "-v2.png";
  }

  // Hues in degrees: a world's colours, and what each planet picture starts from.
  var WORLD_COLORS = {blue: 220, teal: 188, green: 140, gold: 46, orange: 26, red: 4, pink: 330, violet: 265};
  var PLANET_HUE = {"planet-ringed-takama": 220, "planet-banded-takama": 220, "planet-ocean-takama": 220,
                    "planet-lagoon-v2": 192, "planet-dune-v2": 30, "planet-cratered-takama": null};

  function worldColor(w) { return w && WORLD_COLORS.hasOwnProperty(w.color) ? w.color : "blue"; }

  // The CSS filter that tints a planet to its world's colour, or "".
  function planetFilter(planet, color) {
    var target = WORLD_COLORS[color], base = PLANET_HUE.hasOwnProperty(planet) ? PLANET_HUE[planet] : 220;
    if (target == null) return "";
    if (base === null) return "sepia(1) saturate(2.4) hue-rotate(" + ((target - 40 + 360) % 360) + "deg)";
    var turn = (target - base + 360) % 360;
    return turn ? "hue-rotate(" + turn + "deg)" : "";
  }

  var FILE_KINDS = {
    html: ["html", "htm"], markdown: ["md", "markdown"],
    text: ["txt", "csv", "json", "yaml", "yml", "py", "js", "css", "toml", "log", "srt", "vtt"],
    image: ["png", "jpg", "jpeg", "gif", "webp", "svg", "avif", "bmp"], video: ["mp4", "mov", "m4v", "webm"],
    audio: ["mp3", "wav", "m4a", "aac", "ogg", "flac"], pdf: ["pdf"], word: ["docx"], model: ["glb", "gltf"]
  };

  function fileKind(name) {
    var ext = /\.([^./]+)$/.exec(String(name || ""));
    ext = ext ? ext[1].toLowerCase() : "";
    for (var kind in FILE_KINDS) if (FILE_KINDS[kind].indexOf(ext) !== -1) return kind;
    return "other";
  }

  // The brand's name without its note in brackets: "Hermes" for "Hermes (DeepSeek)".
  function brandName(brand) {
    if (!brand) return "";
    var label = String(brand.label || "").replace(/\s*\([^)]*\)\s*$/, "").trim();
    return label || cap(brand.provider);
  }

  // One word for a brand's readiness. `paused` means it is held on purpose.
  function brandStatus(brand) {
    if (!brand) return "not ready";
    if (brand.ready) return "ready";
    if (brand.paused) return "paused";
    var detail = String(brand.detail || "");
    if (/not installed/i.test(detail)) return "not installed";
    if (/\bis off\b|\boff in takama\b/i.test(detail)) return "paused";
    if (/signed out|sign in|log ?in|logged out|auth/i.test(detail)) return "signed out";
    return "not ready";
  }

  var BRAND_STATUS_LABEL = {ready: "Ready", paused: "Paused", "not installed": "Not installed", "signed out": "Signed out",
    "not ready": "Not ready"};

  // What the Brands view lists, in the host's order.
  function brandRows(roster) {
    return (roster || []).map(function (b) {
      var status = brandStatus(b);
      var roles = Array.isArray(b.roles) && b.roles.length ? b.roles : null;
      return {
        provider: b.provider, name: brandName(b), label: b.label || cap(b.provider),
        status: status, statusLabel: BRAND_STATUS_LABEL[status], ready: status === "ready",
        detail: status === "ready" ? "" : status === "paused" && b.paused && b.paused !== true
          ? brandName(b) + " is paused: " + b.paused : String(b.detail || ""),
        cost: b.cost === "pay-per-use" ? "Pay per use" : b.cost === "included" ? "Included in your plans" : cap(b.cost || ""),
        paid: b.cost === "pay-per-use", money: b.money || null,
        noCard: roles && roles.join() === "resident" ? "Used only when you choose it for Hotaru" :
          b.no_card ? "Starts and wakes without a card, under your charter" : "Always asks you with a card first",
        strengths: (b.strengths || []).slice(), kits: (b.kits || []).slice(),
        defaultModel: b.default_model || null, models: (b.models || []).map(String),
        roles: roles ?
          (roles.length === 1 && roles[0] === "worker" ? "Workers only" : roles.join() === "resident" ? "Hotaru only" : roles.map(cap).join(", ")) : "",
        version: b.version ? String(b.version) : "", checked: b.checked || null,
        canSignIn: !!b.signin && status === "signed out", signInAgain: !!b.signin && status === "ready",
        update: b.update === "terminal" ? "terminal" : b.update === "app" ? "app" : ""
      };
    });
  }

  // The persona a launch asks for; a PM without one is a Project PM.
  function launchPersona(request) {
    if (!request) return null;
    return request.persona || (request.role === "pm" ? "Project PM" : null);
  }

  return {
    brandRows: brandRows,
    launchPersona: launchPersona,
    fileKind: fileKind,
    PLANETS: PLANETS,
    WORLD_COLORS: WORLD_COLORS,
    avatarPath: avatarPath,
    worldColor: worldColor,
    planetFilter: planetFilter
  };
}));
