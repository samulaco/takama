# What TAKAMA needs

`python3 doctor.py` checks all of this on your Mac and says what to do about anything missing. `python3 start.py --setup` runs the same check and offers to install what it can, one question each, showing the command first.

## For the demo

| Needs | Why |
|---|---|
| Python 3.9 or later | Runs the host. The standard library is enough |
| A browser | Shows the page |

Nothing is installed and no account is used. It is made for macOS.

## For a real studio

| Needs | Why | How to get it |
|---|---|---|
| macOS | The Mac's sandbox (`/usr/bin/sandbox-exec`) keeps agents out of private folders | |
| Python 3.9 or later | Runs the host | Ships with Xcode's command line tools |
| `nats-py` 2.x | The one Python package the host imports, to carry messages to agents | Setup offers to install it into an environment of TAKAMA's own |
| `nats-server` | The local message server the host starts for itself, on a port of its own, with a password it makes | Setup offers `brew install nats-server`; or set `TAKAMA_NATS_BIN` |
| Claude Code (`claude`) | Runs Claude agents | Setup offers `npm install -g @anthropic-ai/claude-code`; sign in once yourself |
| Codex CLI (`codex`) | Runs Codex agents | Setup offers `npm install -g @openai/codex`; sign in once yourself |

**Versions.** TAKAMA relies on recent features of both command lines, such as Codex's permission profiles and Claude Code's background sessions. Use Codex 0.177 or later, and update both command lines before the first start. `python3 start.py --check` shows the versions it found and names a Codex older than that.

Both command-line tools are needed today, even to use one brand. Each uses the owner's own subscription. TAKAMA keeps no API keys.

## Optional

| Needs | Without it |
|---|---|
| Gemini's `agy` command | The Gemini brand is not offered |
| Chrome, Chromium or Edge | Agents cannot take a screenshot of a page they made |
| PyMuPDF | Replacing text in a PDF is switched off |
| ffmpeg | No video previews, and a canvas loads its pictures whole; the demo leaves out its video take |
| Node 20 or later | Only for running the page tests |
| `playwright-core` | Only for running the browser checks in `demo/` |

## Included in the repository

xterm.js 6.0.0 and its fit add-on 0.11.0, unchanged, under their MIT licenses in `ui/vendor/xterm`. The page uses no other library and has no build step. Fonts fall back to the system's.

## What it does not need

No database, no container, no cloud service, no account with TAKAMA, and no package manager for the page.
