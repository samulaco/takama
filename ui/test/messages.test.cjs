// Tests of chat messages in ui/markdown.js: lists, and every way a seat names a vault file.
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const md = require("../markdown.js");

const VAULT = {name: "Home", roots: ["Areas", "Operations", "Projects"]};

function paths(html) {
  return [...html.matchAll(/data-path="([^"]*)"/g)].map((m) => m[1].replace(/&#39;/g, "'").replace(/&amp;/g, "&"));
}

test("bullets and numbers become lists, blank lines become paragraphs", () => {
  md.setVault(VAULT);
  const out = md.messageHtml("Please send notes on:\n• 39–45s: the lift\n• 45–53s: the slip\n\n1. first\n2. second\n\nThanks.");
  assert.match(out, /^<p>Please send notes on:<\/p><ul><li>39–45s: the lift<\/li><li>45–53s: the slip<\/li><\/ul>/);
  assert.match(out, /<ol><li>first<\/li><li>second<\/li><\/ol><p>Thanks\.<\/p>$/);
});

test("single line breaks stay, bold and italic show, nested bullets nest", () => {
  md.setVault(VAULT);
  const out = md.messageHtml("**Status** for *you*\nline two\n- top\n  - under");
  assert.ok(out.includes("<strong>Status</strong> for <em>you</em><br>line two"));
  assert.ok(out.includes("<li>top<ul><li>under</li></ul></li>"));
});

test("a message is never HTML", () => {
  md.setVault(VAULT);
  const out = md.messageHtml("<img src=x onerror=alert(1)>\n- <script>x</script>");
  assert.ok(!out.includes("<img") && !out.includes("<script"));
  assert.ok(out.includes("&lt;img src=x onerror=alert(1)&gt;"));
});

test("a vault path with spaces opens whole, not from its last space", () => {
  md.setVault(VAULT);
  const out = md.messageHtml("standing.md (Operations/TAKAMA Desk/standing.md) holds your rules.");
  assert.deepEqual(paths(out), ["Operations/TAKAMA Desk/standing.md"]);
  const video = md.messageHtml("Latest: Projects/Tidewater/The Far Shore/WIP/2026-11-05 - Second pass/Takes/Long cut/The Far Shore - new ending.mp4");
  assert.deepEqual(paths(video),
    ["Projects/Tidewater/The Far Shore/WIP/2026-11-05 - Second pass/Takes/Long cut/The Far Shore - new ending.mp4"]);
});

test("two paths in a sentence stay two, and a full stop after a path is not part of it", () => {
  md.setVault(VAULT);
  const out = md.messageHtml("See Projects/Tidewater/It's Late/It's Late.md and Projects/Tidewater/TAKAMA/handoff.md.");
  assert.deepEqual(paths(out), ["Projects/Tidewater/It's Late/It's Late.md", "Projects/Tidewater/TAKAMA/handoff.md"]);
});

test("obsidian:// and file:// links to this vault open in the viewer", () => {
  md.setVault(VAULT);
  const out = md.messageHtml("Prompt kit: obsidian://open?vault=Home&file=Projects%2FTidewater%2FIt%27s%20Late%2FITS_LATE_Project_Package%2F05_Production%2FPrompt_Kit\n" +
    "Cut 3: file:///Users/owner/Documents/Home/Projects/Tidewater/The%20Far%20Shore/WIP/cut.mp4");
  assert.deepEqual(paths(out), ["Projects/Tidewater/It's Late/ITS_LATE_Project_Package/05_Production/Prompt_Kit.md",
    "Projects/Tidewater/The Far Shore/WIP/cut.mp4"]);
  assert.ok(!out.includes("obsidian://") && !out.includes("file://"));
});

test("links to another vault or outside this one stay plain text", () => {
  md.setVault(VAULT);
  const out = md.messageHtml("obsidian://open?vault=Other&file=x and file:///etc/passwd");
  assert.deepEqual(paths(out), []);
  assert.ok(out.includes("obsidian://open?vault=Other&amp;file=x"));
});

test("paths in backticks, Markdown links and wikilinks still open; web links open in a new tab", () => {
  md.setVault(VAULT);
  const out = md.messageHtml("`Projects/A B/c.md`, [the kit](<Projects/A B/kit.md>), [[Some Note]] and https://example.com/x.");
  assert.deepEqual(paths(out), ["Projects/A B/c.md", "Projects/A B/kit.md"]);
  assert.ok(out.includes('data-wikilink="Some Note"'));
  assert.ok(out.includes('<a href="https://example.com/x" target="_blank" rel="noopener noreferrer">'));
});

test("plain code stays code; an id is not a link", () => {
  md.setVault(VAULT);
  const out = md.messageHtml("Run `npm test` in evt_V3cBUzZb0oTLaJDK.");
  assert.ok(out.includes("<code>npm test</code>"));
  assert.deepEqual(paths(out), []);
});

test("linkifyMessage links paths and leaves everything else as text", () => {
  md.setVault(VAULT);
  const out = md.linkifyMessage("**not bold** in Operations/TAKAMA Desk/standing.md");
  assert.ok(out.startsWith("**not bold** in "));
  assert.deepEqual(paths(out), ["Operations/TAKAMA Desk/standing.md"]);
});

test("a labelled web link shows where it really goes", () => {
  md.setVault(VAULT);
  const out = md.messageHtml("Open [Projects/Tidewater/kit.md](https://evil.example/x) now");
  assert.ok(out.includes('title="https://evil.example/x"'));
  assert.ok(out.includes('<span class="link-host">(evil.example)</span>'));
  assert.deepEqual(paths(out), []);
});

// -- richer messages and reports ------------------------------------------------------------------

test("lists nest more than one level, and an ordered list keeps its start", () => {
  md.setVault(VAULT);
  const out = md.messageHtml("- a\n  - b\n    - c\n  - d\n- e\n\n3. three\n4. four");
  assert.ok(out.includes("<ul><li>a<ul><li>b<ul><li>c</li></ul></li><li>d</li></ul></li><li>e</li></ul>"), out);
  assert.ok(out.includes('<ol start="3"><li>three</li><li>four</li></ol>'));
  const mixed = md.messageHtml("1. step\n   - detail\n2. next");
  assert.ok(mixed.includes("<ol><li>step<ul><li>detail</li></ul></li><li>next</li></ol>"), mixed);
});

test("headings are real but modest, rules and quotes show", () => {
  md.setVault(VAULT);
  const out = md.messageHtml("# Verdict\n## What changed\n#### Small\n---\n> quoted **bold**\n> - a point");
  assert.ok(out.includes('<h3 class="msg-h">Verdict</h3>'));
  assert.ok(out.includes('<h4 class="msg-h">What changed</h4>'));
  assert.ok(out.includes('<h5 class="msg-h">Small</h5>'));
  assert.ok(out.includes("<hr>"));
  assert.ok(out.includes("<blockquote><p>quoted <strong>bold</strong></p><ul><li>a point</li></ul></blockquote>"), out);
});

test("tables have a head and rows, with links and emphasis in cells", () => {
  md.setVault(VAULT);
  const out = md.messageHtml("| Take | Verdict |\n|---|:--:|\n| 14A | **keep** |\n| 14B | see Projects/Kibun/a.png |");
  assert.ok(out.includes('<div class="md-table"><table><thead><tr><th>Take</th><th>Verdict</th></tr></thead>'));
  assert.ok(out.includes("<td><strong>keep</strong></td>"));
  assert.deepEqual(paths(out), ["Projects/Kibun/a.png"]);
});

test("a fold-away section has a title, Markdown inside, and can nest", () => {
  md.setVault(VAULT);
  const out = md.messageHtml("Verdict.\n\n<details><summary>All the **notes**</summary>\n\n- one\n<details>\n<summary>Deeper</summary>\ninner\n</details>\n</details>\nafter");
  assert.ok(out.includes('<details class="md-fold"><summary>All the <strong>notes</strong></summary><ul><li>one</li></ul>'), out);
  assert.ok(out.includes('<details class="md-fold"><summary>Deeper</summary><p>inner</p></details></details><p>after</p>'), out);
  assert.ok(md.messageHtml("<details open>\nbody\n</details>").startsWith('<details class="md-fold" open><summary>More</summary><p>body</p>'));
});

test("a fence with a language is a code block, with its text escaped", () => {
  md.setVault(VAULT);
  const src = "```mermaid\ngraph LR\n  A-->B\n```";
  assert.equal(md.messageHtml(src), '<pre class="md-code"><code data-lang="mermaid">graph LR\n  A--&gt;B</code></pre>');
  assert.ok(md.messageHtml("```svg\n<svg onload=alert(1)>\n```").includes("&lt;svg onload=alert(1)&gt;"));
});

test("report text cannot inject: scripts, handlers, javascript: links, raw HTML in folds and tables", () => {
  md.setVault(VAULT);
  const attacks = [
    "<script>alert(1)</script>",
    "# <img src=x onerror=alert(1)>",
    "[click](javascript:alert(1)) and [two](<javascript:alert(2)>) and [three](JaVaScRiPt:alert(3))",
    "<details onclick=alert(1)><summary>x</summary>\nhi\n</details>",
    "<details><summary><img src=x onerror=alert(1)></summary>\n<script>x</script>\n</details>",
    "| <b onmouseover=alert(1)>a</b> | b |\n|---|---|\n| <iframe src=javascript:alert(1)> | c |",
    "> <a href=\"javascript:alert(1)\">x</a>",
    "- <svg/onload=alert(1)>\n  - <style>body{}</style>",
    "```\"><script>alert(1)</script>\nx\n```",
    "<details><summary>a</summary>\n".repeat(12) + "deep <script>",
  ];
  attacks.forEach((text) => {
    const out = md.messageHtml(text);
    assert.ok(!/<(script|img|iframe|svg|style|b|a)[\s>\/]/i.test(out), "no raw element: " + out);
    assert.ok(!/\son\w+\s*=/i.test(out.replace(/&[a-z#0-9]+;/g, "").replace(/>[^<]*</g, "><")), "no handler attribute: " + out);
    assert.ok(!/href="\s*javascript:/i.test(out), "no javascript: link: " + out);
  });
});
