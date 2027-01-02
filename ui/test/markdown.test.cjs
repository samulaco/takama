// Tests of the viewer's Markdown, ui/markdown.js: everything escaped, vault links kept inside TAKAMA.
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const md = require("../markdown.js");

test("HTML in a note is shown as text, never run", () => {
  const out = md.render("<script>alert(1)</script>\n\n<img src=x onerror=alert(1)>").html;
  assert.ok(!out.includes("<script"));
  assert.ok(!out.includes("<img src=x"));
  assert.ok(out.includes("&lt;script&gt;"));
});

test("frontmatter becomes a small header and headings get ids for the contents", () => {
  const out = md.render("---\ntype: project\ntags:\n  - film\n  - draft\n---\n\n# Night Ferry\n\n## What It Is\n\nA short.");
  assert.deepEqual(out.meta, [["type", "project"], ["tags", "film, draft"]]);
  assert.deepEqual(out.headings.map((h) => [h.level, h.id]), [[1, "night-ferry"], [2, "what-it-is"]]);
  assert.ok(out.html.includes('<h2 id="md-what-it-is">'));
});

test("links: web links open in a new tab, vault links and wikilinks stay in the viewer", () => {
  const out = md.render("See [the brief](../Brief.md), [[Lookdev#Grade|lookdev]] and [site](https://example.com).",
    {folder: "Projects/Night Ferry/Notes"}).html;
  assert.ok(out.includes('data-path="Projects/Night Ferry/Brief.md"'));
  assert.ok(out.includes('data-wikilink="Lookdev#Grade"'));
  assert.ok(out.includes(">lookdev</button>"));
  assert.ok(out.includes('href="https://example.com" target="_blank" rel="noopener noreferrer"'));
  assert.ok(!md.render("[x](javascript:alert(1))").html.includes("javascript:"));
});

test("relative images wait for the viewer; external images never load", () => {
  const out = md.render("![dusk](frames/dusk.png) ![remote](https://example.com/a.png) ![[poster.png]]", {folder: "P"}).html;
  assert.ok(out.includes('data-img="P/frames/dusk.png"'));
  assert.ok(out.includes("[image: remote]"));
  assert.ok(out.includes('data-img-link="poster.png"'));
  assert.equal(md.joinPath("P", "../../x.png"), null, "never above the vault");
});

test("tables, tasks, callouts and code", () => {
  const out = md.render("| A | B |\n|---|---|\n| 1 | x \\| y |\n\n- [x] done\n- [ ] todo\n  - nested\n\n> [!warning] Careful\n> body\n\n```py\n<b>\n```").html;
  assert.ok(out.includes("<th>A</th>"));
  assert.ok(out.includes("<td>x | y</td>"));
  assert.ok(out.includes('md-task done'));
  assert.ok(out.includes("<li>nested</li>"));
  assert.ok(out.includes('data-kind="warning"'));
  assert.ok(out.includes('data-lang="py">&lt;b&gt;</code>'));
});

test("chat messages: paths and wikilinks become buttons, the rest stays text", () => {
  const out = md.linkifyMessage("Done: `Projects/Night Ferry/WIP/take 2.mp4` and Projects/Kibun/a.png, see [[Lookdev]]. <b>hi</b>");
  assert.ok(out.includes('data-path="Projects/Night Ferry/WIP/take 2.mp4"'));
  assert.ok(out.includes('data-path="Projects/Kibun/a.png"'));
  assert.ok(out.includes('data-wikilink="Lookdev"'));
  assert.ok(out.includes("&lt;b&gt;hi&lt;/b&gt;"));
  assert.ok(!md.linkifyMessage("`../../etc/passwd.txt`").includes("data-path"));
});

test("==highlight== becomes a mark, with the words inside still escaped", () => {
  assert.equal(md.render("a ==hi <b>== z").html.trim(), "<p>a <mark>hi &lt;b&gt;</mark> z</p>");
  assert.equal(md.render("==**x**==").html.trim(), "<p><mark><strong>x</strong></mark></p>");
  assert.equal(md.render("an == open one").html.includes("<mark>"), false);
});
