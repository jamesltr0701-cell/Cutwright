"""Evidence supplied by the reviewer is separate from edit suitability and authority."""
import json
import subprocess
import sys
import unittest
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "skill" / "cutwright"
sys.path.insert(0, str(ROOT / "scripts"))
from review import assess
from rough_cut import load, run


class ReviewTest(unittest.TestCase):
    def setUp(self):
        self.plan = load(ROOT / "references" / "example.json")
        self.check = dict(source="wait-1", kind="action", window=[52, 60],
                          expected="Exit to the right", covered=[[52, 60]], result="match",
                          observed="Parcel, coat and heel cross the edge", at=58)
        self.plan["review"] = [self.check]

    def report(self):
        return assess(self.plan["sources"], self.plan["review"])[0]

    def test_missing_state_and_wrong_state_are_distinct(self):
        self.check.update(kind="state", observed="Street clothes on the platform")
        self.check.pop("expected")
        self.assertEqual(self.report()["issues"], ["missing_expected"])
        self.check.update(expected="Uniform until the station cut", result="mismatch")
        self.assertEqual(self.report()["issues"], ["mismatch"])
        with self.assertRaisesRegex(ValueError, "review hold"):
            run("check", self.plan)

    def test_endpoints_and_noncontiguous_sampling(self):
        self.check.update(covered=[[59, 60], [50, 53]])
        self.assertEqual(self.report()["missing"], [[53, 59]])
        with self.assertRaisesRegex(ValueError, "unseen"):
            run("check", self.plan)
        self.check["covered"].extend([[55, 59], [52, 55], [56, 58]])
        self.assertFalse(self.report()["hold"])

    def test_open_space_vanish_vs_exit_and_missing_decisive_frame(self):
        self.assertFalse(run("check", self.plan)["review"][0]["hold"])
        self.check.update(observed="Subject vanishes without reaching the edge", result="mismatch")
        self.assertTrue(self.report()["hold"])
        self.check.pop("at")
        self.check.update(result="match")
        self.assertIn("unconfirmed_action", self.report()["issues"])

    def test_salvage_audio_on_failed_picture_and_keep_earlier_picture(self):
        self.check.update(window=[60, 66], covered=[], result="unknown", at=None)
        out = run("check", self.plan)
        self.assertTrue(out["review"][0]["hold"])
        self.assertEqual([p["src"] for p in out["placements"] if p["source"] == "wait-1"],
                         [[12, 60], [12, 66]])
        self.check.update(kind="sound")
        with self.assertRaisesRegex(ValueError, "unheard"):
            run("check", self.plan)

    def test_reported_match_cannot_promote_a_candidate(self):
        self.plan["sources"]["wait-1"]["verified"].pop("picture")
        with self.assertRaisesRegex(ValueError, "outside a verified"):
            run("check", self.plan)

    def test_revision_cannot_drop_unreviewed_tail(self):
        self.check.update(window=[60, 66], covered=[], result="unknown", at=None)
        new = deepcopy(self.plan)
        new.pop("review")
        new["timeline"] = "Second"
        new["revision"] = dict(base_id="old", feedback="move voice", change=["call"])
        new["edits"][-1]["at"] += 1
        with self.assertRaisesRegex(ValueError, "missing prior"):
            run("check", new, base=self.plan)

    def test_bad_windows_and_wrong_source(self):
        for diff in (dict(window=[-1, 5]), dict(at=60), dict(covered=[[51, True]]),
                     dict(kind="both"), dict(source="other"), dict(covered=[[92, 97]])):
            with self.subTest(diff=diff), self.assertRaises(ValueError):
                assess(self.plan["sources"], [{**self.check, **diff}])

    def test_documented_stdin_and_exit_codes(self):
        doc = json.loads((ROOT / "references/selects.md").read_text(encoding="utf-8")
                         .split("```json")[-1].split("```")[0])
        for data, code in [(doc, 1), (self.plan, 0), ({}, 2)]:
            r = subprocess.run([sys.executable, "-B", str(ROOT / "scripts/review.py"), "-"],
                               input=json.dumps(data), text=True, capture_output=True)
            self.assertEqual(r.returncode, code, r.stderr)
            if code == 1:
                self.assertEqual(json.loads(r.stdout)[0]["missing"], [[89, 96]])
