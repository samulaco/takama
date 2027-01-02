// Tests of ui/model.js.
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const model = require("../model.js");

test("avatarPath: Main always gets the neutral suit", () => {
  assert.equal(model.avatarPath({role: "main", provider: "claude", state: "running"}), "assets/astronaut-neutral-takama.png");
});

test("avatarPath: known provider gets working/idle art by state", () => {
  assert.equal(model.avatarPath({role: "worker", provider: "codex", state: "running"}), "assets/astronaut-codex-working-v2.png");
  assert.equal(model.avatarPath({role: "worker", provider: "codex", state: "idle"}), "assets/astronaut-codex-idle-v2.png");
  assert.equal(model.avatarPath({role: "worker", provider: "unknown-tool", state: "running"}), "assets/astronaut-neutral-takama.png");
  assert.equal(model.avatarPath(null), "assets/astronaut-neutral-takama.png");
});

// -- brands ---------------------------------------------------------------------------------------

const ROSTER = [
  {provider: "claude", label: "Claude", cost: "included", strengths: ["writing"], kits: ["vault-skills"], default_model: "sonnet",
   models: ["opus", "sonnet"], ready: true, detail: "no sign-in check for claude", no_card: true},
  {provider: "gemini", label: "Gemini (agy)", cost: "included", strengths: ["image generation (built in)"], kits: ["gemini-images"],
   default_model: null, models: [], ready: false, detail: "Gemini is signed out: run agy in Terminal and sign in", no_card: true, roles: ["worker"]},
  {provider: "hermes", label: "Hermes (DeepSeek)", cost: "pay-per-use", strengths: [], kits: [], default_model: null, models: [],
   paused: "its turns run outside TAKAMA's limits", ready: false,
   detail: "Hermes is off in TAKAMA: its turns run in the gateway", no_card: false},
  {provider: "codex", label: "Codex (GPT)", cost: "included", strengths: [], kits: [], ready: false,
   detail: "Codex (GPT) is not installed on this Mac", no_card: true}
];

test("brandRows: strengths, cost, kits, readiness and whether the charter starts it without a card", () => {
  const rows = model.brandRows(ROSTER);
  assert.equal(rows[0].statusLabel, "Ready");
  assert.equal(rows[0].detail, "", "a ready brand's note is not a problem to show");
  assert.equal(rows[0].cost, "Included in your plans");
  assert.match(rows[0].noCard, /without a card/);
  assert.equal(rows[1].roles, "Workers only");
  assert.equal(rows[1].detail, "Gemini is signed out: run agy in Terminal and sign in");
  assert.equal(rows[2].cost, "Pay per use");
  assert.equal(rows[2].paid, true);
  assert.match(rows[2].noCard, /card first/);
  assert.equal(rows[2].statusLabel, "Paused");
  assert.deepEqual(rows[0].kits, ["vault-skills"]);
  assert.deepEqual(rows[0].strengths, ["writing"]);
});

test("a paused brand reads as paused, with its reason", () => {
  const row = model.brandRows(ROSTER).find((r) => r.provider === "hermes");
  assert.equal(row.statusLabel, "Paused");
  assert.equal(row.detail, "Hermes is paused: its turns run outside TAKAMA's limits");
});

// -- personas -------------------------------------------------------------------------------------

test("launchPersona: the persona a request names; a PM without one is a Project PM", () => {
  assert.equal(model.launchPersona({role: "worker", persona: "Image Maker"}), "Image Maker");
  assert.equal(model.launchPersona({role: "pm", persona: null}), "Project PM");
  assert.equal(model.launchPersona({role: "worker", persona: null}), null);
});

// -- planets and files ----------------------------------------------------------------------------

test("PLANETS: six, each with its picture", () => {
  assert.equal(new Set(model.PLANETS).size, 6);
  for (const name of model.PLANETS) assert.ok(fs.existsSync(path.join(__dirname, "..", "assets", name + ".png")), name);
});

test("a planet is tinted to its world's colour, and a blue world's blue planet stays as it is", () => {
  assert.equal(model.planetFilter("planet-ringed-takama", "blue"), "");
  assert.equal(model.planetFilter("planet-ringed-takama", "pink"), "hue-rotate(110deg)");
  assert.equal(model.planetFilter("planet-dune-v2", "orange"), "hue-rotate(356deg)");
  assert.match(model.planetFilter("planet-cratered-takama", "green"), /^sepia\(1\) saturate\(2\.4\) hue-rotate\(100deg\)$/);
  assert.equal(model.worldColor({color: "plaid"}), "blue");
});

test("fileKind: by the ending, in any case", () => {
  assert.equal(model.fileKind("Projects/X/take 2.MOV"), "video");
  assert.equal(model.fileKind("notes.md"), "markdown");
  assert.equal(model.fileKind("archive.zip"), "other");
});
