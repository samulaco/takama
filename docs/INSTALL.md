# Install TAKAMA

Everything you make with it stays in a folder on your Mac.

There are two ways to run it. The **demo** needs nothing but Python and is the place to start. A **real studio** runs real agents on your own plans and takes one guided setup.

- [Get the code](#get-the-code)
- [Try the demo](#try-the-demo)
- [Before a real studio](#before-a-real-studio)
- [Run setup](#run-setup)
- [Sign in and start](#sign-in-and-start)
- [Your first project](#your-first-project)
- [Use a folder you already have](#use-a-folder-you-already-have)
- [Switch on Gemini](#switch-on-gemini)
- [If something is wrong](#if-something-is-wrong)
- [Update or remove it](#update-or-remove-it)

Real agents need a Mac.

## Get the code

On the repository's page choose **Code**, then clone it with the address shown there, or choose **Download ZIP** and unpack it. Open Terminal in that folder.

## Try the demo

```bash
python3 start.py
```

The page opens in your browser with three made-up projects and simulated agents. Nothing is installed, no account is used and nothing is spent. Press Ctrl-C in Terminal to stop it.

If the Mac says `python3` is missing, it offers to install Apple's command line tools. Accept, wait for it to finish and run the line again.

## Before a real studio

| You need | Where it comes from |
|---|---|
| [Homebrew](https://brew.sh) | Setup uses it to install `nats-server`, which carries messages between agents |
| [Node.js](https://nodejs.org) | Setup uses its `npm` to install the two command lines below. Homebrew installs it, as below |
| A Claude plan that includes Claude Code | Your own account |
| A ChatGPT plan that includes Codex | Your own account |

On a new Mac, in Terminal and in this order:

1. **Homebrew.** Paste the line from [brew.sh](https://brew.sh). It asks for your Mac's password. At the end, under **Next steps**, it prints lines to run: paste those too. They tell Terminal where `brew` is.
2. **Node.js.** Run `brew install node`. Node.js from its own website works too, but its `npm` may then not be allowed to install the command lines. [If something is wrong](#if-something-is-wrong) says what to do.

Both Claude Code and Codex are needed today, even if you mean to use one. [DEPENDENCIES.md](../DEPENDENCIES.md) lists everything, with what is optional.

## Run setup

```bash
python3 start.py --setup
```

It asks before each thing it installs, and it starts no agent. In order:

1. **Your first name**, and one line on what you do. Agents and the page will use them.
2. **Your home folder.** Press Enter for `TAKAMA` in your user folder, or type another place. Setup puts TAKAMA OS there: the rules, a note about you, a priorities note, fifteen personas, two templates and the folders. It never replaces a file that is already there.
3. **Your private folders.** `Me`, `Journal`, `Inbox`, `Archive` and a few more are private from the start. Add your own, separated by commas, for example `Finance, Clients/Contracts`. No agent can read them. Setup repeats what it added. It asks before it keeps a name that is not there yet, and it refuses a folder outside your home folder, because the list covers only what is inside.
4. **What is missing.** Answer `y` to install a piece: `nats-py` in an environment of TAKAMA's own, `nats-server`, Claude Code and Codex. Each command is shown first.

It ends with a list of what it found. Run it again at any time: press Enter to keep an answer. Your private folders are kept too.

## Sign in and start

Sign in to each command line once, in Terminal. If Terminal does not know the name, use the full path that setup's last line shows. Each opens its own sign-in. TAKAMA never sees your passwords and keeps no API keys.

```bash
claude
```

```bash
codex
```

Then start TAKAMA:

```bash
python3 start.py
```

The page opens in your browser. Keep the Terminal window open while you work. Ctrl-C there stops TAKAMA and its agents.

## Your first project

1. Fill in `Operations/Now.md` in your home folder: what matters this week. Main reads it.
2. On the page, choose **Main** and then **Start Main**. This is the first step that uses your plan.
3. In **Worlds**, choose **Open project**. Give a new project a name and a kind, and choose **Create**.
4. Open its conversation and choose **Request a lead**. The lead reads the project's note and proposes the first steps.

At most eight agents run at once and four in a project. Main is told to ask before it spends anything. The limits are in `charter.json`, in the settings folder setup names.

## Use a folder you already have

Type its path when setup asks for the home folder. This works for an Obsidian vault or any folder of notes you already keep. Setup adds only the files that are missing, so your own `AGENTS.md`, notes and templates stay as they are. Projects are read from its `Projects/` folder, one folder each.

Name your private folders in step 3 before you start any agent.

## Switch on Gemini

1. Install Google's Antigravity command line, `agy`, and sign in by running it once.
2. In `providers.json`, beside `start.py`, change `"enabled": false` to `"enabled": true` under `gemini`.
3. Start TAKAMA again. Gemini can then be chosen for a worker. It cannot be Main or a lead.

## Use another paid service for Hermes

Hermes can run Hotaru on a service you pay by use. It is set to DeepSeek.

1. In `providers.json`, beside `start.py`, change `service` under `hermes-hotaru`: its name, its address and the names Hermes uses for its key.
2. In `models` below it, list each model with its price in dollars for a million tokens, and put the one to start with in `default_model`. A model without a price is not offered, because the daily limit could not count it.
3. Put the key in the Hermes profile that `service` names, never in this file.
4. Start TAKAMA again.

The service must answer `/chat/completions`, as most do.

## If something is wrong

```bash
python3 start.py --check
```

This lists what TAKAMA needs, what it found, and how to get what is missing.

| What you see | What to do |
|---|---|
| "Another TAKAMA is running" | Close the other one first. Only one runs at a time |
| "TAKAMA is already running; opening it" | Nothing. The page opens again |
| Homebrew or npm is missing | Get it the way setup says, then run setup again |
| `command not found: brew` | Run the lines Homebrew printed under **Next steps** when you installed it, or open a new Terminal window if you did. Setup finds Homebrew without them |
| npm says `EACCES` or permission denied | Run `npm config set prefix ~/.local`, then run setup again. The command lines are then installed in your user folder |
| A brand is signed out | Menu, **Brands**, **Sign in**. Finish in Terminal, then choose **Check again** |
| "Open TAKAMA from the link the host printed" | Run `python3 start.py`. The page needs the key in the link it opens |
| The Mac will not open a `.command` file | It holds back files that were downloaded, as in a ZIP. Use the Terminal lines on this page. They do the same |

Not in the list? [Getting help](../README.md#getting-help) says how to report it.

## Update or remove it

**Update:** stop TAKAMA, get the new code and start again. Your home folder and settings are kept apart from the code. If you changed `providers.json`, make that change again.

**Remove:** stop TAKAMA and delete the code folder. In `~/Library/Application Support/TAKAMA`, delete `studio.json`, `studio`, `studio-settings` and `studio-venv`, and delete the folder `TAKAMA Code` beside it. Your home folder is yours: every note, project and conversation in it stays readable without TAKAMA.
