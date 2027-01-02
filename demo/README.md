# TAKAMA demo kit

A rerunnable demo of the real host code and page over a throwaway vault, with simulated agents. It needs no
provider CLIs, no NATS server and no spending.

## Run it

```bash
python3 demo/demo_host.py
```

It prints the page link with its token, for example `http://127.0.0.1:7480/#k=robin_demo_rooms_viewer_0001`.

| Option | Default | What it does |
|---|---|---|
| `--root DIR` | a new temp folder | where the throwaway vault and the state go; never inside the vault |
| `--port`, `--viewer-port` | 7480, 7481 | the page and the viewer |

Stop it with Ctrl-C (or kill the process listening on 7480/7481); nothing else is started. Its temp folder stays until the Mac
clears it; the line `demo root:` names it, and you can delete it.

## The agents and limits

A project runs at most 4 AIs, as in the real host. The demo lifts the two limits that its seeded crews and a short
session would hit (8 AIs in all, 6 automatic starts an hour) in `demo_host.py`. The roster matches the real host: Claude
and Codex ready, Hermes present and paused, Gemini switched off in `providers.json` and
so not listed. Claude seats work from `work/` next to the throwaway vault instead of the code folder, and nothing is read
from or written to `~/.codex`.

## What is in it

| File | What it does |
|---|---|
| `fixture.py` | Builds the vault. Two projects of the same shape, **Night Ferry** and **Salt Flats**, and a third, **Paper Lanterns**, that has not started. Each has a brief and the film recipe, three poster versions, an HTML take, a short video take (when `ffmpeg` is on PATH), Markdown notes and four references. Everything is generated; nothing binary is committed |
| `demo_host.py` | The host. Claude, Codex and Hermes (paused) are simulated brand adapters. Each seeded project gets a PM, a designer and a writer. The seed adds a room history long enough to scroll, an assignment and a report (a side conversation and an item waiting on the PM), a decision for the owner, and a Titles room. Night Ferry's writer is held by the owner; Salt Flats' writer is paused by the budget |

Simulated agents answer the owner after a moment, in the thread they wrote in. A few words in their message make
them show a particular screen: `[demo:report]` (the designer files and reports a new poster
version), `[demo:fail]` (the agent marks itself failed), `[demo:propose]` (the PM proposes a crew
member), `[demo:needs]` (the PM reports and asks the owner something), `[demo:settled]` (it takes that back), `[demo:ask]` (the PM asks two of the crew something and nobody answers) and `[demo:elsewhere]` (the agent also posts in the Titles room). `[demo:pick]` makes the PM ask which of two posters to keep.

## Browser checks

| File | Covers |
|---|---|
| `studio-check.cjs`, `interaction-check.cjs` | The owner's page as a whole |
| `canvas-check.cjs`, `picture-check.cjs`, `writer-check.cjs` | The canvas, pictures, and Word and Markdown |
| `canvases-check.cjs` | Several canvases in a project, dated boards, moving work between canvases, and what a canvas loads |
| `commons-check.cjs`, `together-check.cjs` | Several agents and the owner on the same work |
| `main-check.cjs` | Main: its conversation, what the projects are doing, their files and its canvas |
| `group-check.cjs` | Group: its cards, answering on them, and writing to several projects |
| `notes-check.cjs` | Notes on a picture, a web page, a document and a board: sending them, the answer, and the project's list |
| `tools-check.cjs` | Usage and Terminals |
| `slash-check.cjs` | What a slash opens in a conversation, an agent's effort, what is left of its plan, compacting it, starting it fresh, and a request it takes back |
| `ask-check.cjs` | The notice when a terminal waits for a choice |
| `check_kit.cjs` | What they share: it starts the demo, opens its page, offers helpers (`call`, `until`, `shot`) and cleans up. `USUAL` lists what a check can change |

Each check starts its own demo and stops it, on free ports and in a temp folder that is deleted at the end. A failed step
prints what the page showed, keeps a picture of it and ends with exit code 1. The checks need Playwright on `NODE_PATH`; run them from the code folder, for example
`node demo/canvas-check.cjs`. `AKI_EVIDENCE=<folder>` keeps their screenshots, and `PYTHON_BIN` names the Python to use.
