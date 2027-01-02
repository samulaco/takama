# Working on TAKAMA Aki's code

A local macOS app: a Python host (standard library plus `nats-py`) and a page in plain JavaScript with no build step.

## Find things

| Looking for | Search |
|---|---|
| Where a kind of change starts, what a file does, what tests it | [CODE_MAP.md](CODE_MAP.md) |
| A screen, a button, a field: the words on it | [SCREENS.md](SCREENS.md) |
| A request between the page and the host | [OWNER_API.md](OWNER_API.md) |
| How the parts fit together | [README.md](README.md) |

Search the first two for a word instead of reading them whole. For a large file, the map lists its sections.

## Where code goes

`core` → `agents` → `work` → `studio` → `tables` → `resident` → `server`: a folder uses only the ones before it. The scripts at the top are run by path from outside, so they stay there. `ui/` is the page.

A file starts with one sentence that says what it does. A longer one is divided by headers (`# -- name ---`, `// -- name ---`), which the map lists. A function or class whose name does not say it all has a one-line description, with anything an editor must keep: a security check, a fixed order, a format. There are no other notes in the code: reasons and history go in the commit message.

## Check a change

```bash
python3 -m unittest discover tests                    # the host, about two minutes
python3 -m unittest discover tests -p 'test_takes.py' # one file
(cd ui && node --test test/*.cjs test/*.mjs)          # the page
python3 tools/code_map.py && python3 tools/screen_map.py   # after adding, renaming or describing a file, or changing a button
```

A test that borrows another file's set-up uses `import test_x`, not `from test_x import SomeTests`: Python would run those tests
again. For a whole host, subclass `HostCase` from `tests/host_case.py`. The tests start no agent and spend nothing. To see the page, run the demo in `demo/`: it has its own ports and made-up projects.

## Leave alone without asking the owner

- The owner's running TAKAMA: ports 7387, 7388 and 4302, and `~/Library/Application Support/TAKAMA/aki`.
- Anything that starts a real agent or a research question, because it spends the owner's plan.
- What agents may read or write (`agents/grants.py`, `agents/read_scope.py`, `core/write_scope.py`, `scope_hook.py`): a change there needs the owner's yes.
