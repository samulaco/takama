// Markdown to safe HTML, for files and for chat messages.
// Every character of the source must pass through esc(): HTML in a note is shown as text, never run.
// Vault links become `data-path` or `data-wikilink` buttons and images `data-img`, for the page to open or fill.
// `window.TAKAMA_MARKDOWN` in the browser, `module.exports` in node.
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.TAKAMA_MARKDOWN = factory();
}(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c];
    });
  }

  // A heading's id, unique within `used`.
  function slug(text, used) {
    var base = String(text).toLowerCase().replace(/<[^>]*>/g, "").replace(/[^\w\s-]/g, "").trim()
      .replace(/\s+/g, "-") || "section";
    var id = base, n = 2;
    while (used[id]) id = base + "-" + (n++);
    used[id] = true;
    return id;
  }

  // `folder/../x.png` as `x.png`; null if the path leaves the vault or is not relative.
  function joinPath(folder, rel) {
    if (!rel || /^[a-z][a-z0-9+.-]*:/i.test(rel) || rel.charAt(0) === "/" || rel.charAt(0) === "#") return null;
    var out = folder ? folder.split("/") : [];
    var parts = rel.split("#")[0].split("/");
    for (var i = 0; i < parts.length; i++) {
      var p = decodeURIComponentSafe(parts[i]);
      if (p === "" || p === ".") continue;
      if (p === "..") { if (!out.length) return null; out.pop(); continue; }
      out.push(p);
    }
    return out.join("/") || null;
  }

  function decodeURIComponentSafe(s) {
    try { return decodeURIComponent(s); } catch (err) { return s; }
  }

  // -- words and links in a file ------------------------------------------------------------------

  function inline(text, ctx) {
    var out = "", i = 0, m;
    var rest;
    while (i < text.length) {
      rest = text.slice(i);
      if ((m = /^`([^`]+)`/.exec(rest))) {
        out += "<code>" + esc(m[1]) + "</code>";
      } else if ((m = /^!\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|([^\]]*))?\]\]/.exec(rest))) {
        out += embed(m[1].trim(), m[2], ctx);
      } else if ((m = /^\[\[([^\]|]+)(?:\|([^\]]*))?\]\]/.exec(rest))) {
        var label = (m[2] || m[1].split("#")[0].split("/").pop()).trim();
        out += '<button type="button" class="md-link" data-wikilink="' + esc(m[1].trim()) + '">' + esc(label) + "</button>";
      } else if ((m = /^!\[([^\]]*)\]\(([^)\s]+)(?:\s+"[^"]*")?\)/.exec(rest))) {
        out += image(m[2], m[1], ctx);
      } else if ((m = /^\[([^\]]+)\]\(<([^>]+)>\)/.exec(rest)) || (m = /^\[([^\]]+)\]\(([^)\s]+)(?:\s+"[^"]*")?\)/.exec(rest))) {
        out += link(m[2], inline(m[1], ctx), ctx);
      } else if ((m = /^<(https?:\/\/[^>\s]+)>/.exec(rest))) {
        out += link(m[1], esc(m[1]), ctx);
      } else if ((m = /^\*\*([^*]+(?:\*(?!\*)[^*]*)*)\*\*/.exec(rest)) || (m = /^__([^_]+)__/.exec(rest))) {
        out += "<strong>" + inline(m[1], ctx) + "</strong>";
      } else if ((m = /^~~([^~]+)~~/.exec(rest))) {
        out += "<del>" + inline(m[1], ctx) + "</del>";
      } else if ((m = /^\*([^*\s][^*]*)\*/.exec(rest)) || (/(^|[^\w])$/.test(text.slice(0, i)) && (m = /^_([^_\s][^_]*)_(?!\w)/.exec(rest)))) {
        out += "<em>" + inline(m[1], ctx) + "</em>";
      } else if ((m = /^==([^=]+)==/.exec(rest))) {
        out += "<mark>" + inline(m[1], ctx) + "</mark>";
      } else {
        m = /^[^`!\[<*_~=]+/.exec(rest) || [rest.charAt(0)];
        out += esc(m[0]);
      }
      i += m[0].length;
    }
    return out;
  }

  function link(href, labelHtml, ctx) {
    if (/^https?:\/\//i.test(href)) {
      return '<a href="' + esc(href) + '" target="_blank" rel="noopener noreferrer">' + labelHtml + "</a>";
    }
    if (href.charAt(0) === "#") return '<a href="#" data-anchor="' + esc(href.slice(1)) + '">' + labelHtml + "</a>";
    var path = joinPath(ctx.folder, href);
    if (!path) return labelHtml;
    return '<button type="button" class="md-link" data-path="' + esc(path) + '">' + labelHtml + "</button>";
  }

  function image(src, alt, ctx) {
    var path = joinPath(ctx.folder, src);
    if (!path) return '<span class="md-external">[image: ' + esc(alt || src) + "]</span>";
    return '<img class="md-img" alt="' + esc(alt) + '" data-img="' + esc(path) + '">';
  }

  function embed(target, alias, ctx) {
    if (/\.(png|jpe?g|gif|webp|svg|avif)$/i.test(target)) {
      return '<img class="md-img" alt="' + esc(alias || target) + '" data-img-link="' + esc(target) + '">';
    }
    return '<button type="button" class="md-link md-embed" data-wikilink="' + esc(target) + '">' + esc(alias || target) + "</button>";
  }

  // -- blocks in a file ---------------------------------------------------------------------------

  // {meta: [[key, value]], start: the first line after it}.
  function frontmatter(lines) {
    if (lines[0] !== "---") return {meta: null, start: 0};
    for (var i = 1; i < lines.length && i < 200; i++) {
      if (lines[i] === "---" || lines[i] === "...") {
        var meta = [];
        lines.slice(1, i).forEach(function (line) {
          var m = /^([A-Za-z0-9_-]+):\s*(.*)$/.exec(line);
          if (m) meta.push([m[1], m[2].replace(/^["']|["']$/g, "")]);
          else if (meta.length && /^\s+-\s+/.test(line)) {
            var last = meta[meta.length - 1];
            last[1] = (last[1] ? last[1] + ", " : "") + line.replace(/^\s+-\s+/, "").replace(/^["']|["']$/g, "");
          }
        });
        return {meta: meta, start: i + 1};
      }
    }
    return {meta: null, start: 0};
  }

  var RULE = /^\s*([-*_])(\s*\1){2,}\s*$/;
  var TABLE_SEP = /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/;
  var LIST_ITEM = /^(\s*)([-*+]|\d+[.)])\s+(.*)$/;

  function renderList(lines, i, ctx) {
    var items = [], baseIndent = LIST_ITEM.exec(lines[i])[1].length, ordered = /\d/.test(LIST_ITEM.exec(lines[i])[2]);
    while (i < lines.length) {
      var m = LIST_ITEM.exec(lines[i]);
      if (!m || m[1].length < baseIndent) break;
      if (m[1].length > baseIndent) {
        var nested = renderList(lines, i, ctx);
        if (items.length) items[items.length - 1] += nested.html;
        i = nested.next;
        continue;
      }
      var body = m[3], task = /^\[([ xX])\]\s+(.*)$/.exec(body);
      items.push(task
        ? '<span class="md-task' + (task[1] !== " " ? " done" : "") + '" aria-hidden="true"></span>' + inline(task[2], ctx)
        : inline(body, ctx));
      i++;
      while (i < lines.length && lines[i].trim() && !LIST_ITEM.test(lines[i]) && /^\s{2,}/.test(lines[i])) {
        items[items.length - 1] += " " + inline(lines[i].trim(), ctx);
        i++;
      }
    }
    var tag = ordered ? "ol" : "ul";
    return {html: "<" + tag + ">" + items.map(function (x) { return "<li>" + x + "</li>"; }).join("") + "</" + tag + ">", next: i};
  }

  // A table row's cells; \| is a plain bar.
  function cells(line) {
    var trimmed = line.trim().replace(/^\|/, "").replace(/\|$/, "");
    var out = [], cur = "";
    for (var i = 0; i < trimmed.length; i++) {
      var c = trimmed.charAt(i);
      if (c === "\\" && trimmed.charAt(i + 1) === "|") { cur += "|"; i++; continue; }
      if (c === "|") { out.push(cur.trim()); cur = ""; continue; }
      cur += c;
    }
    out.push(cur.trim());
    return out;
  }

  // The table that starts at line `i`; `words` turns one cell into HTML. A chat message uses it too.
  function tableHtml(lines, i, words) {
    var head = cells(lines[i]), rows = [];
    i += 2;
    while (i < lines.length && /\|/.test(lines[i]) && lines[i].trim()) rows.push(cells(lines[i++]));
    return {html: '<div class="md-table"><table><thead><tr>' + head.map(function (c) { return "<th>" + words(c) + "</th>"; }).join("") +
      "</tr></thead><tbody>" + rows.map(function (r) {
        return "<tr>" + head.map(function (_, k) { return "<td>" + words(r[k] || "") + "</td>"; }).join("") + "</tr>";
      }).join("") + "</tbody></table></div>", next: i};
  }

  // A file as {html, headings, meta}. `opts.folder` is where its relative links start.
  function render(text, opts) {
    opts = opts || {};
    var ctx = {folder: opts.folder || ""};
    var lines = String(text || "").replace(/\r\n?/g, "\n").split("\n");
    var fm = frontmatter(lines), out = [], headings = [], used = {};
    var i = fm.start, para = [];

    function flush() {
      if (para.length) { out.push("<p>" + inline(para.join(" "), ctx) + "</p>"); para = []; }
    }

    while (i < lines.length) {
      var line = lines[i], m;
      if (!line.trim()) { flush(); i++; continue; }
      if ((m = /^(```|~~~)\s*([\w+-]*)/.exec(line))) {
        flush();
        var fence = m[1], code = [];
        i++;
        while (i < lines.length && lines[i].indexOf(fence) !== 0) code.push(lines[i++]);
        i++;
        out.push(fenceHtml(m[2], code.join("\n")));
        continue;
      }
      if ((m = /^(#{1,6})\s+(.*?)\s*#*\s*$/.exec(line))) {
        flush();
        var level = m[1].length, id = slug(m[2], used);
        headings.push({level: level, text: m[2].replace(/[*_`]/g, ""), id: id});
        out.push("<h" + level + ' id="md-' + esc(id) + '">' + inline(m[2], ctx) + "</h" + level + ">");
        i++;
        continue;
      }
      if (RULE.test(line)) { flush(); out.push("<hr>"); i++; continue; }
      if (/^\s*>/.test(line)) {
        flush();
        var quote = [];
        while (i < lines.length && /^\s*>/.test(lines[i])) quote.push(lines[i++].replace(/^\s*>\s?/, ""));
        var callout = /^\[!(\w+)\][+-]?\s*(.*)$/.exec(quote[0] || "");
        if (callout) {
          var inner = render(quote.slice(1).join("\n"), {folder: ctx.folder}).html;
          out.push('<div class="md-callout" data-kind="' + esc(callout[1].toLowerCase()) + '"><p class="md-callout-title">' +
            inline(callout[2] || callout[1], ctx) + "</p>" + inner + "</div>");
        } else {
          out.push("<blockquote>" + render(quote.join("\n"), {folder: ctx.folder}).html + "</blockquote>");
        }
        continue;
      }
      if (LIST_ITEM.test(line)) {
        flush();
        var list = renderList(lines, i, ctx);
        out.push(list.html);
        i = list.next;
        continue;
      }
      if (/\|/.test(line) && i + 1 < lines.length && TABLE_SEP.test(lines[i + 1])) {
        flush();
        var table = tableHtml(lines, i, function (c) { return inline(c, ctx); });
        out.push(table.html);
        i = table.next;
        continue;
      }
      if (/^<!--/.test(line.trim())) {
        flush();
        while (i < lines.length && lines[i].indexOf("-->") === -1) i++;
        i++;
        continue;
      }
      para.push(line.trim());
      i++;
    }
    flush();
    return {html: out.join("\n"), headings: headings, meta: fm.meta};
  }

  // -- links in a message -------------------------------------------------------------------------

  // The vault's name and top-level folders, from the host. A path that starts at one of them may contain spaces.
  var vaultInfo = {name: "", roots: []};

  function setVault(v) {
    vaultInfo = {name: (v && v.name) || "", roots: (v && Array.isArray(v.roots)) ? v.roots.slice() : []};
    tokenRe = null;
  }

  function reEscape(s) { return String(s).replace(/[.*+?^${}()|[\]\\]/g, "\\$&"); }

  // One expression for every kind of link; the groups are numbered beside each part.
  var tokenRe = null;
  function tokens() {
    if (tokenRe) return tokenRe;
    var parts = [
      "`([^`\\n]+)`",                                                  // 1 code
      "\\[([^\\]\\n]+)\\]\\(<([^>\\n]+)>\\)",                            // 2,3 [label](<target>)
      "\\[([^\\]\\n]+)\\]\\(([^)\\s]+)\\)",                              // 4,5 [label](target)
      "\\[\\[([^\\]|\\n]+)(?:\\|([^\\]\\n]*))?\\]\\]",                   // 6,7 wikilink
      "(obsidian:\\/\\/open\\?[^\\s<>\"']+|file:\\/\\/\\/[^\\s<>\"']+)",  // 8 app links
      "(https?:\\/\\/[^\\s<>\"']*[^\\s<>\"'.,;:!?)])"                   // 9 web
    ];
    if (vaultInfo.roots.length) {                                       // 10 a vault path, spaces allowed
      parts.push("(?<=^|[\\s(\\[\"'“‘*])((?:" + vaultInfo.roots.map(reEscape).join("|") +
        ")\\/[^\\n`]*?\\.[A-Za-z0-9]{1,6})(?=$|[\\s,;:)\\]!?\"'”’*]|\\.(?:\\s|$))");
    } else {
      parts.push("(\\0never)");
    }
    parts.push("((?:[\\w.&()+-]+\\/)+[\\w.&()+-]+\\.[A-Za-z0-9]{1,6})(?![\\w\\/])");  // 11 a path without spaces
    tokenRe = new RegExp(parts.join("|"), "g");
    return tokenRe;
  }

  // A vault-relative path for an obsidian:// or file:// link to this vault, or null.
  function appLinkPath(url) {
    var m;
    if ((m = /^obsidian:\/\/open\?(.*)$/i.exec(url))) {
      var params = {};
      m[1].split("&").forEach(function (kv) {
        var i = kv.indexOf("=");
        if (i > 0) params[kv.slice(0, i)] = decodeURIComponentSafe(kv.slice(i + 1).replace(/\+/g, " "));
      });
      if (!params.file || (params.vault && vaultInfo.name && params.vault !== vaultInfo.name)) return null;
      var rel = joinPath("", params.file);
      return rel && !/\.[A-Za-z0-9]{1,6}$/.test(rel) ? rel + ".md" : rel;
    }
    if ((m = /^file:\/\/(\/[^?#]*)/i.exec(url)) && vaultInfo.name) {
      var full = decodeURIComponentSafe(m[1]), marker = "/" + vaultInfo.name + "/", at = full.indexOf(marker);
      return at === -1 ? null : joinPath("", full.slice(at + marker.length));
    }
    return null;
  }

  function fileButton(path, label) {
    return '<button type="button" class="file-link" data-path="' + esc(path) + '">' + esc(label) + "</button>";
  }

  function looksLikePath(s) { return /\/[^\/]*\.[A-Za-z0-9]{1,6}$/.test(s) && !/\s{2}|^\s|\s$/.test(s); }

  // One match of tokens() as HTML. A labelled web link also shows the host it goes to.
  function token(m, formatted) {
    var path;
    if (m[1] != null) {
      path = appLinkPath(m[1]) || (looksLikePath(m[1]) ? joinPath("", m[1]) : null);
      return path ? fileButton(path, m[1]) : (formatted ? "<code>" + esc(m[1]) + "</code>" : esc(m[0]));
    }
    if (m[2] != null || m[4] != null) {
      var label = m[2] != null ? m[2] : m[4], target = m[2] != null ? m[3] : m[5];
      if (/^https?:\/\//i.test(target)) {
        var host = (/^https?:\/\/([^\/?#]+)/i.exec(target) || [])[1] || "";
        return '<a href="' + esc(target) + '" target="_blank" rel="noopener noreferrer" title="' + esc(target) + '">' + esc(label) + "</a>" +
          (host ? ' <span class="link-host">(' + esc(host) + ")</span>" : "");
      }
      path = appLinkPath(target) || joinPath("", target);
      return path ? fileButton(path, label) : esc(label);
    }
    if (m[6] != null) {
      return '<button type="button" class="file-link" data-wikilink="' + esc(m[6].trim()) + '">' + esc((m[7] || m[6]).trim()) + "</button>";
    }
    if (m[8] != null) {
      path = appLinkPath(m[8]);
      return path ? fileButton(path, path) : esc(m[8]);
    }
    if (m[9] != null) {
      return formatted ? '<a href="' + esc(m[9]) + '" target="_blank" rel="noopener noreferrer">' + esc(m[9]) + "</a>" : esc(m[9]);
    }
    path = joinPath("", m[10] || m[11]);
    return path ? fileButton(path, m[10] || m[11]) : esc(m[0]);
  }

  // Bold and italic in text with no links left in it, escaped first.
  function emphasis(s) {
    return esc(s)
      .replace(/\*\*([^*\n]+?)\*\*/g, "<strong>$1</strong>")
      .replace(/(^|[^\w*])\*([^*\s][^*\n]*?)\*(?![\w*])/g, "$1<em>$2</em>")
      .replace(/(^|[^\w])_([^_\s][^_\n]*?)_(?!\w)/g, "$1<em>$2</em>");
  }

  // One line with its links; `formatted` adds bold, italic and code.
  function linkLine(text, formatted) {
    var out = "", last = 0, m, re = tokens();
    re.lastIndex = 0;
    while ((m = re.exec(text))) {
      if (!m[0]) { re.lastIndex++; continue; }
      var before = text.slice(last, m.index);
      out += formatted ? emphasis(before) : esc(before);
      out += token(m, formatted);
      last = m.index + m[0].length;
    }
    var rest = text.slice(last);
    return out + (formatted ? emphasis(rest) : esc(rest));
  }

  // Text with only its vault paths and links made into buttons.
  function linkifyMessage(text) {
    return linkLine(String(text == null ? "" : text), false);
  }

  function fenceHtml(lang, code) {
    return '<pre class="md-code"><code' + (lang ? ' data-lang="' + esc(lang) + '"' : "") + ">" + esc(code) + "</code></pre>";
  }

  // -- blocks in a message ------------------------------------------------------------------------

  // The one HTML-looking form read is a fold: <details> with a <summary>, each on a line of its own, then </details>.
  var MSG_BULLET = /^(\s*)([-*+•‣◦]|\d{1,3}[.)])\s+(.*)$/;
  var MSG_DETAILS = /^\s*<details(\s+open)?>\s*(?:<summary>(.*?)<\/summary>)?\s*$/i;
  var MSG_SUMMARY = /^\s*<summary>(.*?)<\/summary>\s*$/i;
  var MSG_DETAILS_END = /^\s*<\/details>\s*$/i;
  var MSG_MAX_DEPTH = 4;   // quotes and folds inside each other

  // A chat message or a report as HTML: every character escaped, line breaks kept.
  function messageHtml(text) {
    return messageBlocks(String(text == null ? "" : text).replace(/\r\n?/g, "\n").split("\n"), 0);
  }

  function messageBlocks(lines, depth) {
    var out = [], para = [], i = 0, m;
    var nested = depth < MSG_MAX_DEPTH;
    function flushPara() {
      if (para.length) out.push("<p>" + para.map(function (l) { return linkLine(l, true); }).join("<br>") + "</p>");
      para = [];
    }
    while (i < lines.length) {
      var line = lines[i];
      if ((m = /^\s*(```|~~~)\s*([\w+-]*)/.exec(line))) {
        flushPara();
        var fence = m[1], code = [];
        i++;
        while (i < lines.length && lines[i].trim().indexOf(fence) !== 0) code.push(lines[i++]);
        i++;
        out.push(fenceHtml(m[2], code.join("\n")));
        continue;
      }
      if (!line.trim()) { flushPara(); i++; continue; }
      if (nested && (m = MSG_DETAILS.exec(line))) {
        flushPara();
        var title = m[2], open = !!m[1], body = [], level = 1;
        i++;
        if (title == null && i < lines.length && (m = MSG_SUMMARY.exec(lines[i]))) { title = m[1]; i++; }
        while (i < lines.length) {
          if (MSG_DETAILS.test(lines[i])) level++;
          else if (MSG_DETAILS_END.test(lines[i]) && --level === 0) break;
          body.push(lines[i++]);
        }
        i++;
        out.push('<details class="md-fold"' + (open ? " open" : "") + "><summary>" + linkLine(title && title.trim() ? title.trim() : "More", true) +
          "</summary>" + messageBlocks(body, depth + 1) + "</details>");
        continue;
      }
      if ((m = /^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$/.exec(line))) {
        flushPara();
        var tag = "h" + Math.min(5, m[1].length + 2);   // # is h3
        out.push("<" + tag + ' class="msg-h">' + linkLine(m[2], true) + "</" + tag + ">");
        i++;
        continue;
      }
      if (RULE.test(line)) { flushPara(); out.push("<hr>"); i++; continue; }
      if (/^\s*>/.test(line)) {
        flushPara();
        var quote = [];
        while (i < lines.length && /^\s*>/.test(lines[i])) quote.push(lines[i++].replace(/^\s*>\s?/, ""));
        out.push("<blockquote>" + (nested ? messageBlocks(quote, depth + 1)
          : "<p>" + quote.map(function (l) { return linkLine(l, true); }).join("<br>") + "</p>") + "</blockquote>");
        continue;
      }
      if (/\|/.test(line) && i + 1 < lines.length && TABLE_SEP.test(lines[i + 1])) {
        flushPara();
        var table = tableHtml(lines, i, function (c) { return linkLine(c, true); });
        out.push(table.html);
        i = table.next;
        continue;
      }
      if (MSG_BULLET.test(line)) {
        flushPara();
        var list = messageList(lines, i);
        out.push(list.html);
        i = list.next;
        continue;
      }
      para.push(line);
      i++;
    }
    flushPara();
    return out.join("");
  }

  // List lines as nested lists: an item two or more spaces past its parent goes inside it.
  // An indented line that is not an item continues the item above.
  function messageList(lines, i) {
    var root = null, stack = [];
    function level(indent, ordered, start) { return {indent: indent, tag: ordered ? "ol" : "ul", start: start, items: []}; }
    while (i < lines.length) {
      var line = lines[i], m = MSG_BULLET.exec(line);
      if (!m) {
        if (root && /^\s{2,}\S/.test(line) && !RULE.test(line)) {
          var top = stack[stack.length - 1], last = top.items[top.items.length - 1];
          last.text += " " + line.trim();
          i++;
          continue;
        }
        break;
      }
      if (RULE.test(line)) break;
      var indent = m[1].replace(/\t/g, "    ").length, ordered = /\d/.test(m[2]);
      if (!root) { root = level(indent, ordered, ordered ? parseInt(m[2], 10) : 1); stack = [root]; }
      else if (stack.length === 1 && indent < root.indent + 2 && (ordered ? "ol" : "ul") !== root.tag) break;
      while (stack.length > 1 && indent < stack[stack.length - 1].indent) stack.pop();
      var cur = stack[stack.length - 1];
      if (indent >= cur.indent + 2 && cur.items.length) {
        var child = level(indent, ordered, 1);
        cur.items[cur.items.length - 1].children.push(child);
        stack.push(child);
        cur = child;
      }
      cur.items.push({text: m[3], children: []});
      i++;
    }
    function draw(lv) {
      return "<" + lv.tag + (lv.tag === "ol" && lv.start > 1 ? ' start="' + lv.start + '"' : "") + ">" +
        lv.items.map(function (it) { return "<li>" + linkLine(it.text, true) + it.children.map(draw).join("") + "</li>"; }).join("") +
        "</" + lv.tag + ">";
    }
    return {html: draw(root), next: i};
  }

  return {render: render, linkifyMessage: linkifyMessage, messageHtml: messageHtml, setVault: setVault, joinPath: joinPath};
}));
