# TAKAMA Aki · Owner API

> **Not a model API.** These are the local endpoints between TAKAMA's page and the TAKAMA host on the owner's Mac. Agents run as their own native CLI sessions (`claude`, `codex`, `agy`) and reach the host through their own tools, never through these endpoints.

**The owner** is the person who runs this copy of TAKAMA and holds its key. In stored records the owner's id is `robin`.

**How this file is kept.** It describes TAKAMA as it is now. A change to an endpoint, a field or a rule updates the matching section here in the same commit as the code; nothing is appended at the end.

## Contents

- [1. Serving and security](#1-serving-and-security): where the host listens, the owner's token, the checks on every request
- [2. Reads](#2-reads): `state` and every other `GET`, with their fields
- [3. The owner's actions](#3-the-owners-actions): every `POST`, grouped by what it acts on
- [4. TAKAMA's terminal](#4-takamas-terminal): the terminal routes and `agents/terminal.py`
- [5. The agents' side](#5-the-agents-side): the agent channel, and the agent tools that change what the owner sees
- [6. Rules the host keeps](#6-rules-the-host-keeps): privacy, the charter, seats, messages, takes, files
- [7. The page's data source](#7-the-pages-data-source): `ui/api.js`
- [8. Known limits](#8-known-limits): what TAKAMA does not hold or count

## 1. Serving and security

- **One address.** The host serves the page and the API on `127.0.0.1:7387` and nothing else. A demo or test host may use other ports and its own state folder (`TAKAMA_DESK_FOLDER` keeps its desk apart from the owner's).
- **Host and Origin checks.** A request whose `Host` is not `127.0.0.1:<port>` or `localhost:<port>` gets `403` (DNS-rebinding guard). A browser `POST` under `/api/owner/` with an `Origin` must come from that same address, or `403`. No CORS headers are ever sent.
- **The owner's token.**
  - The host writes it to `<state>/owner-token` (mode 0600, outside the vault) and opens `http://127.0.0.1:7387/#k=<token>`.
  - The page reads `k` from the fragment (never sent to a server), keeps it in `sessionStorage` (`takama.k`) and removes the fragment.
  - Every `/api/owner/*` call sends `Authorization: Bearer <token>`. Without it: `401`, and the page says "Open TAKAMA from the link the host printed".
  - Agents have their own tokens, which reach only `/api/tool/<name>` (their tools), `/api/signal/*` and `/api/agent/*`. No agent can call an owner action.
- **Static files.** `GET /` serves `ui/space.html`; `GET /<file>` serves `ui/` only (no `..`, absolute paths or dotfiles), types `html css js png md`, else `404`. Static replies carry `Cache-Control: no-store`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer` and `Content-Security-Policy: default-src 'self'; img-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'`.
- **Replies.** JSON with `Cache-Control: no-store`. Bodies up to 64 KB, except `upload` (200 MB). Errors are `{"error": "<a sentence for Robin>"}`. Every action returns `{"result": <its result>, "state": <the same as GET /api/owner/state>}`, so the page re-renders at once, and is recorded in `activity`.
- **The same answer again.** A read that carries `If-None-Match` gets an `ETag` with its answer: a short name made from the answer without its `now`. When the request names the answer the host would give, the reply is `304` with no body. The page does this for the reads it repeats (`state`, `group`, `wall`, and a conversation read whole) and keeps the last dozen answers in memory; on `304` it reads the kept one again, so that answer's `now` is from when it was sent. A read without the header is answered whole.

## 2. Reads

### `GET /api/owner/state`

The snapshot the page renders from.

| Field | What it holds |
|---|---|
| `version`, `now` | Format version (3) and the host's time |
| `desk`, `main` | Main's conversation with the owner, and Main's agent id (or null) |
| `worlds` | Open worlds (closed ones are left out): `{id, name, folder, planet, color, parent, state, handoff, cleanup}`. `cleanup` is `{since, after}` when the vault's state script (`Operations/Scripts/project_state.py --json`) calls a clean-up of the folder due: the day of the checkpoint and what it was (`handoff`, `marked Complete`). Otherwise null, also when the script is missing or fails. The host reads the script again every five minutes, in the background, and never runs it while it lies in a folder given to an agent |
| `agents` | Every seat: see below |
| `needs` | What waits on the owner, in order: launch cards, then decisions addressed to the owner from any conversation, then Main or a project's lead that stopped after an error (kind `failed`, with `why` and `at`) and held seats (a worker the owner paused is left out: he resumes it on the page), then questions between agents that nobody answered, then Hotaru when he is meant to be awake and can't be reached, then terminals that wait for a choice (kind `terminal`, with `asked`, `options` and `at`: see section 4). Each `{kind: launch\|decision\|report_need\|held\|unanswered\|away\|terminal, entry, thread, agent, world, title}`. `world` is the project it is about, also when TAKAMA or Main asks. A `report_need` comes after the decisions: its `entry` is the report and its `title` is what the report says it needs from the owner. It stays until the owner answers or dismisses the report, or the same agent sends a newer report with a need |
| `reports` | The newest 50 reports to the owner and to Main, newest first: `{entry, thread, agent, agent_name, world, to, title, at, status, needs}`, `needs` the open need text or null, `status` `unread` (until the owner opens it), `read`, `changes` or `answered` (see `report_read`, `report_answer`; a report an older version accepted reads as `read`) |
| `reports_unread` | How many reports of every age are `unread` |
| `launches` | Launch requests: `{id, revision, status: proposed\|launching\|launched\|failed\|declined, proposer, proposer_name, role, name, world, parent, provider, model, grant, task, agent, error, approved_by, card_note}`. `card_note` is a one-line cost note for the card (Hermes: up to 3 calls for the task), else null |
| `desk_last` | The newest line of Main's conversation, `{last_seq, last_at, last_from, last_by, last_text, incoming_count}`, or null when it has none |
| `rooms` | `{id, world, title, kind: project\|work\|direct, lead, members, mode: lead\|takes\|crit, paused, project, last_seq, last_at, last_from, last_by, last_text, incoming_count}`; `last_text` is the newest line not written by TAKAMA itself, as one plain line of at most 140 characters (empty when there is none), and `last_by` is who wrote it |
| `incoming_count` within rooms and desk_last | Number of messages to the owner or broadcast, excluding the owner and system notices. The page compares this with the visible chat’s local read position. |
| `activity` | The newest 40 lines, newest last (the host keeps 500). Who did what, never message text. A line may carry `op`, a file change the owner can undo |
| `plan_usage` | Each provider maps to a fresh reading or null. A reading has Unix timestamp `at` and available `five_hour` and `seven_day` windows with percentage `used` and optional Unix `resets_at`. `models` has the weekly limits of single models, each with `name`, `used` and `resets_at`. Each brand's own program is asked without a model call (`plan_limits` in `agents/providers.py`), every 3 minutes while an agent runs on it and every 14 minutes otherwise. Between two answers a Claude agent's status line adds its last reply. `GET /api/owner/plans` asks again at once, at most every 20 seconds; the answer shows in the next state. |
| `roster` | Per brand: `{provider, label, cost: included\|pay-per-use, strengths, kits, default_model, models, ready, detail, no_card, version, checked, signin, update: terminal\|app\|null}`. The brand for Hotaru alone (role `resident`) also has `money: {spent, limit, left, until}`, in dollars for today; agents never see it on their roster |
| `vault` | `{name, roots}`: the vault's name and top-level folders, so the page can open paths seats write (with spaces, and `obsidian://` or `file://` links to this vault) |
| `notes` | For each project, its notes that are not done: `{<world>: {draft, sent, answered}}` |
| `file_ops` | File changes Main made for the owner that he can still undo: `{id, kind: move\|trash, from, to, by, at}` |
| `viewer_port` | The viewer's port |
| `live` | How many agents run: `{working, awake, alive, cap, per_world: {<world or "desk">: {working, awake, alive, cap}}, starts_this_hour, starts_cap, next_start_at}`. `working` are in a turn now; `awake` have a live process; `alive` count against the caps, those asleep included (`cap` in all, a per-project cap in each `per_world` entry); `next_start_at` is an ISO time, set only when this hour's automatic starts are used up, else null. |

**A world.** `state` is the first that applies of `needs`, `attached`, `running`, `idle`, `none` (no seats). `planet` is the world's own, or a stable pick from the six in `ui/assets/`. `color` is one of blue, teal, green, gold, orange, red, pink or violet, stable per world until the owner picks one. `parent` is the world it sits inside (one level), or null. `handoff` is `{updated_at, line}` from the first plain line of its `TAKAMA/handoff.md`.

**A seat** (`agents[]`): `{id, name, role: main|pm|worker, world, parent, provider, model, effort, state, activity, session, grant, hold, preset, handoff, context, wakes, queued, error, doing, viewing}`.

- `asleep`: true when a waiting seat (`idle` or `held`) has a saved session but no live process; a message wakes it in the same conversation. The host looks every 5 seconds (Claude: `claude agents --json`; Codex has a process only during a turn), and says false when it cannot tell. The page says "asleep" for this and for `resting`.
- `state`, the first that applies: `retired` (its world was closed), `failed`, `resting` (no session; a message wakes it from its handoff), `held`, `attached` (the owner is in its terminal; `background` when that view closed and the runtime goes on), `running`, `launching`, `idle`.
- `asks`: true while a program in the seat's terminal waits for the owner's choice (section 4).
- `hold` (only while held): `robin`, `budget` (its conversation hit the loop budget) or `review` (an uncertain run).
- `grant` is the vault-relative folders it may write, or null for read-only. `compacting` is true from the owner's Compact until the seat rests or keeps its conversation. `wakes` is false when the owner stopped it himself. `queued` says why a resting seat the owner wrote to has not started yet (the limit that was reached), else null: the host starts it when a place is free. `limit` is when the usage limit it waits for lifts, else null. `context` is how full its context was after its last turn: `{tokens, window, measured_at, estimate, stale?, window_reported?}` or null (`measured_at` is Unix seconds; `estimate` is true for the Claude fallback window, and `window_reported` identifies a fresh session-matched Claude window; `stale` when the seat's latest turn went unmeasured). `handoff` is `{path, written_at, behind}` for a seat that keeps a handoff file, else null: `written_at` is the file's modified time (null if never written) and `behind` is true when the seat has written several thread entries since. `error` says in words why it failed. `doing` is `{text, at}` (its current step) while it runs.
- The host never calls a provider CLI per request; it may cache status and refresh it at most every 5 s.

### Other reads

| Route | Returns |
|---|---|
| `GET /api/owner/threads?world=` | The world's conversations, newest first: `{id, title, world, participants, entries, last_at, open}`; `open` lists unanswered decisions and reports, each with `entry, kind, from, from_name, for_robin, to_names, title, at` |
| `GET /api/owner/thread/<id>?since=` | `{thread: {id, title, world, participants, path, room?}, entries, side?}`. Entries after `since`, or all. The owner reads any conversation without joining it |
| `GET /api/owner/projects` | Folders Main can open: projects directly in `Projects/` or one category folder down, with their same-name note, plus direct sub-projects with their `parent` and `Inbox`. Category folders do not create worlds. `{folder, name, world, parent?}` |
| `GET /api/owner/providers` | Brands this host can start, with their models `[{id, label, older?, efforts?}]`, where `efforts` are the effort levels a model takes, `[{id, about?}]`. A brand's own `efforts` are those all its models take, for an agent whose brand chooses the model. Claude and Codex list their own (`Provider.models`: Claude's opening handshake, `codex debug models`; neither calls a model), asked again when the answer is ten minutes old; a brand that does not answer keeps its last list, or shows the names in `providers.json`. `opus` and the like are the newest of their kind. Any model name the brand accepts works |
| `GET /api/owner/skills?agent=` | The vault's skills that agent may open, for the `/` menu: `{skills: [{name, path, about}]}`, from each `Skills/*/SKILL.md` and its `description`. Empty for a brand that opens no files |
| `GET /api/owner/templates` | Project templates `[{id, label, recipe, …}]` |
| `GET /api/owner/project?world=` | `{world, name, folder, note, brief, summary, template, references, takes, rooms, project_room, look, workers, reports}`. `workers` is the project's workers, see [Workers](#workers). `look` is `{exists, source}` for the project's `Look.md` (`source` is its Kibun Source line, see [Set the look from Kibun](#set-the-look-from-kibun)). `takes` are the latest 8, grouped by version |
| `GET /api/owner/cleanup?world=` | The clean-up due for one project, read now: `{world, due, steps, task}`. `due` is `{since, after}` or null, `steps` the vault note the script names, `task` the words for the project's lead: why it is due, that no file is deleted or moved, then that note's text as it reads now. `task` is null when the note is private, outside the vault or unreadable. Only reads: the page puts `task` in the write box and the owner sends it |
| `GET /api/owner/context?agent=` | How full one agent's conversation is: `{agent, used, window, tokens, cached}` in tokens. `used` and `window` are now, `tokens` and `cached` what its session used so far; each is null when its CLI reports none. Only usage numbers are read from the CLI's session log, never text |
| `GET /api/owner/group?world=` | Main Group's cards and lines, see [Group](#group). `world` also tells that project's words whole, with what came before in it |
| `GET /api/owner/wall?world=` | The project wall: `{world, items, total, partial}`, newest first, at most 60 items (`&limit=` up to 400). An item is `{path, name, kind, group, versions, modified, by, take, source}`: one per file, or one per set of `-v1`, `-v2` versions. `source` is `reference`, `generated` (an agent made it) or `file`; `take` is `{label, status}` or null. Pictures, video, audio, PDFs, pages, 3D models and notes only: code folders, TAKAMA's own files (held takes included), links and projects inside this one are left out. `partial` means the folder was too large to read whole |
| `GET /api/owner/files?path=` | A folder listing, newest first, without hidden or protected entries |
| `GET /api/owner/file?path=` · `/info?path=` | A text or Markdown file with its text, or a file's facts. Both add `maker` (`{agent, name, thread}`, or the maker of earlier versions), `world`, and `take` when the file is a take |
| `GET /api/owner/resolve?link=&near=` | An Obsidian-style link resolved to a path |

**Entries.** `{id, seq, from, from_name, to, kind: message|decision|report|assignment|acceptance|changes|answer, reply_to, at, text, …}`.

- A `decision` carries `options`, and `option_picks` when an option picks a take: `{label, path}` or null for each option. `status` is `answered` once the owner answered, `taken_back` when the agent no longer needs it (`take_back`), else `open`. An entry that takes a request back has `settles: true` and names it in `reply_to`.
- A `report` carries `receipts` (`{path, exists, bytes, modified, folder?}`, checked when posted; a path through a link is refused). `status` is `accepted` or `changes` once the owner replied, else `open`. A report to the owner may carry `needs` (one line, up to 200 characters, set by the agent's `needs` argument to `report`); the entry then also has `needs_open`, true while that need still waits on the owner. A report to a parent never carries `needs`: its text ends "Needs from the owner: ..." instead.
- In a room, `thread.room` is `{kind, lead, paused, budget}`. `budget.lowest` is the member with the fewest automatic turns left. `side` lists the agents' own exchanges in the room's project, one line each. A room saved by an older version may also hold `mode`, `round` and `loop`; they are ignored.
- Agents' messages to each other fold into one line on the page; the owner can open them.

**A take** (in `file`, `info`): `{id, label, status: open|picked, world, path, parents, children}`. `parents` and `children` are the takes it came from and those made from it.

## 3. The owner's actions

All are `POST /api/owner/<action>` with a JSON body, unless a path is shown.

### Messages, decisions and picks

| Action | Body | Does |
|---|---|---|
| `post` | `{thread, text, reply_to?, attachments?, about?}` | Posts to any conversation; the owner joins it on his first post. In a room, recipients are @mentions, then @everyone, then a reply's author, then the lead. Up to 20 attachments (files, image regions, moments, passages) |
| `decide` | `{entry, option, reason?}` | `option` is an index or the exact text (refused when two read the same). Posts an `answer` to the asker, with "Why: <reason>". Picks the take the option names explicitly. With `option` **null** ("Something else…") the owner answers in his own words, given as `reason` (required then): the answer reads "In my own words: <reason>", records `choice: null`, picks nothing, saves no standing rule and runs no action. `409` if answered |
| `report_read` | `{entry, earlier?}` | Marks a report read; with `earlier: true` also the same agent's older reports that ask for nothing. Opening it again changes nothing. Returns `{entry, status}` |
| `report_answer` | `{entry, text}` | The owner answers a report in its thread, to its maker, who is woken; the report counts as read and its status becomes `answered`. Works with or without a need. Returns `{entry, status, answer}`; `409` if the report already has an answer or a request for changes; `400` for empty text |
| `question` | `{entry, do, text?}` | A question one agent asked another and nobody answered (`needs` kind `unanswered`, which also carries `text`, `at`, `asked`, `asked_names`, `reminded` and `why`). `do` is `answer` (posts `text` to the asker), `again` (reminds the asked agent and starts the wait over) or `drop` (tells the asker to go on without it). Returns `{entry, open}`; `409` if it was answered meanwhile |
| `report_dismiss` | `{entry}` | Closes the report's need without sending anything; the report counts as read. Repeating it changes nothing. Returns `{entry, status}` |
| `changes` | `{entry, text}` | Asks the report's maker for changes; the report's status becomes `changes`. `409` if the report already has a reply |
| `reports` | `{world?, before?, limit?}` | One page of reports **with their text**, newest first: each `{entry, thread, agent, agent_name, world, to, title, at, status, text, receipts}`. `world` is a project id or `"desk"` (Main's own); `before` is the last `entry` of the previous page; `limit` is 1–200 (default 50). Returns `{reports, more, unread}`, where `unread` counts the filtered list. The project read carries the first page as `reports` |
| `note` | `{path, text, about, to?}` | The owner's note on a file. Goes to its maker in the project room, else the maker's report conversation, else the project room. `to` may name someone else in the file's project. When the maker stopped after an error or its project was closed, the project's lead gets it with a line saying whose file it is; `409` when there is no lead to take it |
| `announce` | `{world, refs, thread?, text?}` | One line in the project room for the lead about new references |

### Group

One card for each open project and one for Main (`studio/group.py`, `server/cards.py`). The cards read what is already kept and cost no agent a turn.

- `GET /api/owner/group` returns `{thread, cards, said, heard, notes, since}`: Group's own conversation, the cards (each with `earlier`, its last twelve settled items: reports he read, questions he answered, each with `answer` and `answered` when he wrote one, and the agents' lines he saw or replied to in the chat), `heard` (Main's last twelve lines there, as items), the owner's last thirty lines there as `{entry, at, to, text, re, quote}` (`to` lists `desk` and the projects it went to; `re` is the entry it replies to and `quote` that entry's `{world, text}`). An item has `more` when its words are longer than what is shown; `?world=` gives them as `full`, his last three notes, and what changed since the owner last looked. A card is `{world, name, lead, section: needs|new|work|quiet, busy, thread, items, state, waits, queued}`: its first item is the one thing to show, `needs` first, then what is new, then what is at work. `queued` lists its agents that the owner wrote to and that start when a place is free; a card with one is at work.
- `since` is `{at, projects}`, `at` the Unix time the last look ended. A project where something happened is `{world, name, done, answered, made, main}`: `done`, `answered` and `made` are `{count, last}` (things finished in its ledger, notes an agent answered, files handed in by reports that have no card); `main` is `{text, at, pm, answer}`, the last thing Main wrote to its PM, or null. The page sends `here=1` while the owner is at Group; a new look begins after 30 minutes away.

| Action | Body | Does |
|---|---|---|
| `group_post` | `{text, projects?, main?, about?, reply?}` | Each project named gets its own copy in its own conversation, sent to its lead alone, so none reads who else was written to. `main: true` posts in Group's own conversation, where Main answers; `about` names the card the owner was looking at. With neither, the line stays as the owner's note and wakes nobody. Every target is checked before anything is sent: `409` when one has no lead. `reply` is the entry the line answers: the copy that goes to whoever wrote it says which message, and that message stays in the chat |
| `seen` | `{thread, seq, entry?}` | The owner has read this conversation up to `seq`, so it is no longer news. `entry` is the agent's line he saw in Main Group: it stays in the chat |
| `start_again` | `{agent}` | A project's failed lead gets a fresh session from its handoff, with its access, its workers and the messages that wait for it. `{restarted}`. `409` if it has not failed, or when the charter's caps refuse the start. Main starts with `main` |

### Workers

A worker is a seat with role `worker`. These five actions are the owner's alone (the owner token; a seat token gets `401`) and reach workers only (`400` "is not a worker" for a PM or Main; use `stop` for those). A PM reaches the same things through its own tools (see [5. The agents' side](#5-the-agents-side)), scoped to its project.

| Action | Body | Does |
|---|---|---|
| `worker_peek` | `{agent}` | Read-only: `{worker, state, status, stuck, now, report, activity[]}` in at most 2,000 characters (last status line, last report, the last few activity lines) |
| `ledger` | `{world}` | Read only. The project's plan: `{world, open, recent_done, counts, run}`. `open` is oldest first, `recent_done` the last five finished; each item is `{id, text, status, evidence, note, by, updated_at}` with `status` open, doing, ready, done or dropped |
| `worker_pause` · `worker_resume` | `{agent}` | Holds the worker (nothing wakes it) and releases it. Resume also clears an uncertain last turn, as Release does. `409` if it is not paused |
| `worker_stop` | `{agent, reason?}` | Ends the worker's session; its files stay and only the owner's own message wakes it. `{stopped}` |
| `worker_restart` | `{agent}` | A fresh session with the same task (from its launch request) and grant, clearing a failure or hold. `{restarted}`. `409` when the charter's caps refuse the start |

**`workers`** in the project read: `[{id, name, role, provider, model, state, status, stuck, cost}]`. `role` is the seat's persona (or `worker`). `state` is `starting|working|idle|paused|held|stuck|resting|failed`. `status` is the worker's latest line `{kind: working|blocked|done|failed, text, at, age_s}` or null; `done` keeps up to four lines (paths, then a three-line summary), the others one line of at most 200 characters. `stuck` is what the worker was waiting for (`"no first sign of life within 10 minutes"`) or null. `cost` is `{tokens, cached, note}` of its current session (`tokens` is null with a `note` when its brand reports none). Limits (`workers.LIMITS`, one place): 3 minutes to start (or a held, uncertain last turn), 10 minutes to a first sign of life once asked, 20 minutes of silence after that. A worker's `report` counts as its `done`.

### Main and seats

| Action | Body | Does |
|---|---|---|
| `main` | `{provider, model?, effort?}` | Starts Main (Claude or Codex) in the hidden world `desk` (`Operations/TAKAMA Desk`). Returns once registered; the start runs in the background. `409` while a Main is live |
| `launch_approve` · `launch_change` · `launch_decline` | `{request, revision}` (+ `changes`) | Answers a launch card. Approve is idempotent; change makes a new revision; a stale revision is `409` |
| `lead` | `{world, provider, model?}` | The owner asks for a PM for a world ("Ask for a PM"). It still waits on a card, so he approves its folders and task. It is named "<World> PM" |
| `stop` | `{agent}` | Stops the seat's terminal and session; it rests. During a start it stops as soon as the start returns (`starting: true`). `409` with the reason if it cannot |
| `handoff_ask` | `{agent, compact?}` | Asks a running seat (Main, a PM or a worker that keeps a handoff file) to update its handoff now, as a TAKAMA line in its home conversation. With `compact: true` the seat then rests, however full its context is, and its next message starts a fresh session from that handoff. It rests only once the file is written; after 5 minutes without that, nothing changes. A line in the conversation says how it ended. `409` if the seat is resting or failed, and for `compact` also while it works, is paused or is being compacted; `400` if it keeps no handoff file. Returns the new `state` |
| `release` · `hold` | `{agent}` | Releases a held seat (and grants loop headroom), or holds one until released |
| `seat` | `{agent, provider, model?, effort?}` | Moves a resting seat to another brand, model or effort (left out: the brand's own default; `400` for a level the model does not take); it keeps its role, access and handoff |
| `seat_rename` | `{agent, name}` | Unique among working seats. The owner, everyone and TAKAMA are reserved, and Main for any other seat. A renamed Main still answers to @Main |
| `terminal` | `{agent}` | Opens the seat in macOS Terminal with its own launch flags. `409` without a session |
| `close` | `{stop_sessions: true\|false}` | Closes TAKAMA. `true` rests every seat; `false` leaves sessions running, and the next start stops those that are idle. No default. Returns `{closing, stopped, failed, interrupted}`; the host exits about 0.5 s later. Ctrl-C acts like `false` |

### Worlds and rooms

| Action | Body | Does |
|---|---|---|
| `worlds` | `{name, about?, template?, lead?}` | Creates `Projects/<name>/<name>.md` from `Templates/Project.md` and opens it. Never overwrites; `409` if the name exists in any letter case |
| `worlds` | `{folder, template?, lead?}` | Opens a listed folder as a world (a sub-project nests in its project's world). `409` if already open |
| `world_edit` | `{world, changes: {name?, parent?, planet?, color?}}` | Renames, nests (one level) or un-nests, recolours |
| `world_close` | `{world}` | Stops and retires its seats; its folder and conversations stay. Sub-worlds move to the top |
| `rooms` | `{world, title, members, lead?, mode?}` | A new room |
| `room` | `{thread, title?, lead?, members?, paused?}` | Room settings. Resuming wakes only current members |
| `direct` | `{agent}` | The owner's direct room with a seat (Main's is the desk) |

### Files and references

| Action | Body | Does |
|---|---|---|
| `POST /api/owner/upload?world=&name=&source=&note=` | the raw file | Files a dropped reference by the project's rule: never overwrites, deduplicated by SHA-256 (`duplicate: true`) |
| `ref_link` | `{world, url, note?}` | Records a web link without downloading it |
| `ref_undo` · `ref_move` | `{ref}` · `{ref, folder}` | Puts a just-filed reference in the Trash, or refiles it in the same project |
| `file_undo` | `{op}` | Undoes a move or Trash that Main made for the owner. Both ends are checked again. For a copy, puts the copy (only the thing the copy made, by its identity) in the Trash; the original is never touched |
| `reveal` | `{path}` | Show in Finder: selects a vault file or folder in Finder with `/usr/bin/open -R` (an argument list, never a shell). Resolved by the viewer's rule (inside the vault, visible, not protected, existing); links refused. It never opens or runs the file. Owner only; no seat has it |
| `view` | `{path, scripts}` | A short-lived key for the file's folder: `{key, url, port, kind, versions, maker, world, …}`. The viewer serves it at `http://127.0.0.1:<viewer_port>/v/<key>/<file>`. With `?small`, a picture or a video's first look comes as a small copy; where none can be made, the picture comes whole and a video answers 204 |

### Boards and writing

| Call | Body | Does |
|---|---|---|
| `POST /api/owner/media_helper` | `{path, kind: folder or movie, provider: claude or codex, goal}` | Create a pending worker card under the active project lead. Requires a visible movie or a folder of more than 12 visible stills. A Koma request starts unchecked. No automatic start. |
| `GET /api/owner/space?world=&board=` | | One board. Without `board` it is the project's first canvas (`desk` for Main); `<world>/c2` and so on are its other canvases, and a conversation's id is its own stage. Also returns `board` and `canvases`. Returns revision, nodes, history, states, agents_edit, profiles and experiments. Each state lists id, name, timestamp, source revision, object count and recovery flag. Each canvas has its `revision`. With `&since=N` a matching board revision returns `unchanged: true` and `canvases`. Omit since to refresh other state. |
| `POST /api/owner/space` | `{world, revision, nodes}` | Saves the board. A node of kind `section` is a dated board: `title`, `at` (when it was started), and a frame that holds whatever has its middle in it. Intervening agent edits within retained history merge with owner edits. An intervening save from another owner page is a conflict. |
| `POST /api/owner/space` | `{world, board, revision, state: {save: name}}` | Keep a named layout beyond revision pruning. Up to 100 unique names per board. The current revision must match. |
| `POST /api/owner/space` | `{world, board, revision, state: {restore: id}}` | Restore on the same board at its current revision. A changed layout creates a revision and a recovery state containing the displaced layout. |
| `POST /api/owner/space` | any of these with `board` | Acts on that board |
| `POST /api/owner/space` | `{world, canvas: {id?, name?, closed?}}` | Adds, renames, closes or reopens a canvas. Closing keeps it. |
| `POST /api/owner/space` | `{world, canvas: {id, way, name}}` | Copies a canvas to try the callout `way`, one an agent saw differently. One open copy per callout. |
| `POST /api/owner/space` | `{world, canvas: {id, take}}` | Ends a copy: `true` merges it into the first canvas, `false` keeps the first. The copy closes and the callout is settled either way. |
| `POST /api/owner/space` | `{world, board?, past: true}` | Read only. `{start, steps}`: up to 50 revisions, each with `changed`, `order` when it moved, and the agent and note. |
| `POST /api/owner/space` | `{world, board, view, taken}` | What is on the owner's screen and which parts are covered, so an agent can place work in sight. Kept in memory for three minutes, never saved. |
| `POST /api/owner/space` | `{world, profile: {agent, restore}}` | Brings an agent's earlier form back as a new version |
| `POST /api/owner/space` | `{world, undo}` | Reverses a particular agent revision, preserving subsequent changes |
| `POST /api/owner/space` | `{world, agents}` or `{world, asking}` | Set agent editing with a boolean, or identify up to 40 selected objects by ID for an agent |
| `POST /api/owner/space` | `{world, revision, restore}` | Brings back an earlier revision as a new one |
| `POST /api/owner/space` | `{world, experiment, status, reason?}` | Marks a proposal `kept`, `dismissed` or `open`. Keep saves the board first. The agent can receive feedback on the next exploration. |
| `POST /api/owner/explore` | `{playground:true}` plus at most one of `on` (idle, boolean), `at_start` (launch, boolean), `seed` (up to 300 characters) or `run` (hermes or codex) | Owner-only. Returns the pair’s UTC day, usage, availability, studies, schedule, whether a launch turn is pending, `hermes` (the service, model, key name and profile behind the Hermes seat), and `balance` (that seat’s DeepSeek API balance `{currency, total, granted, topped_up, available}`, or null when it can’t be read). Enable launch to queue one automatic turn on the next host start. Disable launch to cancel a pending turn. Run reserves a turn before dispatch and returns without waiting for completion. |
| `POST /api/owner/explore` | `{commons: {}}` or one of `open`, `share`, `reply`, `change`, `settle`, `remove`, `invite` | The Commons. `invite: {piece, agents, apart}` asks up to 5 agents and requests one turn from each. Nobody is asked unless all can come. |
| `POST /api/owner/explore` | `{agreed: {world}}` plus at most one of `add`, `change`, `accept`, `keep`, `end`, `back`, `remove` | What a project agreed. Returns `{world, items}`. |
| `POST /api/owner/explore` | `{views: {}}`, or `{views: {agent}}` plus at most one of `tell`, `change`, `free`, `end`, `back`, `remove` | How agents see the work. `change` makes a line the owner's words, `free` gives it back to the agent. |
| `POST /api/owner/explore` | `{waiting: true}` | Read only. Suggestions, doubts and unsettled differences, newest first, up to 24. |
| `POST /api/owner/explore` | `{resident: true}`, `{resident: "hotaru", awake}` or `{resident: "hotaru", provider, model, effort?}` | Hotaru. The first only reads: why he is awake or not, energy, what he made, his questions and taste. `awake: true` starts him on his brand's plan; `false` lets him rest after what he is doing. The third picks the brand he thinks with. `{resident: "hotaru", daily}` sets the most he may use in a day on a brand paid by use, in dollars up to 20; the view then has `money: {spent, limit}`. Also `{resident: "hotaru", home: true}` (makes his folder, so a gift can wait there), `{…, gift: refId, at: [x, y]}` (where an uploaded gift lies on the 640×560 moon) and `{…, take_back: changeId}` (undoes a change to his lines; refused if he changed that line again). Once he has a folder the view adds `quiet`, `likes` (with `times`, `days`, `faded`), `lines`, `changes` and `gifts` (with `looked`, `used`), `record` (the list of every version, or null) and `pictures` (`{his file: newest picture}`). `mind.needs` are discovery, surprise, range and social; `mind.bored` is `{level, of: [{kind, key, what, times}]}` and `mind.interests` a list of `{kind, what, days, last, level, path, faded}`. `notes` are the notes he left, `{id, at, text, path, read, away}`; `{resident: "hotaru", notes: "read"}` marks them read and `{…, note: id, away}` puts one away or brings it back. `{resident: "trail", before?}` answers `{lines, more}`: his line of thought, up to 120 lines, oldest first, each with `kind`, `what` and `at`. `why` can also be `hearing Robin`: an unread message from the owner holds his own time for up to 30 minutes. |
| `POST /api/owner/explore` | `{overview: {world}}` plus at most one of `write`, `keep`, `move`, `remove`, `undo`, `mood` | A project's page. `undo` takes the `step` last seen, so it never takes back something newer. |
| `POST /api/owner/explore` | `{agent, inspiration:true, page?}` | Zero-based pages of 18 references with provenance, visible pins, interests, skills and enabled IDs. |
| `POST /api/owner/explore` | `{agent, pin, reason?}`, `{agent, unpin}` or `{agent, skills}` | Use a visible path or the list of enabled skill IDs. No turn is requested. Only the owner can change an owner pin. |
| `POST /api/owner/explore` | `{agent, now:true}` or `{agent, on, every, per_day}` | Request one exploration or set an opt-in schedule in minutes (30–1440) with a daily limit (1–12). Returns `{explorers}`. Runs consume provider usage. |
| `GET /api/owner/pdf?path=` | | Returns path, hash and page sizes. Add a zero-based `page` with `width` (200–2400) for a base64 PNG or JSON `rect` for text in that area. Rectangles use fractions of page width and height from the top left. Text lookup also returns `edit` and `reason`. A supported selection returns `edit: {text, rect, font, size, color, bold, italic}`. |
| `POST /api/owner/pdf` | `{path, hash, marks}` | Saves pen, highlight, note and replace marks to a new version and returns a summary. A replace mark sends the selected `rect`, its original words as `original`, the replacement `text`, `color` and zero-based `page`. The host rechecks the original words and geometry, then replaces the text in the new file. Legacy retype marks still save as visual covers. |
| `GET /api/owner/picture?path=` | | `{path, hash, type, data}` for a PNG, JPEG or WebP up to 40 MB, as base64 |
| `POST /api/owner/picture` | `{path, hash, data}` | Saves an edited picture as the next `-vN` beside it. The bytes must be a real PNG, JPEG or WebP. A see-through edit of a JPEG becomes a `.png`. |
| `GET /api/owner/document?path=` | | A `.docx`'s paragraphs as `{path, hash, blocks}`: each block has `id`, `style` (`text`, `h1`–`h6`, `title`, `list`), `align`, `runs` (words with `b i u s size color mark`), an optional `table` place, and `locked` with a plain `why` when it holds a picture, field, link, footnote, equation, tracked change or content control. |
| `POST /api/owner/document` | `{path, hash, changes}` | Saves `{id, runs}`, `{id, style}`, `{id, remove}` and `{after, runs, style}` changes to a `.docx` as the next `-vN` beside it. Only changed paragraphs are rewritten; every other part stays byte for byte. Locked paragraphs, macro or password files, oversized or bomb-like zips and a changed `hash` are refused. |
| `POST /api/owner/revise` | `{path, text, hash}` | Saves an edited `.md`, `.markdown` or `.txt` in an open project as the next `-vN` beside it. The original is never written, and a changed `hash` is refused |

Space, PDF and writing saves accept up to 2 MiB. These routes and Explore return the result directly. The host checks the owner key for every request.

### Notes on files and boards

The owner's notes (`server/owner_notes.py`, `work/annotations.py`). A `path` is a vault path that is not hidden or protected, or `board:<board>` for a board. A note is a **draft** the host keeps until it is sent, and an agent sees it only in the message it is sent in.

| Action | Body | Does |
|---|---|---|
| `annotations` | `{path, text?}` | The notes on it in order: `{path, hash, kinds, comments, drafts}`. `hash` is the file's current version; `kinds` are the kinds it takes: `text` for Markdown and text, `pin` and `region` for an image, `page` for a web page, `board` for a board, and `file` for any file. `text` is the plain text the page shows, up to 60,000 characters, else the host reads the file; a note on words is found again by its quote and the words either side. Each note is `{id, path, world, hash, author, kind, n, anchor, text, status, lost, created, sent, batch, to, to_names, thread, replies}` plus `range` (start and end in the plain text, or null) and `current` (made on this version). `status` is `draft`, `sent`, `answered`, `resolved` or `lost` (its words are gone). A reply is `{from, name, text, at, file?}` |
| `annotate` | `{path, anchor: {kind, …}, text}` | A new draft. `text` takes `{quote (≤500), prefix, suffix, position}`; `pin` takes `{x, y}`; `region` takes `{x, y, w, h}`; `page` takes `{x, y, words}`; these are fractions 0–1. `board` takes `{x, y, node?, u?, v?}`: a place on the board, and a place on one object, which the note then follows. `file` takes nothing. The note is 1–2000 characters, at most 500 to a file. Returns `{comment}` |
| `annotation_edit` | `{id, text}` | Changes a draft. `400` once it was sent |
| `annotation_delete` | `{id}` | Removes a draft; returns `{deleted: id}`. `400` once it was sent |
| `annotation_reply` | `{id, text}` | The owner's answer on a sent note. It goes at once to who has the note, and opens the note again |
| `annotation_resolve` | `{id, resolved}` | Marks a sent note done, or opens it again. `400` while it is a draft |
| `project_notes` | `{world}` | Every note of a project, oldest first, each with the `name` of its file or board, and `board` when it is on one: `{world, notes, drafts}` |
| `send_review` | `{paths, to?}` | Sends every draft on up to 50 files and boards of **one project**, one message for each agent. A file's notes go to its recorded maker, else the project's PM, else its room (to the PM too when the maker has stopped; `409` with the drafts kept when no lead can take them); a board's go to the PM, or to Main. `to` is the person the page showed when no maker is recorded. Returns `{batch, count, to: [ids], to_names, messages: [{entry, thread, to, to_names, paths, count}]}`. `400` with no drafts, with two projects, or when the message would be too long |

`view` with `notes: true` serves a web page with a small script that tells TAKAMA's page where it is scrolled to and which words stand at a place (`work/page_notes.py`). The page's own scripts stay off unless `scripts` is true.

### Brands

| Action | Body | Does |
|---|---|---|
| `brands_check` | `{}` | Checks every brand again; returns the roster |
| `brand_signin` | `{provider}` | Opens the brand's own sign-in (`claude auth login`, `codex login`, `agy`) in macOS Terminal, in a window that closes once it succeeds. TAKAMA never sees it |
| `brand_update` | `{provider}` | Opens its update in Terminal. Refused while any of its seats works, and for a CLI that updates with its Mac app |

### Set the look from Kibun

Owner token only: the three names sit in `OWNER_STUDIO_ACTIONS`, so an agent or seat token gets `401`, and no agent tool reaches them. Kibun is only read, never changed.

| Route | Body | Does |
|---|---|---|
| `kibun_directions` | `{}` | Lists `Projects/Kibun/directions/`: `{directions: [{id, title, date, kind}]}`, newest first. `kind` is `note` (a `<date> - <title>.md` file) or `folder` (a Canvas Direction, `direction.json`) |
| `kibun_look_preview` | `{direction}` | `{direction, title, date, text, images: [{path, name}]}`. `text` is the Look.md that would be written (under 2,500 characters: Source line, Subject, Palette, Light and mood, Direction, Avoid). `images` are up to 3 candidates. Writes nothing. Refuses an id Kibun does not list |
| `kibun_look_apply` | `{world, direction, copy_images?: bool}` | Writes `<project>/Look.md`. An existing one is first renamed `Look-previous.md` (or `Look-previous-2.md`, and so on). With `copy_images`, the images are first copied, each by the host's copy code (`worlds.copy_plan` / `copy_path`: the 5,000-file / 2 GB limits, no links, nothing overwritten, an Undo each) into `<project>/References/kibun/`, and `Look.md` ends with a Reference images list naming them. A copy that fails stops everything before `Look.md` is touched. Returns `{world, look, previous, source, copied}`. Refuses the desk, a closed or unknown world, a project folder outside `Projects/`, and a `Look.md` that is not a plain file |

**Images** come from the Direction's own record: a note's "Source images" list or the readings in its table; a folder Direction's references, found through `Projects/Kibun/library/index.json` or the reading note's `image:`. Each must be a plain `png`, `jpg`, `jpeg`, `webp` or `gif` file inside the vault, reached through no link, not hidden, and not in a protected, private or TAKAMA folder. The page shows them through the viewer (`view`).

**Look.md** carries a `Source: Kibun Direction <title>, <date>` line near the top; the project view (`project`) returns `look: {exists, source}` so the page can say where the current look came from. Direction text is flattened to plain sentences before it is written, so it cannot add headings, links or instructions.

## 4. TAKAMA's terminal

The host owns one interactive runtime per seat; browser tabs only view it.

| Request | Body / query | Effect |
|---|---|---|
| `POST /api/owner/term/open` | `{agent, viewer}` | Opens the runtime or reuses the live one, and gives `viewer` the input lease. `409` if the seat is resting, failed or mid headless turn |
| `GET /api/owner/term/<agent>/read` | `?from=&epoch=&wait=≤20` | Long-poll: `{epoch, start, end, resync, data (base64), exit, lease}` |
| `POST /api/owner/term/<agent>/input` | `{viewer, seq, data}` | Lease holder only; `seq` is the last plus 1 (a repeat is acknowledged, a gap is `409`); ≤64 KB |
| `POST /api/owner/term/<agent>/resize` | `{viewer, cols 20–400, rows 5–200}` | Resizes the pty |
| `POST /api/owner/term/<agent>/takeover` · `/detach` | `{viewer}` | Moves the lease here, or leaves. A Claude view closes once nobody holds it; a Codex runtime stays |

A program in a terminal may ask something itself: an update, a folder to trust, a permission. `agents/screen.py` keeps what the terminal shows and finds a menu, a yes or no, or "press enter"; one that stays for a second is in `needs`, whether or not a page views the terminal. It knows the shape of a question, not a brand's words, so a question of another shape is missed. The page answers nothing itself: it opens the terminal. Agents hear only that a terminal waits, never what it shows.

Commands come from each adapter's `interactive_argv` (Claude: `claude attach <id>`; Codex: `codex resume <id> -C <cwd> <grant flags> -a never`).

`terminal.open_in_terminal(argv)` opens a macOS Terminal window. `argv[0]` must be an absolute path to an existing executable, and every other element must match `^[A-Za-z0-9._:/=@+-]+$`. It runs `osascript` with a list (never a shell), a 15 s timeout, and raises `TerminalError` on failure. With `close=True`, used for a brand's sign-in and update, the window closes once the command succeeds; one that failed stays open.

## 5. The agents' side

### The agent channel (agent token only)

- `POST /api/tool/<name>`: every agent tool below, called by the seat's `takama_mcp.py` with its token.
- `POST /api/signal/step {doing}`: a Claude seat's PostToolUse hook (`takama_step.py`) or a Gemini seat's PreInvocation hook calls it between steps. It records the step and returns unread messages, oldest first, at most 4000 characters (`{"take": false}` records only). Handed-over messages count as read. Only a tool's name and short target leave the hook. Codex seats get messages at their next turn until the owner trusts TAKAMA's hook in Codex's `/hooks`.
- Turn-ended signals carry the hook's `session_id`; one naming an earlier session is `409`.
- Opt-in Claude channel notices (`TAKAMA_CLAUDE_CHANNELS=1`): `GET /api/agent/notices?wait=`, `POST /api/agent/notices/ack {ids}`.

### Agent tools that change what the owner sees

- `read_space` and `edit_space` accept a conversation id in `room` to target its project canvas. Use `board` for an alternate canvas; a conversation's id given as `board` means the same first canvas. Membership is required for the conversation, and the project permission still governs canvas edits. A batch of up to 24 operations creates one undoable revision. An agent may only rewrite or remove objects it authored and the owner has not subsequently edited.
- `screenshot` takes a screenshot with headless Chrome of a loopback page (`url`: http(s) on 127.0.0.1, localhost or [::1], never TAKAMA's own ports) or a vault page the seat can read (`path`: .html or .svg, served by a throwaway loopback server that answers only files in the seat's read scope; pictures come back directly without Chrome; PDFs are not supported). Options `size` (`desktop` 1440x900 or `phone` 390x844), `wait_ms` (0-8000, default 1500), `full_page`. Chrome runs with a fresh temp profile, a dead proxy so any non-loopback request or redirect fails, no shell and a 30 s timeout; 30 screenshots per agent per hour, and as many as Hotaru's energy allows. Time is simulated, so an animation is shown as it looks after `wait_ms`. The PNG is saved to the seat's project `WIP/Screens/` (Main: the desk folder's) while that holds fewer than 300, and a reduced JPEG is returned as image content, like `preview_media`.
- `preview_media` returns JPEG image content, source metadata and version tokens. `media_notes` reads the seat’s own observations by path, or records a one-line description against a matching version previously previewed by that seat. Scope and version are checked on every call. See [the media guide](docs/GUIDE.md#using-the-pages).
- `practice` supports browse, pin, unpin, begin, reflect, pause, resume and analyze. Each seat has up to 48 pins and 12 inquiries with the last 12 reflections each. Starting a thirteenth replaces the least recently updated paused inquiry. A seat can link its inquiry to a study with `propose_space.interest`. The owner sees the full retained history. Agent browsing includes the two latest steps per inquiry. All notes are untrusted. Palette and composition require an enabled tool and a still within scope. Sequence and instrument are optional exercises using existing canvas capabilities. These choices do not change canvas permissions.
- `propose_space` offers work in Explore. `evolve_identity` updates the seat’s visual profile.
- `propose_agent {role: pm|worker, name, world (PM), provider, model?, persona?, grant[], task, context?}`. Main proposes PMs; a PM proposes its workers. A PM's grant lies inside its project (plus `TAKAMA/`), a worker's inside its PM's. A brand that isn't ready is refused. A repeated name returns the existing request or seat (`duplicate`). `persona` is one of the fifteen in `Operations/Personas`. `context` is `minimal`, `standard` or `deep`.
- `request_decision {question, options (2–4), picks?}`: `picks` names, per option, the take it picks (or null). Nothing is read from an option's wording.
- `report {text, files?, revises?}`: `files` become receipts and takes; `revises` names the parent takes.
- `take_back {request?, why}`: settles a report's need or a decision the caller, or a worker of its own, asked the owner. It leaves what waits, a line in the conversation says why, and nobody is woken. `request` can be left out when only one waits. A report without `needs`, a post to the owner and a finished ledger item answer with `waits_for_robin` while something of the caller's waits, and a fresh session's brief lists it.
- `answer_note {on?, n?, text?, file?}`: alone it lists the owner's notes that wait in the project; with `on` (the file or board) and `n` it says what was done about one. Only the owner marks a note done.
- `wake_me {minutes 1–1440, note}`: one per seat.
- `research {question}` (PMs and workers, `studio/lookups.py`): one question in general words, asked by a helper that has the web and none of the owner's files. It is the only way to the web a project agent has. Questions with paths, addresses, long numbers or names from this studio are refused. The answer comes back as quoted material with its sources. The owner reads what was asked, and can switch it off for one agent, with `POST /api/owner/explore {lookups: {agent, on?}}`.
- Hotaru only (`takama_mcp.RESIDENT_ONLY`): `research`, `thoughts`, `leave_note {action: read|leave|take_back, text?, path?, id?}`, `taste {action: read|say|sign|let_go, …}` and `about_me {action: read|add|change|let_go, …}`. `about_me` takes one change per quiet time.
- Workers (`agents/workers.py`): a worker sends `status {kind: working|blocked|done|failed, text}`. A PM has `workers`, `peek {worker}`, `nudge {worker, text ≤ 500}`, `pause`, `resume` (only what it paused), `stop {worker, reason?}` and `restart {worker}` for **its own project's workers only** (an unknown name or another project's worker is "no worker called … in your project"); `restart` is an automatic start under the charter's caps. Main has `workers {project?}` and `peek` in any project and none of the others (`the PM's or Robin's call`). When a worker is marked stuck its PM is told once and should follow up once (`nudge`, `restart` or `stop`); the owner gets one card ("Stop it / Restart it / Leave it for now") when the follow-up did not move it after 3 minutes, when the PM did nothing in 5, or at once when the worker has no PM.
- Main only: `remember(rule)` (a decision card; "Save it" appends to `standing.md`), `propose_project`, `projects`, `open_project {folder, parent?}`, `organize_world`, `close_world {world, reason}` (a decision card), `project_status {project?}` (without a project, one line for each), `move_file {path, to}`, `trash_file {path}`, `copy_file {path, to, reason?}` (a decision card; see "Files Main changes for the owner"). A PM that needs a copy asks Main.

## 6. Rules the host keeps

### Privacy and access (`POLICY` in `agents/grants.py`)

- **Private folders are closed to every agent:** `Me/`, `Journal/`, `Inbox/`, `Archive/`, `Scratch/`, career notes and personal exports in `Sources/`, listed in `privacy.json`, which agents cannot edit. Paths that don't exist yet are closed too. Protected names compare case-insensitively.
- **Main** reads the rest of the vault and writes only `Operations/TAKAMA Desk/Main/`. **Project seats** read only their project and the shared folders (`Operations/Personas`, `Skills`, `Areas/Design System`); they never read a sub-world's `TAKAMA/threads` or `TAKAMA/held`. Rule files reach each agent as copies in its `rules/` folder.
- **Enforced by each brand's own sandbox** (`agents/read_scope.py`, `agents/grants.py`): Claude's allowed folders and deny rules; Codex's permission profile; Seatbelt for Gemini (agy). Grants through a symlink are refused at proposal, launch and every wake, and checked again once resolved.
- **Policy versions.** Each seat carries `policy`. At start the host rebuilds seats saved under an older policy, after proving any old session gone; one it cannot is marked failed and its project waits. When a world gains a sub-world, its working seats rest once idle so their next session reads under the new limits.
- **Hermes is text only:** its turns run outside any sandbox TAKAMA could put around it, so a Hermes seat gets no tools, no files and no grant.
- **Hermes for Hotaru** is a brand of its own (`hermes-hotaru`, `agents/hermes_box.py`). It runs in a sandbox that opens Hotaru's folder only, and its tool server has the role `alone`: his tools without the Open Studio, plus `list_files`, `read_file`, `write_file`, `edit_file` and `search_files` (`agents/own_files.py`). There a refusal is an ordinary answer that begins "Not done.", because Hermes shuts a tool server after a few errors.

### Conversations

- **No agent can rewrite the record.** `TAKAMA/threads/` and `TAKAMA/held/` are written by the host only (read-only overlays in Codex and Seatbelt, refused by Claude's hook), and created before any session starts.
- **The store holds what was said.** The Markdown files are mirrors for Obsidian; a mirror changed outside TAKAMA is left alone or marked, and the owner is told.
- **Who may talk to whom:** anyone in the same world; Main from every world; PMs with other worlds' PMs. Workers reach Main only through their PM. Hierarchy governs only assign, report and acceptance.
- **Delivery** is saved with each entry and resent after a broker error or restart. Receipts per recipient: `enqueued`, `queued`, `delivered`, `read`. Reading consumes a message, so it never wakes the seat again. Chain and per-seat budgets are durable; a seat over budget is held until the owner releases it.
- **A paused room** keeps its doorbells until it resumes; one for someone no longer in the room is dropped.

### Seats and the charter

- **Starting.** A brand that is off, missing or signed out is refused before any card (checked again if unchecked or over a minute old). The charter (`charter.json`) starts without a card: a PM in an open project with none, a worker under its PM, and a new project from a template, on the owner's usual brands. Caps: 8 live seats, 4 per project, 6 automatic starts an hour, counting starts in flight. A PM always wakes for its own project. Anything else is a card. Each automatic start is an activity line.
- **Resting and waking.** Closing TAKAMA or the owner's Stop leaves seats resting. A message wakes a seat in a fresh session from its handoff (a PM's is `<project>/TAKAMA/handoff.md`); a seat the owner stopped wakes only for him. Stops and brand changes beat a queued wake.
- **Rollover.** After each turn TAKAMA reads token counts from the CLI's own session log (Claude, Codex). Past two-thirds full, the seat rests and its next message starts fresh. It never cuts a running turn.
- **Resting.** A PM left alone for an hour rests, unless a worker of its own is at work or a wake-up is set (`server/host_rest.py`). It no longer counts toward the live seats, and a message wakes it from its handoff.
- **Long turns.** A turn on Codex or Gemini goes on as long as it shows work. TAKAMA ends it after 30 minutes without a sign of work or after 2 hours in all, and tells the agent so it can go on from there (`agents/providers.py`).
- **Context packets.** A starting PM or worker gets `packet.md` (handoff, files its task names, the project note and README, its persona's sources, the owner's recent answers), never wider than what it may read, within its budget (6, 18 or 48 KB).
- **At start,** a world whose folder is gone is closed (skipped when the vault or the folder's parent is missing).

### Takes

- **Every output a worker reports becomes a take**, labelled in order (1, 2, 3); a revision of one take branches (14 → 14A, 14B), a take built on several gets the next number. Takes carry maker, brand, model, kit, prompt, parents and cost (tokens from the CLI log; no message text kept). PM and Main reports are not takes.
- **Kits.** Images a Codex or Gemini seat makes are copied as `take-NN.<ext>` with a prompt note, at most 12 per collection, never through a link, never twice, and never an image already in the folder (same SHA-256). Only images a take names are copied when it names any.
- **Picks** settle a take: later seats are told in their brief.

### Files Main changes for the owner

- Only when the owner asks, through `move_file` and `trash_file`; never a delete. Never a protected, private, hidden or TAKAMA folder, an open world's folder, a link or a path through one.
- Moves run between folders opened without following links, with no-replace (`renameatx_np`), under one lock. The Trash root and its day folder are opened the same way. Each change appears in `file_ops` with Undo.
- **Copy into a project, on the owner's card** (`copy_file`). Main asks; the card names the source, the destination and its project, the number of files and the size, with "Copy it" / "Don't copy". Nothing is copied before "Copy it"; any other answer copies nothing. The host keeps the request (`copy_requests`, by card) and runs only the one the card named. At copy time both ends are checked again, with a fingerprint of the source (names, sizes, dates): if anything changed, nothing is copied and Main is told why.
  - Source: the move's checks (visible, inside the vault, not protected, private or TAKAMA's own, not a link or through one). A link anywhere inside, a protected or TAKAMA file inside (such as `TAKAMA/threads`), or anything not a plain file or folder refuses the whole copy. Hidden files are left out and counted on the card. Caps: 5,000 files and 2 GB (`COPY_MAX_FILES`, `COPY_MAX_BYTES`).
  - Destination: a new path inside an open project world's folder (not Main's Desk, not the world folder itself, not its `TAKAMA/` folder in any case), not protected or private, not through a link; nothing may be there yet (no overwrite, no merge). A folder never copies into itself.
  - The copy is streamed folder by folder through descriptors opened without following links, each file created exclusively. If it stops part way, the part made goes to the Trash. It appears in `file_ops` (`kind: "copy"`) with Undo; Main hears the result in its thread with the owner.
- References the owner drops follow the same care: folders held open while TAKAMA writes, and records that keep the file's identity.

### The viewer

- Files are served on the viewer's own port under a sandboxed CSP, with HTML and SVG cleaned of ways out (links, `xlink:href`, event attributes, animation that sets `href`; SVG parsed as XML, DTDs refused).

## 7. The page's data source

`ui/api.js` exports `window.TAKAMA_SOURCE`: `host({win, token})` returns one method per request above, and `readToken(win)` reads the owner's token from the link or from `sessionStorage`. Some requests have no control on the page, such as room settings, sending a review, restarting one worker and the Kibun look.

## 8. Known limits

- A parent world's PM can still write into its sub-worlds' folders; only its brief says not to.
- A sign-out within a minute of the last brand check isn't noticed until the next check.
- An agent's own folder can be read by the other agents of its project.
- PDFs in the viewer are not isolated: the browser's PDF reader refuses a sandboxed document, so a link in a PDF can open a web page when the owner clicks it.
- An HTML page the owner opened with scripts on can move its own frame to another address. It still can't read TAKAMA's page.
- Gemini and Hermes report no token figures, so their takes carry `cost: null` and their seats rely on handoffs for rollover.
- Only the tokens of the agent that reported a take are counted toward its cost.

## Koma tools for a worker

Code: `work/koma_kit.py`. Off by default; only the owner turns it on.

- **What it is.** A worker seat on Claude or Codex can carry Koma's MCP server (`node Projects/Koma/studio/bin/koma.ts mcp`) beside TAKAMA's own. Never Main, a PM, Hermes or Gemini; the seat needs a write folder.
- **Request.** A PM's or Main's `propose_agent` may pass `koma: true`. That only sets `koma_requested` on the launch request, which is never a no-card start (`charter.launch_rule`), so the owner gets a card.
- **The owner's tick.** The card's `koma` field is changed through `launch_change` (`changes: {"koma": true}`), then `launch_approve`. It counts only when the approval is the owner's (`approved_by: "robin"`). Launch requests in `view` carry `koma` and `koma_requested`.
- **Changing it later.** `seat_koma {agent, on}` (owner token only) sets it for a worker; it applies at the seat's next fresh start (a running session keeps its flags). The reply is `{agent, koma, applies}`; a seat that cannot carry it is refused with a plain sentence.
- **Confinement** (macOS Seatbelt, `sandbox-exec`, around Koma, the engine and ffmpeg together): writes only to the seat's write folders, a private temp folder, and Koma's home (`~/Library/Application Support/Koma`, whose engine, source, build, toolchain and taste file stay read-only); reads close the owner's home folder and TAKAMA's state, the rest of the vault and private paths, reopening only the seat's own folders and Koma's; no network. Not held: the server runs outside the brand's own sandbox, so the limit is this profile's; Koma's home is shared by every seat and by the owner's Koma Studio.
- **View and page.** Each worker seat in `state.agents` carries `koma` (true when its next fresh start carries the tools). On the page, a start card for a Claude or Codex worker has an "Enable Koma’s video tools" tick (a changed tick is sent as `launch_change {changes:{koma}}` and the new revision is approved; "requested" shows when `koma_requested`). `seat_koma` has no control on the page. `seat_koma` sits in `OWNER_STUDIO_ACTIONS`: a seat token gets `401`.
- **What the seat writes is untrusted.** It can write a `koma.json` that Koma then reads as its project, so the sandbox, not Koma, is the limit.
