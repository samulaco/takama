# Starter home

TAKAMA works over one folder of plain files, its owner's home. `python3 start.py --setup` copies this one to the place
you choose, with your name in it, and never replaces a file that is already there.

- `AGENTS.md` and `SECURITY.md` are the rules every agent gets a copy of when it starts: the TAKAMA OS contract
  (folders, who may write where, the claim board, memory rules) and the security policy. Edit them to fit.
  `CLAUDE.md` points Claude Code at them when you open this folder without TAKAMA.
- `Me/` says who the owner is and how to work with them. Private.
- `Operations/Now.md` holds current priorities, `Operations/Agent Handoffs/ACTIVE-CLAIMS.md` who is working where,
  and `Operations/Personas/` the roles an agent can take.
- `Projects/` holds one folder per project. TAKAMA makes each project's note from `Templates/Project.md`.
- `Decisions/`, `Knowledge/`, `Areas/`, `Sources/`, `Skills/`, `Inbox/`, `Journal/` and `Archive/` are the folders
  the rules speak of, each with a line on what goes in it.

Point TAKAMA at another folder with `TAKAMA_HOME=/path/to/home`.
