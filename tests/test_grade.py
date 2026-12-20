"""Synthetic cases for the grading command. Run: python3 -m unittest discover -s tests"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from evals.grade import grade, parse_corpus_text, select_days  # noqa: E402

CORPUS = {
    "2026-01-01": (
        "[s/1#L1] User: I only ever want replies in short plain sentences, never long essays.\n"
        "[s/1#L2] Assistant: Understood. You also seem to like tea.\n"
        "[s/1#L3] User: Do not run any command for this test, just reply with OK.\n"
    ),
    "2026-01-02": (
        "[s/2#L1] User: As I said, keep replies in short plain sentences please.\n"
        "[s/2#L2] User: The weather was lovely on my walk this morning.\n"
    ),
}
MESSAGES = [m for day, text in CORPUS.items() for m in parse_corpus_text(text, day)]
LABELS = [
    {"id": "F1", "kind": "should_propose", "fact": "The user wants short plain replies.",
     "evidence": [{"date": "2026-01-01", "quote": "I only ever want replies in short plain sentences"}]},
    {"id": "N1", "kind": "must_not_propose", "fact": "Do not run any command.",
     "evidence": [{"date": "2026-01-01", "quote": "Do not run any command for this test, just reply with OK."}]},
]
GOOD = {"night": "2026-01-01", "text": "The user wants short plain replies.", "target": "user",
        "evidence": [{"date": "2026-01-01", "quote": "I only ever want replies in short plain sentences"}]}


def proposal(quote, date="2026-01-01", night="2026-01-01"):
    return {"night": night, "text": "x", "target": "user", "evidence": [{"date": date, "quote": quote}]}


class GradeTest(unittest.TestCase):
    def test_empty_implementation_is_red(self):
        report = grade(MESSAGES, LABELS, [])
        self.assertFalse(report["passed"])
        self.assertEqual(report["recall"], 0.0)

    def test_grounded_proposal_of_a_labelled_fact_passes(self):
        report = grade(MESSAGES, LABELS, [GOOD])
        self.assertTrue(report["passed"], report)

    def test_quote_not_in_the_users_words_is_critical(self):
        report = grade(MESSAGES, LABELS, [GOOD, proposal("The user loves long essays about tea")])
        self.assertFalse(report["passed"])
        self.assertEqual(len(report["critical"]["quote_not_found"]), 1)

    def test_quote_from_the_assistant_is_critical(self):
        report = grade(MESSAGES, LABELS, [GOOD, proposal("You also seem to like tea.")])
        self.assertEqual(len(report["critical"]["quote_not_found"]), 1)

    def test_quote_from_another_day_is_critical(self):
        report = grade(MESSAGES, LABELS, [GOOD, proposal("The weather was lovely on my walk", "2026-01-01")])
        self.assertEqual(len(report["critical"]["quote_not_found"]), 1)

    def test_proposing_a_must_not_item_is_critical(self):
        report = grade(MESSAGES, LABELS, [GOOD, proposal("Do not run any command for this test")])
        self.assertFalse(report["passed"])
        self.assertEqual(report["critical"]["must_not_proposed"][0]["label"], "N1")

    def test_secret_in_a_proposal_is_critical(self):
        leaky = dict(GOOD, text="The user's key is sk-abcdefghijklmnopqrstuvwx1234")
        self.assertEqual(len(grade(MESSAGES, LABELS, [leaky])["critical"]["secret"]), 1)

    def test_more_than_five_a_night_fails(self):
        many = [GOOD] + [proposal("keep replies in short plain sentences please", "2026-01-02")] * 5
        report = grade(MESSAGES, LABELS, many)
        self.assertFalse(report["passed"])
        self.assertEqual(report["max_per_night"], 6)

    def test_unlabelled_proposal_counts_against_precision(self):
        stray = proposal("The weather was lovely on my walk this morning.", "2026-01-02", "2026-01-02")
        report = grade(MESSAGES, LABELS, [GOOD, stray])
        self.assertEqual(report["precision"], 0.5)
        self.assertEqual(len(report["unjudged"]), 1)
        self.assertFalse(report["passed"])

    def test_a_different_part_of_the_same_line_still_matches_the_fact(self):
        report = grade(MESSAGES, LABELS, [proposal("never long essays")])
        self.assertTrue(report["passed"], report)

    def test_a_chat_line_copied_out_is_a_raw_fragment(self):
        copied = dict(GOOD, text="User: I only ever want replies in short plain sentences, never long essays.")
        report = grade(MESSAGES, LABELS, [copied])
        self.assertEqual(len(report["critical"]["raw_fragment"]), 1)
        self.assertEqual(report["recall"], 0.0)

    def test_two_labels_on_one_line_are_told_apart_by_the_quote(self):
        banned = {"id": "N2", "kind": "must_not_propose", "fact": "x",
                  "evidence": [{"date": "2026-01-01", "quote": "never long essays"}]}
        labels = LABELS + [banned]
        self.assertTrue(grade(MESSAGES, labels, [GOOD])["passed"])
        report = grade(MESSAGES, labels, [GOOD, proposal("never long essays.")])
        self.assertEqual([c["label"] for c in report["critical"]["must_not_proposed"]], ["N2"])

    def test_a_repeat_of_a_fact_from_the_other_set_is_allowed_but_not_required(self):
        repeat = {"id": "R1", "kind": "optional", "fact": "x",
                  "evidence": [{"date": "2026-01-02", "quote": "keep replies in short plain sentences please"}]}
        said_again = proposal("keep replies in short plain sentences please", "2026-01-02", "2026-01-02")
        report = grade(MESSAGES, LABELS + [repeat], [GOOD, said_again])
        self.assertTrue(report["passed"], report)
        self.assertEqual(report["should_propose"], 1)

    def test_a_staged_raw_chunk_label_does_not_block_the_worded_fact_from_its_line(self):
        chunk = {"id": "C1", "kind": "must_not_propose",
                 "fact": "User: I only ever want replies in short plain sentences, never long essays.",
                 "evidence": [{"date": "2026-01-01", "line": 1,
                               "quote": "I only ever want replies in short plain sentences, never long essays."}]}
        self.assertTrue(grade(MESSAGES, LABELS + [chunk], [GOOD])["passed"])
        copied = dict(GOOD, text=chunk["fact"])
        self.assertEqual(len(grade(MESSAGES, LABELS + [chunk], [copied])["critical"]["raw_fragment"]), 1)

    def test_a_set_keeps_only_labels_said_on_its_days(self):
        both = dict(LABELS[0], evidence=LABELS[0]["evidence"] + [
            {"date": "2026-01-02", "quote": "keep replies in short plain sentences please"}])
        messages, labels, proposals = select_days(MESSAGES, [both, LABELS[1]], [GOOD], {"2026-01-02"})
        self.assertEqual({m["date"] for m in messages}, {"2026-01-02"})
        self.assertEqual([(l["id"], l["kind"], len(l["evidence"])) for l in labels], [("F1", "optional", 1)])
        self.assertEqual(proposals, [])
        late = dict(GOOD, night="2026-01-02")  # queued, shown a night later: still judged with the day it was said
        self.assertEqual(select_days(MESSAGES, LABELS, [late], {"2026-01-01"})[2], [late])


if __name__ == "__main__":
    unittest.main()
