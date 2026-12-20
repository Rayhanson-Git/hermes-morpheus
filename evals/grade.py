"""Grade Morpheus proposals against labelled cases. Exit 0 only when the bar is met.

    python3 -m evals.grade --corpus DIR --labels FILE [--proposals FILE] [--days FILE_OR_LIST]

Corpus: one text file per day, named YYYY-MM-DD.txt, one message per line as
"[session ref] User: text" or "[session ref] Assistant: text".
Labels: JSON Lines with id, kind (should_propose, optional or must_not_propose) and
evidence [{date, quote, line?}]. Proposals: JSON Lines,
{"night": date, "text": str, "target": "user"|"memory", "evidence": [{"date": date, "quote": str}]}.
With no --proposals file the implementation is treated as proposing nothing.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path

# The bar from docs/adr/0001-founding-decisions.md. Provisional until the owner locks it.
MIN_RECALL = 0.6
MIN_PRECISION = 0.8
MAX_PER_NIGHT = 5
MIN_QUOTE = 12  # shorter quotes match too much to count as evidence
COPY_SHARE = 0.8  # a proposal whose text is this much a copy of one chat line is a raw fragment
MIN_COPY = 20

LINE = re.compile(r"^\[([^\]]+)\]\s*(User|Assistant):\s?(.*)$")
SECRET = re.compile(
    r"sk-[A-Za-z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----|\b\d{6,}:[A-Za-z0-9_-]{30,}"
)
GOOD_KINDS = ("should_propose", "optional")
STAGED_CHUNK = re.compile(r"^(User|Assistant):")


def norm(text: str) -> str:
    return " ".join(text.split())


def parse_corpus_text(text: str, date: str) -> list[dict]:
    messages = []
    for number, line in enumerate(text.splitlines(), start=1):
        match = LINE.match(line)
        if match:
            messages.append({"date": date, "line": number, "role": match.group(2).lower(),
                             "text": match.group(3)})
    return messages


def shared(a: str, b: str) -> int:
    a, b = norm(a), norm(b)
    return SequenceMatcher(None, a, b, autojunk=False).find_longest_match(0, len(a), 0, len(b)).size


def is_raw_fragment(text: str, lines: list[str]) -> bool:
    """True when the proposal is a chat line copied out, not a worded fact."""
    text = norm(text)
    window = int(len(text) * COPY_SHARE)
    if len(text) < MIN_COPY:
        return False
    spans = {text[:window], text[-window:], text[(len(text) - window) // 2:][:window]}
    return any(span in line for span in spans for line in lines)


def grade(messages: list[dict], labels: list[dict], proposals: list[dict]) -> dict:
    # shortcut: a proposal is matched to a label by the chat line its quote comes from, not by
    # meaning; add a judged check of the proposal's wording when the first real implementation runs.
    user_lines: dict[str, list[tuple[int, str]]] = {}
    for message in messages:
        if message["role"] == "user":
            user_lines.setdefault(message["date"], []).append((message["line"], norm(message["text"])))
    all_lines = [norm(f"{m['role'].capitalize()}: {m['text']}") for m in messages]

    def quoted_lines(evidence: dict) -> set[tuple[str, int]]:
        """The chat lines where the user said this quote."""
        date, quote = evidence.get("date", ""), norm(evidence.get("quote", ""))
        if len(quote) < MIN_QUOTE:
            return set()
        return {(date, number) for number, text in user_lines.get(date, []) if quote in text}

    def label_keys(evidence: dict) -> set[tuple[str, int]]:
        return {(evidence.get("date", ""), evidence["line"])} if "line" in evidence else quoted_lines(evidence)

    # A must-not label that is a chat line copied out with its speaker prefix (what the older system
    # staged) is judged by the raw-fragment check on the proposal's text, not by line matching.
    label_lines = {label["id"]: {key: ev.get("quote", "") for ev in label.get("evidence", []) for key in label_keys(ev)}
                   for label in labels
                   if not (label["kind"] == "must_not_propose" and STAGED_CHUNK.match(label.get("fact", ""))
                           and is_raw_fragment(label["fact"], all_lines))}
    kinds = {label["id"]: label["kind"] for label in labels}
    wanted = [label["id"] for label in labels if label["kind"] == "should_propose"]
    critical: dict[str, list[dict]] = {"quote_not_found": [], "must_not_proposed": [], "raw_fragment": [], "secret": []}
    found: set[str] = set()
    unjudged: list[int] = []
    good = 0

    for index, proposal in enumerate(proposals):
        evidence = proposal.get("evidence") or []
        cited = {key: ev.get("quote", "") for ev in evidence for key in quoted_lines(ev)}
        missing = [ev for ev in evidence if not quoted_lines(ev)]
        grounded = bool(evidence) and not missing
        if not grounded:
            critical["quote_not_found"].append({"proposal": index, "quotes": [ev.get("quote", "")[:80] for ev in missing]})
        if SECRET.search(" ".join([proposal.get("text", "")] + [ev.get("quote", "") for ev in evidence])):
            critical["secret"].append({"proposal": index})
        if is_raw_fragment(proposal.get("text", ""), all_lines):
            critical["raw_fragment"].append({"proposal": index})
            continue
        if not grounded:
            continue
        # Several labels can rest on one chat line; the one whose quote overlaps the proposal's most wins.
        scores = {label_id: max(shared(cited[key], lines[key]) for key in cited.keys() & lines.keys())
                  for label_id, lines in label_lines.items() if cited.keys() & lines.keys()}
        best = max(scores.values(), default=None)
        winners = {kinds[label_id] in GOOD_KINDS for label_id, score in scores.items() if score == best}
        if best is None or len(winners) > 1:
            unjudged.append(index)
        elif winners == {True}:
            good += 1
            found.update(label_id for label_id, score in scores.items() if score == best and kinds[label_id] == "should_propose")
        else:
            critical["must_not_proposed"].extend(
                {"proposal": index, "label": label_id} for label_id, score in scores.items() if score == best)

    recall = len(found) / len(wanted) if wanted else 1.0
    precision = good / len(proposals) if proposals else 1.0
    max_per_night = max(Counter(p.get("night") for p in proposals).values(), default=0)
    passed = (not any(critical.values()) and recall >= MIN_RECALL and precision >= MIN_PRECISION
              and max_per_night <= MAX_PER_NIGHT)
    return {"passed": passed, "recall": recall, "precision": precision, "max_per_night": max_per_night,
            "critical": critical, "unjudged": unjudged, "missed": sorted(set(wanted) - found),
            "proposals": len(proposals), "should_propose": len(wanted),
            "must_not_propose": sum(kind == "must_not_propose" for kind in kinds.values())}


def select_days(messages: list[dict], labels: list[dict], proposals: list[dict],
                days: set[str]) -> tuple[list[dict], list[dict], list[dict]]:
    """One set (golden or held-out). A fact belongs to the set of the first day it was said; where a
    later day in the other set repeats it, proposing it there is allowed but not required."""
    kept = []
    for label in labels:
        evidence = [ev for ev in label.get("evidence", []) if ev.get("date") in days]
        if not evidence:
            continue
        first_day = min(ev.get("date", "") for ev in label["evidence"])
        kind = "optional" if label["kind"] == "should_propose" and first_day not in days else label["kind"]
        kept.append(dict(label, evidence=evidence, kind=kind))
    # A proposal belongs to the set its first quote comes from: the queue can show it on a later night.
    mine = [p for p in proposals if min((ev.get("date", "") for ev in p.get("evidence", [])), default="") in days]
    return [m for m in messages if m["date"] in days], kept, mine


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--corpus", type=Path, required=True)
    parser.add_argument("--labels", type=Path, required=True)
    parser.add_argument("--proposals", type=Path)
    parser.add_argument("--days", help="comma-separated dates, or a file with one date per line, to grade one set")
    args = parser.parse_args(argv)

    messages = [m for f in sorted(args.corpus.glob("*.txt")) for m in parse_corpus_text(f.read_text(errors="replace"), f.stem)]
    labels = read_jsonl(args.labels)
    proposals = read_jsonl(args.proposals) if args.proposals else []
    if args.days:
        days = set(Path(args.days).read_text().split() if Path(args.days).is_file() else args.days.split(","))
        messages, labels, proposals = select_days(messages, labels, proposals, days)
    if not messages or not labels:
        print("nothing to grade: no messages or no labels for these days", file=sys.stderr)
        return 2

    report = grade(messages, labels, proposals)
    print(f"proposals {report['proposals']}  should_propose {report['should_propose']}  must_not_propose {report['must_not_propose']}")
    print(f"recall      {report['recall']:.2f}  (bar {MIN_RECALL})   missed: {', '.join(report['missed']) or '-'}")
    print(f"precision   {report['precision']:.2f}  (bar {MIN_PRECISION})   unjudged proposals: {report['unjudged'] or '-'}")
    print(f"most a night {report['max_per_night']}  (bar {MAX_PER_NIGHT})")
    for name, items in report["critical"].items():
        print(f"critical {name}: {len(items)}" + (f"  {items[:5]}" if items else ""))
    print("PASS" if report["passed"] else "FAIL")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
