# TAKAMA Aki · The page

`space.html` is the whole interface: Home, Main Group, Worlds, Canvas and Explore. It is plain JavaScript modules with no
build step and nothing fetched from outside. The host serves this folder, and `/` opens the page.

- Which file does what: [`../CODE_MAP.md`](../CODE_MAP.md)
- Which screen and button is where: [`../SCREENS.md`](../SCREENS.md)
- The requests it makes: [`../OWNER_API.md`](../OWNER_API.md)

## How it loads

`space.html` loads three plain scripts and then `space.js`, which imports the rest.

| File | Role |
|---|---|
| `api.js` | `window.TAKAMA_SOURCE`: every request to the host, and the owner's token. The token comes from the link's `#k=`, is kept in `sessionStorage`, and is removed from the address bar |
| `model.js` | `window.TAKAMA_MODEL`: brands, faces, planets and kinds of file |
| `markdown.js` | `window.TAKAMA_MARKDOWN`: Markdown to safe HTML for messages and files. Every character of the source is escaped |

Files named `*-model.js` hold logic with no DOM, so tests can run them directly.

## The board

`board.js` makes a board from parts, one file for each job, and holds what they share in one object, `board`.

| File | Job |
|---|---|
| `board-model.js` | The rules, with no DOM: kinds of object, places and sizes, arrows, groups, copies, the view |
| `board-kit.js` | Elements, icons, buttons and SVG lines |
| `board-view.js` | Where the board looks, and going somewhere smoothly |
| `board-tools.js` | The tool bar: tools, colour, undo and redo, zoom |
| `board-selection.js` | What is selected, and the bar of what can be done to it |
| `board-objects.js` | Each object's element, kept in step with its data, and writing in it |
| `board-edits.js` | Adding, removing, copying, a panel's changes, measured sizes, lighting a line |
| `board-agents.js` | Agents' changes, and the pointers that show where they work |
| `board-gestures.js` | The pointer and the wheel |
| `board-keys.js` | The keys |

- A part is a function that takes `board` and returns the functions other parts call. `board.js` adds them to `board`.
- A part takes the elements and lists by name at its top (`const {root,entries}=board`). They never change.
- What changes while the board is open (`nodes`, `view`, `tool`, `gesture` and the rest listed in `board.js`) is read and set as
  `board.nodes`, never taken by name: a name would keep the old value.
- A part's own function is called by its name; another part's as `board.sync()`.
- `board.js` makes the view before the tool bar, which holds the view's `fit`, and the pointer before the keys.
- `test/board-parts.test.mjs` fails when a part takes a name `board` does not hold, or uses one of these names on its own.

## Terminals

`term.html`, `term.js` and `term.css` show an agent's real session. `terminals.js` opens that page in a frame inside its
window. The host owns every terminal; the page only views it, and types only while it holds the input lease. xterm.js is a
pinned local copy in `vendor/xterm/`.

## Lines

Lines are kept to 160 characters, so a change shows as the line it is on. A statement too long for one line is broken
after a comma, a `?`, a `:` or an `&&`, and a block of statements has one to a line. A style rule too long for one line
opens on its own line, with its declarations on the lines below and its `}` alone. The few longer lines are single long
texts, patterns and test fixtures.

## Colours

A colour used in several places has a name at the top of `space.css`: `--ink`, `--soft` and `--body` for words, `--lit` and
`--on-lit` for what is chosen, `--white-7` and its like for white laid over the dark (the number is how much shows, in percent),
`--shade-40` and its like for shadows, `--well` for the dark a picture sits in. Colours used once or twice stay as numbers where
they are used. `term.css` belongs to the terminal's own page and has its own names. `test/styles.test.mjs` fails when a style uses
a name that has no value.

## Rules that a change could break

- A select's arrow is drawn with gradients: the page's content policy refuses pictures written into the CSS.
- A page Hotaru made, shown on his ground, is laid out six times larger than its place and scaled down by six (`.moon-face iframe`).
- A sleeping planet is dimmed with `opacity`, because its color is already a `filter`.

## Tests

```bash
node --test ui/test/*.cjs ui/test/*.mjs
```

The browser checks are in [`../demo/`](../demo/README.md). `python3 demo/demo_host.py` opens the page with simulated agents,
its own state and its own ports.
