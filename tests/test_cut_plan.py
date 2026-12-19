import json
import subprocess
import sys
import tempfile
import unittest
from copy import deepcopy
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "skill" / "cutwright"
sys.path.insert(0, str(ROOT / "scripts"))
from cut_plan import rate, tc_frames
from rough_cut import load, run

SAMPLE = ROOT / "references" / "example.json"


def from_seconds(plan):
    doc = {"sources": {}, "selects": []}
    for key, src in plan["sources"].items():
        doc["sources"][key] = src["frames"]/24
        for track, spans in src.pop("verified").items():
            for a, b in spans:
                doc["selects"].append({"source": key, "track": track, "in": a/24, "out": b/24,
                                       "precision": "verified", "reason": "synthetic test"})
    plan["selects"] = doc
    return doc


class PlanTest(unittest.TestCase):
    def setUp(self):
        self.plan = load(SAMPLE)

    def test_distinct_clocks_and_split_edits(self):
        result = run("check", self.plan)
        self.assertEqual(result["start_tc"], "01:00:00:00")
        self.assertEqual(result["source_tc"]["turn-1"], "10:00:00:00")
        self.assertEqual(result["start_frame"], 86400)
        self.assertEqual(result["duration_frames"], 96)
        self.assertEqual(result["picture_cuts"], [48])
        self.assertEqual(result["placements"][1],
                         {"id": "flip", "track": "V1", "source": "turn-1",
                          "uid": "clip-2", "src": [24, 72],
                          "rec": [48, 96], "absolute": [86448, 86496]})
        self.assertEqual(result["splits"][0]["L_tail"], 6)
        self.assertEqual(result["splits"][1]["J_lead"], 12)
        self.assertEqual(result["gaps"]["A3"], [[0, 48], [72, 96]])

    def test_source_and_timeline_rates(self):
        self.assertEqual(rate(23.976), Fraction(24000, 1001))
        self.assertEqual(rate(24.0), 24)
        self.assertEqual(tc_frames("01:00:00;00", rate(29.97)), 107892)
        self.assertEqual(tc_frames("00:01:00;04", rate("60000/1001")), 3600)
        self.assertEqual(tc_frames("00:01:00:00", rate(29.97)), 1800)
        for tc, fps in [("00:01:00;01", 29.97), ("00:01:00;00", 24),
                        ("00:00:00:24", 24), ("01:60:00:00", 30), ("24:00:00:00", 30)]:
            with self.subTest(tc=tc), self.assertRaises(ValueError):
                tc_frames(tc, rate(fps))
        self.plan["sources"]["wait-1"]["fps"] = "24000/1001"
        with self.assertRaisesRegex(ValueError, "conform"):
            run("check", self.plan)

    def test_embedded_verified_selects_only(self):
        doc = from_seconds(self.plan)
        self.assertEqual(run("check", self.plan)["duration_frames"], 96)
        for change in [{"precision": "estimate"}, {"in": 0.501}, {"track": "audio"}, {"out": 2}]:
            plan = deepcopy(self.plan)
            plan["selects"]["selects"][0].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                run("check", plan)
        doc["sources"]["wait-1"] += 1
        with self.assertRaisesRegex(ValueError, "duration mismatch"):
            run("check", self.plan)

    def test_source_edits_and_sync_guards(self):
        for index, changes in [
            (0, {"at": True}), (0, {"at": 1}), (0, {"at": 0.5}), (0, {"at": -1}),
            (0, {"id": "flip"}), (0, {"src": [30, 30]}), (0, {"src": [-1, 60]}),
            (0, {"src": [12, 97]}), (1, {"at": 47}), (1, {"at": 49}), (1, {"source": "guess"}),
            (1, {"speed": 90}), (2, {"track": "V2"}), (3, {"track": "A1"}),
            (3, {"sync": "wait"}), (3, {"at": 35}), (4, {"at": 73}), (4, {"track": "A99"}),
            (4, {"src": [1, 25]}), (4, {"source": "turn-1"}),
        ]:
            plan = deepcopy(self.plan)
            plan["edits"][index].update(changes)
            with self.subTest(index=index, changes=changes), self.assertRaises(ValueError):
                run("check", plan)

    def test_single_frame_and_adjacent_ranges(self):
        self.plan["edits"][-1]["src"] = [0, 1]
        self.plan["edits"].append({"id": "tail", "source": "voice-1", "track": "A3",
                                   "src": [1, 24], "at": 49})
        self.assertEqual(run("check", self.plan)["gaps"]["A3"], [[0, 48], [72, 96]])

    def test_early_announcement_requires_an_annotated_cue(self):
        call = self.plan["edits"][-1]
        call["at"] = 36
        with self.assertRaisesRegex(ValueError, "12 frames early"):
            run("check", self.plan)
        # Moving the in-point past the first syllable cannot bypass the rest of the protected sound.
        call["src"] = [4, 24]
        with self.assertRaisesRegex(ValueError, "12 frames early"):
            run("check", self.plan)
        self.plan.pop("cues")
        self.assertEqual(run("check", self.plan)["cue_checks"], [])

    def test_reveal_moves_with_picture_and_protects_every_placement(self):
        self.plan["cues"][0]["frame"] = 25
        with self.assertRaisesRegex(ValueError, "1 frames early"):
            run("check", self.plan)
        self.plan["cues"][0]["frame"] = 24
        self.plan["edits"].append({"id": "copy", "source": "voice-1", "track": "A4",
                                   "src": [12, 24], "at": 35})
        with self.assertRaisesRegex(ValueError, "copy"):
            run("check", self.plan)
        self.plan["cues"][0]["frame"] = 72
        with self.assertRaisesRegex(ValueError, "trimmed reveal"):
            run("check", self.plan)

    def test_offline_cli_no_sdk_or_writes_and_reject_duplicate_keys(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work, "input.json")
            cmd = [sys.executable, "-B", str(ROOT / "scripts" / "rough_cut.py"), "check", str(path)]
            path.write_bytes(SAMPLE.read_bytes())
            ok = subprocess.run(cmd, cwd=work, capture_output=True, check=True)
            self.assertEqual(json.loads(ok.stdout)["status"], "checked")
            path.write_text('{"fps":24,"fps":30}')
            bad = subprocess.run(cmd, cwd=work, capture_output=True)
            self.assertEqual(bad.returncode, 2)
            self.assertIn("duplicate", json.loads(bad.stderr)["error"])
            self.assertEqual(list(Path(work).iterdir()), [path])
