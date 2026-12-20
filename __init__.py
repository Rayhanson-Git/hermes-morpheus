"""Morpheus: re-reads recent conversations, proposes the few lasting facts, and saves the ones
the user approves. Review-only: nothing reaches memory without a Save."""
from __future__ import annotations

import argparse
import importlib.util
import sys
from pathlib import Path

# The page's backend (dashboard/plugin_api.py) is loaded by path, outside this package. Both load the
# core under one name so they share one copy: the backend reaches the model call through it.
if "morpheus_core" not in sys.modules:
    _root = Path(__file__).resolve().parent / "morpheus_core"
    _spec = importlib.util.spec_from_file_location("morpheus_core", _root / "__init__.py",
                                                   submodule_search_locations=[str(_root)])
    _module = importlib.util.module_from_spec(_spec)
    sys.modules["morpheus_core"] = _module
    _spec.loader.exec_module(_module)

from morpheus_core import service  # noqa: E402

HELP = "Usage: status | run | save <id> | skip <id> | undo <id>"


def register(ctx) -> None:
    def llm(instructions: str, text: str, schema: dict) -> dict:
        result = ctx.llm.complete_structured(
            instructions=instructions, input=[{"type": "text", "text": text}], json_schema=schema,
            schema_name="morpheus_proposals", temperature=0.0, purpose="morpheus.extract")
        if result.parsed is None:  # counted by the pass as a failed batch and read again next time
            raise ValueError("the model did not return the requested JSON")
        return result.parsed

    def redact(text: str) -> str:
        return ctx.redact_text(text, force=True)

    def cap() -> int:
        try:
            return max(1, int(ctx.get_config("max_per_night", 5)))
        except (TypeError, ValueError):
            return 5

    def act(words: list[str]) -> str:
        command, argument = (words + ["status", ""])[0], (words + ["", ""])[1]
        if command == "status":
            return service.describe(service.state())
        if command in ("save", "skip", "undo") and argument:
            return getattr(service, command)(argument)
        return HELP

    def slash(raw_args: str) -> str:
        words = raw_args.split()
        if words[:1] == ["run"]:  # a pass can outlast a chat command's time limit
            return "Start a pass from the terminal with: hermes morpheus run"
        return act(words)

    def setup(parser: argparse.ArgumentParser) -> None:
        sub = parser.add_subparsers(dest="morpheus_command")
        sub.add_parser("status", help="What is waiting for review, in progress and saved")
        sub.add_parser("run", help="Review recent conversations now")
        for name, text in (("save", "Save a proposal to memory"), ("skip", "Skip a proposal"), ("undo", "Remove a saved fact from memory")):
            sub.add_parser(name, help=text).add_argument("id")
        dry = sub.add_parser("dry-run", help="Show what would be proposed from exported chats; saves nothing")
        dry.add_argument("--corpus", type=Path, required=True, help="Folder of YYYY-MM-DD.txt files")
        dry.add_argument("--out", type=Path, required=True, help="Where to write the proposals (JSON Lines)")

    def handle(args: argparse.Namespace) -> None:
        command = args.morpheus_command or "status"
        if command == "run":
            print(service.run_pass(llm, redact, cap()))
        elif command == "dry-run":
            print(service.dry_run(args.corpus, args.out, llm, redact, cap()))
        else:
            print(act([command, getattr(args, "id", "")]))

    def nightly(run) -> str:
        if not ctx.get_config("enabled", True):
            return "Off in settings."
        return service.run_pass(llm, redact, cap())

    service.host.update(llm=llm, redact=redact, cap=cap, get=ctx.get_config, set=ctx.set_config)
    ctx.register_cli_command(name="morpheus", help="Morpheus: review what is worth remembering",
                             setup_fn=setup, handler_fn=handle)
    ctx.register_command("morpheus", slash, description="Morpheus: status, save, skip, undo", args_hint="[status|save|skip|undo] [id]")
    # shortcut: the idle-task API is marked experimental; `hermes morpheus run` is the fallback if it changes.
    ctx.register_idle_task("nightly-pass", nightly, interval_hours=24.0, min_idle_hours=2.0)
