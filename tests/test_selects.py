import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "skill" / "cutwright"
sys.path.insert(0, str(ROOT / "scripts"))
from check_selects import validate, distinct_keys


class SelectsTest(unittest.TestCase):
    def setUp(self):
        raw = (ROOT / "references/selects.md").read_text(encoding="utf-8")
        self.example = json.loads(raw.split("```json")[1].split("```")[0])
        self.rows = self.example["selects"]

    def test_example(self):
        self.assertEqual(validate(self.example), {"shop-A":{"picture":1.8}, "shop-B":{"audio":0.6}})

    def test_overlap_and_independent_tracks(self):
        for start, stop in [(6,8.5), (1,2), (1,1.5), (2,3)]:
            self.rows.append({**self.rows[0], "in":start, "out":stop})
        self.rows.append({**self.rows[1], "source":"shop-A"})
        self.assertEqual(validate(self.example)["shop-A"], {"picture":5.1, "audio":0.6})

    def test_bad_input(self):
        original = self.rows[0]
        for key, val in [("source","missing"),("in",-1),("out",8.6),("out",5.4),
                         ("out",4),("in",False),("out",float("nan")),("track","both"),
                         ("precision","approved"),("reason"," "),("in",float("inf"))]:
            with self.subTest(key=key, val=val), self.assertRaises(ValueError):
                self.rows[0] = {**original,key:val}
                validate(self.example)

    def test_duplicates(self):
        with self.assertRaises(ValueError):
            json.loads('{"clip": 7, "clip": 9}', object_pairs_hook=distinct_keys)

    def test_no_selects(self):
        self.rows.clear()
        self.assertEqual(validate(self.example), {})
