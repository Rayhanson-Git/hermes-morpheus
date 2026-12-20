"""Glue between the core and Hermes: reading history, the nightly pass, save and undo.

Hermes modules are imported inside functions, and only names on Hermes's public plugin API list,
so the rest of the core imports and tests without Hermes.
"""
from __future__ import annotations

import datetime
import json
import re
import threading
import time
from pathlib import Path
from typing import Callable

from . import memory
from .extract import Llm, propose
from .store import Store

NAME = "morpheus"
LOOKBACK_DAYS = 7  # how far back a pass ever reads
SAVE_DELAY_SECONDS = 20
SETTLE_SECONDS = 600  # a save or undo still not done after this long is offered again
SESSION_LIMIT = 500  # shortcut: a pass reads the 500 most recently active sessions; page through them if a week ever exceeds that
RUNNING_SECONDS = 900  # a pass that started longer ago than this is taken to have died
ALREADY_RUNNING = "Morpheus is already reviewing."
GAVE_UP = "skipped while saving"  # the note on a save the user skipped before it landed
STARTED = "Reviewing your recent conversations."
FAILED = "The review could not finish. Nothing was changed. Run `hermes morpheus run` in a terminal to see why."
# Session sources that are not a conversation with the user: the ones Hermes's own session list calls
# automated (scheduled runs, Morpheus's save jobs included; single prompts from the command line), plus
# sub-agent tasks.
# shortcut: a copy of Hermes's list as of v1.0.7, which the plugin API does not expose; recheck on upgrade.
NOT_CONVERSATIONS = ("cron", "webhook", "push", "kanban", "tool", "oneshot", "subagent")
CORPUS_LINE = re.compile(r"^\[([^\]]+)\]\s*(User|Assistant):\s?(.*)$")

# Filled in by the plugin entry when Hermes loads it: the model call, the scrubber and the settings
# only exist on Hermes's plugin context, and the page's backend has no context of its own.
host: dict = {}


def store() -> Store:
    from plugins.plugin_storage import plugin_db
    return Store(plugin_db(NAME))


def memory_text(target: str) -> str:
    from hermes_constants import get_hermes_home
    path = get_hermes_home() / "memories" / memory.FILES[target]
    return path.read_text(encoding="utf-8") if path.exists() else ""


def limit(target: str) -> int:
    from hermes_cli.config import cfg_get, load_config_readonly
    key, default = ("user_char_limit", 1375) if target == "user" else ("memory_char_limit", 2200)
    return int(cfg_get(load_config_readonly(), "memory", key, default=default))


def text_of(content: object) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(part.get("text", "") for part in content if isinstance(part, dict) and part.get("text"))
    return ""


def collect(since: float) -> list[dict]:
    """What the user and the assistant said since ``since``, oldest first, read-only."""
    from hermes_constants import get_hermes_home
    from persistence.conversation.sessions import SessionOrder, SessionQuery, SessionWindow
    from persistence_assembly import open_persistence_reader

    messages = []
    try:
        with open_persistence_reader(get_hermes_home()) as reader:
            # Archived chats are read too: archiving tidies the chat list, it does not unsay anything.
            # Hidden sessions and child sessions stay out, as Hermes's defaults have it.
            query = SessionQuery(exclude_sources=NOT_CONVERSATIONS, order=SessionOrder.LAST_ACTIVE, include_archived=True)
            for entry in reader.sessions.list_sessions(query, SessionWindow(limit=SESSION_LIMIT)):
                session = entry.session
                if max(entry.last_active or 0, session.started_at or 0) < since:
                    continue
                for row in reader.messages.read_transcript(session.session_id):
                    text = text_of(row.content)
                    if row.role in ("user", "assistant") and (row.timestamp or 0) >= since and text.strip():
                        messages.append({"id": f"{session.session_id}:{row.id}", "role": row.role, "text": text,
                                         "at": row.timestamp,
                                         "date": datetime.date.fromtimestamp(row.timestamp).isoformat()})
    except Exception as exc:
        if type(exc).__name__ != "StoreUnavailable":  # a home with no conversations yet has no store
            raise
    return sorted(messages, key=lambda m: m["at"])


def run_pass(llm: Llm, redact: Callable[[str], str] | None, cap: int) -> str:
    s = store()
    now = time.time()
    # One pass at a time, whoever starts it (the nightly task, the page, the terminal): a second one would
    # send the same conversations to the model again. The page shows Morpheus at work while the flag is set.
    if not s.begin_run(now, now - RUNNING_SECONDS):
        return ALREADY_RUNNING
    return _pass(s, now, llm, redact, cap)


def _pass(s: Store, now: float, llm: Llm, redact: Callable[[str], str] | None, cap: int) -> str:
    """The pass itself. The caller holds the running flag. It is given back only after everything is
    written, so a second pass cannot start in between and read the same conversations."""
    try:
        # Never further back than the lookback, so a night that keeps failing cannot grow without end.
        since = max(float(s.get_value("read_until") or 0), now - LOOKBACK_DAYS * 86400)
        messages = collect(since)
        known = s.known_texts() + memory.entries(memory_text("memory")) + memory.entries(memory_text("user"))
        found, stats = propose(messages, known, llm, redact)
        s.add_candidates(found)
        if not stats["failed_batches"]:  # a night the model failed on is read again next time
            s.set_value("read_until", str(now))
        shown = s.release(datetime.date.fromtimestamp(now).isoformat(), cap)
        summary = (f"Read {stats['messages']} messages, found {len(found)} new facts, "
                   f"{len(shown)} ready for review." + (f" The model call failed on part of it ({stats['error'].split(':')[0]}); "
                                                        "that part is read again next time. `hermes morpheus status` shows the error."
                                                        if stats["failed_batches"] else ""))
        s.set_value("last_run", json.dumps({"at": now, "summary": summary, "error": stats["error"]}))
        s.log("run", detail=json.dumps(stats))
        return summary
    finally:
        s.end_run(now)


def schedule(label: str, prompt: str) -> None:
    """One agent turn, a few seconds from now, that may use only the memory tool."""
    from cron.plugin_api import ensure_named_job
    when = datetime.datetime.now().astimezone() + datetime.timedelta(seconds=SAVE_DELAY_SECONDS)
    ensure_named_job(f"{NAME}-{label}-{int(time.time())}", prompt=prompt, schedule=when.isoformat(timespec="seconds"),
                     repeat=1, deliver="local", enabled_toolsets=["memory"])


def stuck(p: dict) -> bool:
    return p["status"] in ("saving", "undoing") and time.time() - p["changed_at"] > SETTLE_SECONDS


def reconcile(s: Store) -> None:
    """Settle saves and undos by what the memory file actually holds, not by what a job reported."""
    for p in s.by_status("saving", "undoing"):
        present = memory.has_entry(memory_text(p["target"]), p["text"])
        if p["status"] == "saving" and present:
            s.set_status(p["id"], "saved")
        elif p["status"] == "undoing" and not present:
            s.set_status(p["id"], "undone")
    # A save that was given up on can still land late. The entry is then Morpheus's own, so it goes
    # back under Saved, where Undo can take it out.
    for p in s.by_status("rejected"):
        if p["note"] == GAVE_UP and memory.has_entry(memory_text(p["target"]), p["text"]):
            s.set_status(p["id"], "saved")


def _start(s: Store, p: dict, allowed: tuple[str, ...], status: str, label: str, prompt: str) -> bool:
    """Claim the proposal, then schedule its memory job. A second click loses the claim and does nothing."""
    if stuck(p):
        allowed += (p["status"],)  # offered again after a job that never finished
    if not s.claim(p["id"], allowed, status):
        return False
    try:
        schedule(f"{label}-{p['id']}", prompt)
    except Exception:
        s.set_status(p["id"], p["status"], "Could not schedule the memory job.")
        raise
    return True


def save(proposal_id: str) -> str:
    s = store()
    reconcile(s)
    p = s.get(proposal_id)
    if p is None or not (p["status"] in ("pending", "undone", "rejected") or (p["status"] == "saving" and stuck(p))):
        return "Nothing to save with that id."
    current = memory_text(p["target"])
    if memory.has_entry(current, p["text"]):
        # Not ours: an Undo must never remove an entry Morpheus did not write.
        s.set_status(proposal_id, "rejected", "already in memory")
        return "This is already in memory, so there is nothing to save."
    if not memory.fits(current, p["text"], limit(p["target"])):
        return (f"Memory is full ({len(current)} of {limit(p['target'])} characters). "
                "Undo or remove an entry first. This one stays waiting.")
    if not _start(s, p, ("pending", "undone", "rejected"), "saving", "save", memory.save_prompt(p["target"], p["text"])):
        return "That one is already being handled."
    return "Saving. It reaches memory within a minute or two, and Hermes uses it from your next conversation."


def skip(proposal_id: str) -> str:
    s = store()
    p = s.get(proposal_id)
    allowed = ("pending", "saving") if p and stuck(p) else ("pending",)
    note = GAVE_UP if p and p["status"] == "saving" else ""
    if p is None or not s.claim(proposal_id, allowed, "rejected", note):
        return "Nothing to skip with that id."
    return "Skipped. It is set aside and will not be proposed again."


def undo(proposal_id: str) -> str:
    s = store()
    reconcile(s)
    p = s.get(proposal_id)
    if p is None or not (p["status"] == "saved" or (p["status"] == "undoing" and stuck(p))):
        return "Nothing to undo with that id."
    if not _start(s, p, ("saved",), "undoing", "undo", memory.undo_prompt(p["target"], p["text"])):
        return "That one is already being handled."
    return "Removing it from memory. It stays under Set aside and can be saved again."


def enabled() -> bool:
    if "get" in host:
        return bool(host["get"]("enabled", True))
    from hermes_cli.config import cfg_get, load_config_readonly
    return bool(cfg_get(load_config_readonly(), "plugins", "entries", NAME, "settings", "enabled", default=True))


def set_enabled(value: bool) -> str:
    if "set" not in host:
        return "Change this under Settings, Plugins, Morpheus."
    host["set"]("enabled", bool(value))
    return "Morpheus will review your conversations at night." if value else "Morpheus is off. It only runs when you start it."


def run_now() -> str:
    """Start a pass for the page and answer at once: a pass can outlast the app's limit on one request,
    and the page follows it by polling."""
    if "llm" not in host:
        return "Start a review from the terminal with: hermes morpheus run"
    s, now = store(), time.time()
    if not s.begin_run(now, now - RUNNING_SECONDS):
        return ALREADY_RUNNING
    # The thread gets the connection that took the flag, so nothing that can fail stands between
    # taking the flag and the code that gives it back.
    threading.Thread(target=_background, args=(s, now), name="morpheus-pass", daemon=True).start()
    return STARTED


def _background(s: Store, now: float) -> None:
    try:
        _pass(s, now, host["llm"], host["redact"], host["cap"]())
    except Exception as exc:  # nobody is waiting for the answer, so the failure goes on record and onto the page
        s.set_value("last_run", json.dumps({"at": now, "summary": FAILED}))
        s.log("run_failed", detail=f"{type(exc).__name__}: {exc}"[:300])


def state() -> dict:
    s = store()
    reconcile(s)
    last_run = json.loads(s.get_value("last_run") or "{}")
    in_progress = [dict(p, stuck=stuck(p)) for p in s.by_status("saving", "undoing")]
    return {
        "enabled": enabled(),
        "running": time.time() - float(s.get_value("running_since") or 0) < RUNNING_SECONDS,
        "pending": s.by_status("pending"), "in_progress": in_progress,
        "saved": s.by_status("saved"), "archive": s.by_status("undone", "rejected"),
        "waiting": len(s.by_status("queued")), "last_run": last_run,
        "usage": {target: {"used": len(memory_text(target)), "limit": limit(target)} for target in memory.FILES},
    }


def describe(view: dict) -> str:
    lines = [view["last_run"].get("summary", "Morpheus has not run yet.")]
    if view["last_run"].get("error"):
        lines.append(f"The model call's error: {view['last_run']['error']}")
    for title, key in (("To review", "pending"), ("In progress", "in_progress"), ("Saved", "saved"), ("Set aside", "archive")):
        for p in view[key]:
            said = "; ".join(f'{e["date"]}: "{e["quote"]}"' for e in p["evidence"])
            late = "  (not done yet: if Hermes holds memory writes for approval, approve it there, or run the command again)" if p.get("stuck") else ""
            lines.append(f"[{title}] {p['id']}  {p['text']}{late}\n    you said, {said}")
    if view["waiting"]:
        lines.append(f"{view['waiting']} more waiting for a later day.")
    lines.append("Commands: save <id>, skip <id>, undo <id>. Saving one that was set aside brings it back.")
    return "\n".join(lines)


def dry_run(corpus: Path, out: Path, llm: Llm, redact: Callable[[str], str] | None, cap: int) -> str:
    """Run the pass over exported chats (one YYYY-MM-DD.txt per day, lines "[ref] User: text") and
    write what would be proposed each night. Reads and writes nothing else."""
    import sqlite3
    s = Store(sqlite3.connect(":memory:"))
    written = 0
    with out.open("w", encoding="utf-8") as handle:
        for day in sorted(corpus.glob("*.txt")):
            messages = [{"id": f"{day.stem}:{number}", "date": day.stem, "role": match.group(2).lower(), "text": match.group(3)}
                        for number, line in enumerate(day.read_text(errors="replace").splitlines(), start=1)
                        if (match := CORPUS_LINE.match(line))]
            found, _ = propose(messages, s.known_texts(), llm, redact)
            s.add_candidates(found)
            for p in s.release(day.stem, cap):
                handle.write(json.dumps({"night": day.stem, "text": p["text"], "target": p["target"],
                                         "evidence": [{"date": e["date"], "quote": e["quote"]} for e in p["evidence"]]},
                                        ensure_ascii=False) + "\n")
                written += 1
    return f"{written} proposals written to {out}"
