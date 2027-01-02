"""``Studio``'s reports: collecting files, reports, decisions, and the owner's answers to them."""
from __future__ import annotations

import os
import posixpath
from datetime import datetime, timezone
from pathlib import Path

from core import costs
from core import kits
from agents import resident_home
from work import takes as takes_mod
from core import threads as threads_mod
from core import write_scope
from core.studio_base import (
    _is_output, _now_iso, _resolve_option, _within_root, Conflict, NEEDS_MAX,
    OWN_WORDS, REPORT_DISMISSED, REPORT_READS, ROBIN, SAVE_RULE, SKIP_RULE, STANDING, ToolError)


class Reports:
    """Part of ``Studio``."""

    def _project_rel(self, world):
        """The world's folder, vault-relative, or None outside the vault."""
        record = self.store.tables.get("worlds", {}).get(world) if world else None
        if record is None or self.vault is None or world == "desk":
            return None
        try:
            return Path(os.path.realpath(record["folder"])).relative_to(os.path.realpath(self.vault)).as_posix()
        except ValueError:
            return None

    # -- collecting images -------------------------------------------------------------------------

    def collect_images(self, agent):
        """Copy the images this seat's session made since last time into its folder. Returns their paths and their notes'."""
        return self.collect_takes(agent)[0]

    def collect_takes(self, agent, text=None):
        """``collect_images`` for a report: only the images its ``text`` names. Returns ``(copied, names of the others)``."""
        with self.image_lock:
            seen = self.store.tables.get("kit_seen", {}).get(agent["id"], [])
            try:
                copied, seen_now, extras = kits.collect(agent, self.vault, seen, roots=self.kit_roots, named_by=text)
            except (OSError, ValueError) as exc:
                self.note(agent["name"] + ": could not collect its images (" + type(exc).__name__ + ")",
                          agent=agent["id"], world=agent.get("world"))
                return [], []
            if seen_now != seen:
                self.store.commit({"kit_seen": {agent["id"]: seen_now}})
        if copied:
            images = [c for c in copied if not c.endswith(".md")]
            self.note(agent["name"] + ": TAKAMA collected " + str(len(images)) + " image(s) into its folder"
                      + (", and left " + str(len(extras)) + " out of the take" if extras else ""),
                      agent=agent["id"], world=agent.get("world"))
        return copied, extras

    @staticmethod
    def _with_images(text, copied, extras=()):
        """The report's text with the copied and the left out images listed below it."""
        images = [c for c in copied if not c.endswith(".md")]
        if extras:
            text = (text.rstrip() + "\n\nAlso made in this session but not copied: "
                    + ", ".join(extras) + ".")
        if not images:
            return text
        return (text.rstrip() + "\n\nImages TAKAMA collected from this session (each with its prompt in the "
                "matching .md): " + ", ".join(images))

    # -- reports -----------------------------------------------------------------------------------

    def last_chain(self, agent_id):
        """``(cause, hop)`` that continues the seat's latest delivered turn, or ``(None, 0)``."""
        turns = [t for t in self.store.tables.get("turns", {}).values() if t.get("agent") == agent_id and t.get("causes")]
        if not turns:
            return None, 0
        latest = max(turns, key=lambda t: t.get("reserved_at", 0))
        return latest["causes"][0], int(latest.get("hop") or 0) + 1

    def report(self, caller, text, files=None, *, cause=None, hop=0, revises=None, needs=None, idea=None):
        """An agent reports. Every output of a worker, and a PM's pictures and videos, become takes."""
        if needs is not None and not isinstance(needs, str):
            raise ToolError("needs must be a string")
        if idea is not None and not isinstance(idea, str):
            raise ToolError("idea must be a string")
        needs = " ".join((needs or "").split())[:NEEDS_MAX] or None
        idea = " ".join((idea or "").split())[:NEEDS_MAX] or None
        entry = self._report(caller, text, files, cause=cause, hop=hop, needs=needs, idea=idea)
        if self.on_report is not None:
            try:
                self.on_report(self.agent(caller), text, files, self.store.tables["thread_entries"][entry["id"]])
            except Exception:
                pass
        receipts = self.store.tables.get("thread_entries", {}).get(entry["id"], {}).get("receipts") or []
        me = self.agent(caller)
        if me["role"] in ("worker", "pm"):
            files = [r["path"] for r in receipts if r.get("exists") and not r.get("folder") and _is_output(r["path"])
                     and (me["role"] == "worker" or takes_mod.kind_of(r["path"]) in ("image", "video"))]
            self.takes.record(world=me.get("world"), maker=me, files=files,
                              entry=entry["id"], thread=entry["thread"], text=self.book.texts(entry["thread"]).get(entry["id"], ""),
                              revises=revises if isinstance(revises, list) else None,
                              cost=lambda: self.take_cost(me))
        return entry

    def _report(self, caller, text, files, *, cause, hop, needs=None, idea=None):
        """Post the report: a worker's to its parent, a PM's or a lone worker's to the owner in the project room, Main's on the
        desk. ``needs`` and ``idea`` are cards only when it goes to the owner; otherwise they join the text."""
        me = self.agent(caller)
        copied, extras = self.collect_takes(me, text)
        text = self._with_images(text, copied, extras)
        files = list(files or []) + copied
        extra = {"receipts": self._receipts(me, files, made=copied)} if files else None
        to_robin = not me["parent"] or me["role"] == "pm"
        if needs and to_robin:
            extra = {**(extra or {}), "needs": needs}
        elif needs and isinstance(text, str):
            text = text.rstrip() + "\n\nNeeds from Robin: " + needs
        if idea and to_robin:
            extra = {**(extra or {}), "idea": idea}
        elif idea and isinstance(text, str):
            text = text.rstrip() + "\n\nAn idea: " + idea
        if to_robin:
            room = (self.project_room(me.get("world")) if me["role"] == "pm"
                    else self.ensure_project_room(me.get("world")) if me["role"] == "worker" else None)
            if room is not None:
                self.book.join(room, caller)
                return self.post(caller, room, text, to=[ROBIN], kind="report", extra=extra, cause=cause, hop=hop)
            if me["role"] != "main":
                raise ToolError("no parent to report to")
            desk = self.desk_thread()
            self.book.join(desk, caller)
            return self.post(caller, desk, text, to=[ROBIN], kind="report", extra=extra, cause=cause, hop=hop)
        parent = self.agent(me["parent"])
        return self.post(caller, self._pair_thread(me, parent), text, to=[parent["id"]], kind="report", extra=extra,
                         cause=cause, hop=hop)

    def _receipts(self, agent, files, made=()):
        """A receipt for each file. ``made`` are files TAKAMA copied, so the seat's grant does not have to cover them."""
        grant = agent.get("grant")
        if not grant:
            raise ToolError("no write grant to report files from")
        return [self._receipt(path, grant + [posixpath.dirname(path)] if path in made else grant) for path in files]

    def _receipt(self, path, grant):
        """One reported file, checked: inside the grant, no link on its path, and a regular file or a folder."""
        if not isinstance(path, str) or not path:
            raise ToolError("report file path must be a non-empty string")
        if path.startswith("/") or path.startswith("~"):
            raise ToolError("report file path must be relative: " + path)
        normalized = posixpath.normpath(path)
        if normalized != path or normalized == ".." or normalized.startswith("../"):
            raise ToolError("report file path must be relative and normalized: " + path)
        if not any(_within_root(normalized, root) for root in grant):
            raise ToolError("report file path is outside the agent's grant: " + path)
        if self.vault is None:
            raise ToolError("no vault root configured for report receipts")
        full = self.vault / normalized
        if write_scope.link_in(self.vault, normalized) is not None:
            raise ToolError("report file path passes through a link: " + path)
        st = kits.stat_regular(self.vault, normalized)
        if st is None:
            if full.is_dir():
                st = full.stat()
                return {"path": normalized, "exists": True, "bytes": 0, "folder": True,
                        "modified": datetime.fromtimestamp(st.st_mtime, timezone.utc).isoformat()}
            if os.path.lexists(full):
                raise ToolError("report file path is not a regular file: " + path)
            return {"path": normalized, "exists": False, "bytes": 0, "modified": None}
        return {"path": normalized, "exists": True, "bytes": st.st_size,
                "modified": datetime.fromtimestamp(st.st_mtime, timezone.utc).isoformat()}

    # -- assignments and standing rules ------------------------------------------------------------

    def assign(self, caller, worker, brief):
        """Main assigns a PM, a PM its own worker. Main's brief carries what the owner told it about the project."""
        me, target = self.agent(caller), self.agent(worker)
        if resident_home.is_resident(target):
            raise ToolError(target["name"] + " has no tasks and takes none. Write to them, or share something in the Open Studio")
        allowed = (me["role"] == "main" and target["role"] == "pm") or \
                  (me["role"] == "pm" and target["role"] == "worker" and target["parent"] == caller)
        if not allowed:
            raise ToolError("assign follows the hierarchy: Main assigns PMs; a PM assigns its own workers")
        if me["role"] == "main":
            brief = brief + self.main_lines_for(target.get("world"))
        return self.post(caller, self._pair_thread(me, target), brief, to=[worker], kind="assignment")

    def main_lines_for(self, world, limit=10, cap=2000):
        """The newest lines of Main's thread that mention this project, as a block for the PM's brief, or ""."""
        desk = self.desk_thread()
        record = self.store.tables.get("worlds", {}).get(world) or {}
        names = {n.casefold() for n in (world, record.get("name"), Path(record.get("folder") or "").name) if n}
        if not desk or not names:
            return ""
        texts, lines = self.book.texts(desk), []
        for entry in self.book.entries(desk):
            who = "Robin" if entry["from"] == ROBIN else "Main"
            for line in (texts.get(entry["id"]) or "").splitlines():
                line = " ".join(line.split())
                if line and any(n in line.casefold() for n in names):
                    lines.append(who + ": " + line[:300])
        picked, size = [], 0
        for line in reversed(lines[-limit:]):
            if size + len(line) + 1 > cap:
                break
            picked.insert(0, line)
            size += len(line) + 1
        if not picked:
            return ""
        return "\n\nFrom Main's thread with Robin, lines that mention this project (most recent last):\n" + "\n".join(picked)

    def remember(self, caller, rule):
        """Main proposes a standing instruction in the owner's words. It is saved only when he picks "Save it"."""
        me = self.agent(caller)
        if me["role"] != "main":
            raise ToolError("only Main proposes standing instructions")
        rule = " ".join(str(rule or "").split())
        if not 3 <= len(rule) <= 300:
            raise ToolError("a standing instruction is 3-300 characters, in Robin's own words")
        desk = self.desk_thread()
        self.book.join(desk, caller)
        return self.post(caller, desk, "Main wants to remember, as a standing instruction: " + rule, to=[ROBIN],
                         kind="decision", extra={"options": [SAVE_RULE, SKIP_RULE], "standing": rule})

    def _mirror_warning(self, record, problem):
        """Say on the activity line that a conversation's Markdown file is not the one TAKAMA wrote. Never raises."""
        try:
            self.note(("Conversation file " + Path(record["path"]).name + ": " + problem)[:200], world=record.get("world"))
        except Exception:
            pass

    def _save_standing(self, rule, entry_id):
        """Add one approved instruction to the standing file, escaped, so it can't hide the lines after it."""
        if self.vault is None:
            return
        path = self.vault / STANDING
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            path.write_text("# Robin's standing instructions for Main\n\nWritten by TAKAMA when Robin approves an "
                            "instruction Main proposed from Robin's own words. Main reads this file at every start; "
                            "only the host writes it.\n\n", encoding="utf-8")
        with path.open("a", encoding="utf-8") as handle:
            handle.write("- " + threads_mod.escape(rule) + " (Robin, " + datetime.now().strftime("%Y-%m-%d") + "; "
                         + entry_id + ")\n")
        self.note("Saved a standing instruction for Main: " + rule[:80])

    # -- decisions ---------------------------------------------------------------------------------

    def request_decision(self, caller, question, options, picks=None):
        """An agent asks the owner to choose. ``picks`` names, for each option, the take it picks (a label or a path) or None;
        an option's wording never picks one."""
        if not options or len(options) > 6:
            raise ToolError("offer 1-6 options")
        extra = {"options": list(options)}
        if picks is not None:
            extra["option_takes"] = self._option_takes(caller, options, picks)
        me = self.agent(caller)
        thread = (self.ensure_project_room(me.get("world")) if me["role"] != "main" else None) or self.desk_thread()
        self.book.join(thread, caller)
        return self.post(caller, thread, question.strip(), to=[ROBIN], kind="decision", extra=extra)

    def _option_takes(self, caller, options, picks):
        """The take ids behind ``picks``, one list per option."""
        world = self.agent(caller).get("world")
        if world in (None, "desk"):
            raise ToolError("picks name takes in a project; Main's decisions have none")
        if not isinstance(picks, list) or len(picks) != len(options):
            raise ToolError("picks must list one take label (or null) per option")
        out = []
        for index, pick in enumerate(picks):
            if pick is None:
                out.append([])
                continue
            take = (self.takes.by_label(world, pick) if isinstance(pick, str) and takes_mod.LABEL.fullmatch(pick.upper())
                    else self.takes.for_path(pick) if isinstance(pick, str) else None)
            if take is None or take["world"] != world:
                raise ToolError("picks[" + str(index) + "] names no take in this project: " + str(pick)[:60])
            out.append([take["id"]])
        return out

    # -- the owner's own actions -------------------------------------------------------------------

    def _entry(self, entry_id):
        record = self.store.tables.get("thread_entries", {}).get(entry_id)
        if record is None:
            raise ToolError("unknown entry")
        return record

    def _report_entry(self, entry_id):
        record = self._entry(entry_id)
        if record["kind"] != "report":
            raise ToolError("entry is not a report")
        return record

    def robin_decide(self, entry, option, reason=None):
        """The owner answers a decision, once. Without an ``option`` his ``reason`` is the answer, and nothing is picked, saved or
        run."""
        record = self._entry(entry)
        if record["kind"] != "decision":
            raise ToolError("entry is not a decision")
        if self.book.taken_back(entry):
            raise Conflict((self.agents().get(record["from"]) or {}).get("name", "The agent") + " no longer needs this answered")
        if self.book.replies_to(entry):
            raise Conflict("this decision has already been answered")
        reason = " ".join(str(reason).split())[:1000] if isinstance(reason, str) and reason.strip() else None
        if option is None:
            if reason is None:
                raise ToolError("choose an option, or write your own answer")
            return self.robin_post(record["thread"], OWN_WORDS + " " + reason, reply_to=entry, kind="answer",
                                 to=[record["from"]], extra={"choice": None, "reason": reason})
        chosen, text = _resolve_option(record.get("options") or [], option)
        answer = self.robin_post(record["thread"], text + ("\n\nWhy: " + reason if reason else ""), reply_to=entry,
                               kind="answer", to=[record["from"]],
                               extra={"choice": chosen, **({"reason": reason} if reason else {})})
        if record.get("standing") and text == SAVE_RULE:
            self._save_standing(record["standing"], entry)
        if self.on_decided is not None:
            self.on_decided(record, text)
        for take_id in ((record.get("option_takes") or [])[chosen:chosen + 1] or [[]])[0]:
            take = self.takes.get(take_id)
            if take is not None and take.get("status") != "picked":
                self.takes.pick(take_id, reason, entry=answer["id"])
        return answer

    def take_cost(self, agent):
        """Tokens the seat's session used since its last take, moving its meter on. None when its CLI reports nothing."""
        roots = self.cost_roots or {}
        total = costs.session_total(agent, claude_root=roots.get("claude"), codex_root=roots.get("codex"))
        if total is None:
            return None
        meter = self.store.tables.get("cost_meters", {}).get(agent["id"])
        used = costs.since(meter, total)
        self.store.commit({"cost_meters": {agent["id"]: total}})
        return used

    def recent_answers(self, world, limit=6):
        """The owner's newest answers to decisions from this project's seats, with his reasons, for a packet."""
        if world in (None, "desk"):
            return []
        seats = {a["id"] for a in self.agents().values() if a.get("world") == world}
        entries = self.store.tables.get("thread_entries", {})
        out = []
        for entry in sorted(self.book.of_kind("answer"), key=lambda e: e["at"], reverse=True):
            asked = entries.get(entry.get("reply_to") or "")
            if asked and asked["kind"] == "decision" and asked["from"] in seats:
                question = (self.book.texts(asked["thread"]).get(asked["id"]) or "").strip()
                answer = (self.book.texts(entry["thread"]).get(entry["id"]) or "").strip()
                out.append(" ".join((question[:140] + " → " + answer[:240]).split()))
                if len(out) >= limit:
                    break
        return out

    def robin_read_report(self, entry, earlier=False):
        """The owner opened a report. ``earlier`` also reads the same agent's older ones, except those that still need him.
        Returns the report's status."""
        record = self._report_entry(entry)
        seen, opened = self.store.tables.get(REPORT_READS, {}), [entry]
        if earlier:
            opened += [e["id"] for e in self.book.of_kind("report")
                       if e["from"] == record["from"] and (e["at"], e["seq"]) < (record["at"], record["seq"])
                       and {ROBIN, self.main_id()} & set(e.get("to") or []) and self.report_need(e["id"]) is None]
        fresh = {e: {"at": _now_iso()} for e in opened if e not in seen}
        if fresh:
            self.store.commit({REPORT_READS: fresh})
        return {"entry": entry, "status": self.report_status(entry)}

    def report_status(self, entry):
        """``changes``, ``answered``, ``read`` or ``unread``. One an older version accepted counts as read."""
        replies = self.book.replies_to(entry)
        if any(r["kind"] == "changes" for r in replies):
            return "changes"
        if any(r["kind"] == "answer" and r["from"] == ROBIN for r in replies):
            return "answered"
        if entry in self.store.tables.get(REPORT_READS, {}) or any(r["kind"] == "acceptance" for r in replies):
            return "read"
        return "unread"

    def robin_changes(self, entry, text):
        record = self._report_entry(entry)
        if any(not r.get("settles") for r in self.book.replies_to(entry)):
            raise Conflict("this report has already been settled")
        return self.robin_post(record["thread"], text, reply_to=entry, kind="changes", to=[record["from"]])

    def report_need(self, entry_id):
        """What a report still asks of the owner, or None: he answered or dismissed it, the same agent asked something newer in a
        report, or its agent or project is gone."""
        record = self.store.tables.get("thread_entries", {}).get(entry_id)
        if not record or record["kind"] != "report" or not record.get("needs") or ROBIN not in (record.get("to") or []):
            return None
        if entry_id in self.store.tables.get(REPORT_DISMISSED, {}):
            return None
        agent = self.agents().get(record["from"])
        if agent is None or agent.get("retired"):
            return None
        world = self.store.tables.get("worlds", {}).get(agent.get("world")) or {}
        if world.get("closed"):
            return None
        if any(r["from"] == ROBIN or r.get("settles") for r in self.book.replies_to(entry_id)):
            return None
        mine = (record["at"], record["seq"])
        newer = any(other["from"] == record["from"] and other["id"] != entry_id and other.get("needs")
                    and ROBIN in (other.get("to") or []) and (other["at"], other["seq"]) > mine for other in self.book.of_kind("report"))
        return None if newer else record["needs"]

    # -- what an agent still asks of the owner, and taking it back ----------------------------------

    def asked_of_robin(self, agent_id):
        """What this agent waits for the owner to answer, a project's lead also for its workers: ``[{request, asked, at}]``,
        oldest first."""
        mine = {agent_id} | {a["id"] for a in self.agents().values()
                             if a.get("parent") == agent_id and a["role"] == "worker" and not a.get("retired")}
        open_ones = [(e, self.report_need(e["id"])) for e in self.book.of_kind("report") if e["from"] in mine]
        open_ones += [(e, " ".join((self.book.texts(e["thread"]).get(e["id"]) or "").split())[:NEEDS_MAX])
                      for e in self.book.of_kind("decision")
                      if e["from"] in mine and ROBIN in (e.get("to") or []) and not self.book.replies_to(e["id"])]
        return [{"request": e["id"], "asked": text, "at": e["at"]}
                for e, text in sorted(open_ones, key=lambda pair: (pair[0]["at"], pair[0]["seq"])) if text]

    def take_back(self, caller, request, why):
        """An agent settles what it asked the owner: the request leaves what waits, and one line in the conversation says why.
        Nobody is woken by it."""
        why = " ".join(why.split())[:NEEDS_MAX] if isinstance(why, str) else ""
        if not why:
            raise ToolError("say in one line, in why, what settled it")
        waiting = self.asked_of_robin(caller)
        if request is None and len(waiting) == 1:
            request = waiting[0]["request"]
        found = next((w for w in waiting if w["request"] == request), None)
        if found is None:
            raise ToolError("nothing of yours waits for Robin" if not waiting else "name the request to take back: "
                            + "; ".join(w["request"] + " (" + w["asked"][:80] + ")" for w in waiting))
        thread = self._entry(request)["thread"]
        self.book.join(thread, caller)
        self.book.post(thread, caller, "No longer needed: " + why, to=[], reply_to=request, extra={"settles": True})
        me = self.agent(caller)
        self.note(me["name"] + " no longer needs: " + found["asked"][:90], agent=caller, world=me.get("world"))
        return {"taken_back": request, "still_waiting": self.asked_of_robin(caller)}

    def reminded(self, caller, result):
        """A tool's ``result``, with what the agent still asks of the owner when there is something."""
        waiting = self.asked_of_robin(caller)
        if not waiting or not isinstance(result, dict):
            return result
        return {**result, "waits_for_robin": waiting, "about_these": "Robin still sees these as waiting for an answer. If your work "
                "settled one, or it no longer matters, take it back with take_back."}

    def robin_answer_report(self, entry, text):
        """The owner answers a report in its thread, to its author. The report counts as read."""
        record = self._report_entry(entry)
        if not isinstance(text, str) or not text.strip():
            raise ToolError("write an answer")
        if any(r["kind"] in ("answer", "changes") for r in self.book.replies_to(entry)):
            raise Conflict("this report has already been answered")
        answer = self.robin_post(record["thread"], text, reply_to=entry, kind="answer", to=[record["from"]])
        self.robin_read_report(entry)
        return answer

    def robin_dismiss_report(self, entry):
        """The owner closes a report's need without sending anything. The report counts as read."""
        self._report_entry(entry)
        if entry not in self.store.tables.get(REPORT_DISMISSED, {}):
            self.store.commit({REPORT_DISMISSED: {entry: {"at": _now_iso()}}})
        return self.robin_read_report(entry)
