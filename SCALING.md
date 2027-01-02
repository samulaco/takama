# How far it scales

TAKAMA is built for one person, one Mac and a handful of agents. This page says what limits it, what was measured, and what would have to change to go further.

## What limits it today, in order

1. **The owner's attention.** Every question an agent cannot settle comes to one person. *Waiting for you* shows them one at a time for this reason. More agents mean more waiting, not more work done.
2. **The plans.** Agents run on the owner's own subscriptions. The host reads each plan's use. It raises a card when the week passes 80% and holds its own continuing work when either window passes 95%. The resident agent stops sooner, at 50% of five hours or 80% of the week, and leaves the rest to the owner. This limit is usually reached before any limit in the code.
3. **The caps in `charter.json`.** 8 agents at once, 4 in a project, 6 automatic starts an hour. They are choices, not technical limits, and the owner can change them.
4. **The Mac.** Each agent is a command-line session with memory of its own.
5. **The code.** See the measurements below.

## Measured

`python3 tools/measure_scale.py` fills a throwaway studio through the real store and conversation code and times it. On an Apple M5 Pro, December 24, 2026, Python 3.9, with 20 conversations:

| Messages in the studio | Post one message | Read one conversation | Restart (replay the journal) | Journal on disk |
|---:|---:|---:|---:|---:|
| 1,000 | 0.18 ms | 0.03 ms | 11 ms | 1.2 MB |
| 5,000 | 0.20 ms | 0.11 ms | 52 ms | 5.9 MB |
| 20,000 | 0.26 ms | 0.45 ms | 214 ms | 23.6 MB |
| 100,000 | 0.62 ms | 3.3 ms | 1.1 s | 118 MB |

Restarting and the journal grow in a straight line with the number of messages, because a restart replays the whole journal. Posting and reading grow with the length of that one conversation, not with the whole studio: `core/threads.py` keeps an index of each conversation, the answers and the kinds of message. At 300 messages a day, 100,000 messages is about eleven months. The same test with other sizes: `python3 tools/measure_scale.py 1000 100000`.

## Where the design stops

| Part | How it works now | What that rules out |
|---|---|---|
| Store | One process writes one journal file and keeps everything in memory. The journal is never shortened | A second host on the same studio. Very long histories |
| Conversations | One Markdown file per conversation, re-read on each post to see whether someone changed it | Conversations of many megabytes |
| Page | Asks the host for changes every 3.4 seconds | Many people watching at once |
| Owner | One, named in the code. One key | Teams, roles, shared studios |
| Agents | Local command-line sessions on the same Mac | Agents on other machines |
| System | macOS, for its sandbox | Linux and Windows hosts |

## What going further would take

- **The owner's name as a setting:** `start.py --setup` writes it into a copy of the code.
- **Long histories:** a journal that folds old records into a snapshot.
- **A team:** accounts, a key for each person, and a decision about who answers what in *Waiting for you*. This is a design question before it is a code question.
- **Agents on other machines:** the message server already speaks over a network. The sandbox, the folder grants and the shared files do not, so this would need each machine to enforce its own limits.
- **Other systems:** a sandbox for each, such as bubblewrap on Linux.

TAKAMA does not include any of this.
