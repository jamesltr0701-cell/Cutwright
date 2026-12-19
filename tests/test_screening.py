"""No original footage, production projects or Resolve SDK required."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from fake_resolve import Resolve
from test_director_cut import put

ROOT = Path(__file__).resolve().parents[1] / "skill" / "cutwright"
sys.path.insert(0, str(ROOT / "scripts"))
import screening
import closeout
import director_cut
from rough_cut import load


def note(kind, track, lo, hi, why, check=None):
    row = dict(kind=kind, track=track, src=[lo, hi], why=why)
    if check:
        row["check"] = check
    return row


def command(name, args, data):
    return subprocess.run([sys.executable, "-B", str(ROOT / "scripts" / name), *map(str, args)],
                          input=data if isinstance(data, str) else json.dumps(data),
                          text=True, capture_output=True)


class Journal(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.journal = self.folder / "unseen"
        self.a = dict(source="raw-blue-r2", frames=96, fps=24, picture=[[10, 55], [68, 72]],
                      audio=[[0, 24]], risk=[68, 72], notes=[
                          note("pick", "picture", 10, 55, "Keep the held breath"),
                          note("pick", "audio", 0, 12, "Pour"),
                          note("fault", "picture", 68, 72, "A third hand appears", "joints"),
                          note("question", "picture", 68, 72, "Possible line crossing", "axis")])
        self.b = dict(source="raw-grey-r1", frames=96, fps=24, picture=[[0, 1], [10, 11]],
                      audio=[], notes=[note("pick", "picture", 0, 11, "Possible exit")])
        self.batch = dict(project="indoor", takes=[self.a, self.b])
        self.order = [self.a["source"], self.b["source"]]

    def prepare(self):
        self.seal = screening.seal(self.journal, self.batch)
        self.receipt = self.seal["receipt"]
        view = screening.slate(self.journal, self.receipt, self.order)
        self.reply = dict(viewing=view["viewing"], watched=["T01", "T02"],
                          director="I prefer the second entrance.")

    def test_neutral_first_pass_and_preserved_disagreement(self):
        self.prepare()
        result = screening.slate(self.journal, self.receipt, self.order)
        self.assertEqual(set(self.seal), {"receipt", "status", "order"})
        self.assertEqual(set(result), {"viewing", "status", "order"})
        self.assertEqual(result["order"], ["T01", "T02"])
        first = self.journal / "first.json"
        original = first.read_bytes()
        self.assertEqual(self.journal.stat().st_mode & 0o077, 0)
        self.assertEqual(first.stat().st_mode & 0o077, 0)
        self.a["notes"].clear()
        shared = screening.exchange(self.journal, self.receipt, self.reply)
        self.assertEqual(shared["assessment"]["T01"]["notes"][0]["why"], "Keep the held breath")
        self.assertEqual(shared["response"]["response"], self.reply)
        self.assertEqual(original, first.read_bytes())
        self.assertEqual(screening.reopen(self.journal, shared["exchange_sha256"]), shared)
        self.assertEqual(screening.slate(self.journal, self.receipt, self.order), result)

    def test_reject_missing_reordered_or_wrong_originals(self):
        self.prepare()
        for order in (self.order[:1], list(reversed(self.order)), ["v3", self.order[1]]):
            with self.assertRaises(ValueError):
                screening.slate(self.journal, self.receipt, order)
        with self.assertRaises(ValueError):
            screening.slate(self.journal, "another", self.order)

    def test_incomplete_director_viewing_stays_private(self):
        self.prepare()
        for changes in (dict(watched=["T01"]), dict(watched=["T01", "T01"]),
                        dict(watched=["T01", "T03"]), dict(viewing="other"), dict(director="")):
            with self.assertRaises(ValueError):
                screening.exchange(self.journal, self.receipt, dict(self.reply, **changes))
        self.assertFalse((self.journal / "response.json").exists())
        with self.assertRaises(FileNotFoundError):
            screening.reopen(self.journal, self.receipt)

    def test_no_overwrite_or_silent_history_change(self):
        self.prepare()
        with self.assertRaises(FileExistsError):
            screening.seal(self.journal, self.batch)
        result = screening.exchange(self.journal, self.receipt, self.reply)
        token = result["exchange_sha256"]
        with self.assertRaises(FileExistsError):
            screening.exchange(self.journal, self.receipt, dict(self.reply, director="Other"))
        for name in ("first.json", "response.json"):
            path = self.journal / name
            saved = path.read_bytes()
            path.write_text('{"changed":true}', encoding="utf-8")
            with self.assertRaises(ValueError):
                screening.reopen(self.journal, token)
            path.write_bytes(saved)

    def test_no_following_symlinks_or_world_readable_entries(self):
        self.prepare()
        file = self.journal / "first.json"
        file.chmod(0o644)
        with self.assertRaises(ValueError):
            screening.slate(self.journal, self.receipt, self.order)
        file.chmod(0o600)
        other = self.folder / "original"
        file.rename(other)
        file.symlink_to(other)
        with self.assertRaises(ValueError):
            screening.slate(self.journal, self.receipt, self.order)

    def test_partial_picture_and_unheard_audio_stay_explicit(self):
        reports = screening.review_batch(self.batch)
        first, second = reports.values()
        self.assertEqual(second["coverage"]["picture"]["mode"], "partial")
        self.assertEqual(second["coverage"]["audio"]["mode"], "unavailable")
        self.assertEqual(second["notes"][0]["missing"], [[1, 10]])
        self.assertTrue(second["notes"][0]["provisional"])
        self.assertFalse(first["notes"][0]["provisional"])
        self.assertEqual({p["check"] for p in first["risk_pending"]},
                         {"axis", "face", "torso", "balance", "causality", "liquid",
                          "surroundings", "offscreen"})
        self.assertEqual([n["kind"] for n in first["notes"][-2:]], ["fault", "question"])

    def test_risky_process_and_unheard_sound_require_direct_evidence(self):
        for bad in (note("fault", "picture", 0, 11, "missing step"),
                    note("pick", "audio", 0, 1, "door"),
                    note("observed", "picture", 0, 1, "noise", "offscreen"),
                    note("approved", "picture", 0, 1, "unauthorized"),
                    note("fault", "picture", 0, 1, "leak", "bogus")):
            with self.assertRaises(ValueError):
                screening.evidence(dict(self.b, notes=[bad]))
        self.b["notes"].append(note("question", "audio", 0, 12, "Need original", "offscreen"))
        self.assertTrue(screening.evidence(self.b)["notes"][-1]["provisional"])

    def test_only_overlapping_track_is_flagged(self):
        self.a["notes"].append(note("fault", "picture", 10, 11, "Duplicate prop"))
        self.a["notes"].append(note("pick", "picture", 11, 14, "Clear"))
        notes = screening.evidence(self.a)["notes"]
        self.assertEqual(notes[0]["review_first"], [4])
        self.assertFalse(notes[1]["provisional"])
        self.assertFalse(notes[-1]["provisional"])

    def test_empty_or_duplicate_source_fails_before_sealing(self):
        for takes in ([], [self.a, self.a], [dict(self.b, notes=[])],
                      [dict(self.a, picture=[[False, 1]])]):
            with self.assertRaises(ValueError):
                screening.seal(self.journal, dict(self.batch, takes=takes))
            self.assertFalse(self.journal.exists())

    def test_risk_checks_stay_separate_across_apparent_clear_exit(self):
        take = dict(self.a, picture=[[0, 96]], audio=[[0, 96]], risk=[25, 31], notes=[
            note("pick", "picture", 22, 31, "Looks convincing at speed"),
            note("pick", "audio", 26, 30, "Pour")])
        for dimension in screening.PICTURE:
            take["notes"].append(note("observed", "picture", 25, 31, "Compared", dimension))
        result = screening.evidence(take)
        self.assertFalse(result["notes"][0]["provisional"])
        self.assertTrue(result["notes"][1]["provisional"])
        self.assertEqual(result["risk_pending"], [dict(check="offscreen", unconfirmed=[[25, 31]])])
        take["notes"].append(note("observed", "audio", 25, 31, "Auditioned", "offscreen"))
        take["notes"][-2]["src"] = [25, 30]
        result = screening.evidence(take)
        self.assertTrue(result["notes"][0]["provisional"])
        self.assertFalse(result["notes"][1]["provisional"])
        self.assertEqual(result["risk_pending"], [dict(check="surroundings", unconfirmed=[[30, 31]])])
        with self.assertRaises(ValueError):
            screening.evidence(dict(take, risk=[25, 26]))

    def test_private_cli_does_not_echo_errors(self):
        for raw in ('{"HIDDEN":1,"HIDDEN":2}', dict(self.batch, HIDDEN=12)):
            result = command("screening.py", ["seal", self.journal], raw)
            self.assertEqual(result.returncode, 2)
            self.assertNotIn("HIDDEN", result.stdout + result.stderr)
            self.assertNotIn("Traceback", result.stderr)


class Closeout(unittest.TestCase):
    setUp = Journal.setUp
    prepare = Journal.prepare

    def rig(self):
        self.r = Resolve(load(ROOT / "references/example.json"))
        self.project = self.r.project
        self.timeline = self.project.original
        x, y, z = self.project.pool.clips
        self.shot = put(self.timeline, "V1", x, 0, 12, 54)
        put(self.timeline, "V1", y, 42, 24, 60)
        put(self.timeline, "V2", x, 48, 12, 18)
        put(self.timeline, "A1", x, 0, 0, 15)
        put(self.timeline, "A2", x, 12, 0, 24)
        self.timeline.disabled.add(("audio", 2))
        put(self.timeline, "A3", z, 36, 0, 42)
        put(self.timeline, "S1", None, 1, 0, 4)
        self.inspect()

    def inspect(self):
        self.inspection = director_cut.run("inspect", project_id=self.project.identity,
                                           base_id=self.timeline.identity, resolve=self.r)
        snap = self.inspection["snapshot"]
        self.spec = dict(project=self.batch["project"], project_id=self.project.identity,
                         base_id=self.timeline.identity, base_sha256=self.inspection["base_sha256"],
                         bindings={self.a["source"]: dict(media="clip-1",
                             signature=snap["sources"]["clip-1"]["signature"], basis="original checked")})

    def setup_comparison(self):
        self.rig()
        self.prepare()
        self.record = screening.exchange(self.journal, self.receipt, self.reply)

    def compare(self):
        return closeout.compare(self.record, self.inspection, self.spec)

    def test_repeat_counts_per_placement_and_source_union_per_track(self):
        self.setup_comparison()
        result = self.compare()
        item, other = result["takes"]
        self.assertFalse(other["bound"])
        self.assertEqual(len(result["unresolved"]), 2)
        self.assertEqual(len(result["disabled"]), 1)
        self.assertEqual(len(result["subtitles"]), 1)
        self.assertEqual(item["tracks"]["picture"]["unique_frames"], 42)
        self.assertEqual(item["tracks"]["picture"]["placed_frames"], 48)
        self.assertEqual(item["tracks"]["audio"]["unique_frames"], 15)
        pick, audio, fault, question = item["comparisons"]
        self.assertEqual(pick["mapped"]["placements"], 2)
        self.assertEqual(pick["not_matched"], [[10, 12], [54, 55]])
        self.assertEqual(pick["overlaps"][1]["rec"], [48, 54])
        self.assertEqual(audio["overlaps"][0]["rec"], [0, 12])
        self.assertEqual(fault["overlaps"], [])
        self.assertEqual(question["overlaps"], [])
        self.assertFalse(any(result["facts"].values()))
        self.assertEqual(result["playback"], "unreviewed")
        self.assertEqual(self.project.writes, [])
        self.assertEqual(len(self.project.versions), 1)

    def test_used_outside_recommendation_and_coverage(self):
        self.rig()
        self.shot.source, self.shot.out = 48, 90
        self.inspect()
        self.prepare()
        self.record = screening.exchange(self.journal, self.receipt, self.reply)
        a = self.compare()["takes"][0]
        self.assertEqual(a["tracks"]["picture"]["items"][0]["unreviewed"], [[55, 68], [72, 90]])
        self.assertEqual(a["comparisons"][2]["overlaps"][0]["rec"], [20, 24])

    def test_retime_offline_and_mismatched_rate_are_unresolved(self):
        self.setup_comparison()
        self.shot.speed = 50
        self.inspect()
        self.assertEqual(self.compare()["takes"][0]["tracks"]["picture"]["unique_frames"], 6)
        self.shot.speed = 100
        for key, value in [("FPS", 30), ("Online Status", "Offline"), ("Frames", "106")]:
            saved = self.shot.media.properties[key]
            self.shot.media.properties[key] = value
            self.inspect()
            self.assertEqual(self.compare()["takes"][0]["tracks"]["picture"]["unique_frames"], 0)
            self.shot.media.properties[key] = saved

    def test_wrong_version_project_signature_and_timeline_are_blocked(self):
        self.setup_comparison()
        for key in ("project", "project_id", "base_id", "base_sha256"):
            with self.assertRaises(ValueError):
                closeout.compare(self.record, self.inspection, dict(self.spec, **{key: "other"}))
        original = deepcopy(self.inspection)
        self.inspection["snapshot"]["timeline"] = "Changed"
        with self.assertRaises(ValueError):
            self.compare()
        self.inspection = original
        link = self.spec["bindings"][self.a["source"]]
        self.spec["bindings"][self.b["source"]] = link
        with self.assertRaises(ValueError):
            self.compare()
        del self.spec["bindings"][self.b["source"]]
        link["signature"] = "different"
        with self.assertRaises(ValueError):
            self.compare()

    def test_export_does_not_confirm_publication_or_approve_asset(self):
        self.setup_comparison()
        self.spec.update(facts={"export": [dict(subject="English file", status="confirmed", basis="QC")]},
                         work=[dict(finding="Pause earned", basis="comparison")])
        result = self.compare()
        self.assertEqual(result["facts"]["asset_approval"], [])
        self.assertEqual(result["facts"]["publication"], [])
        self.assertEqual(result["retrospective"]["work"]["status"], "recorded")
        self.assertEqual(result["retrospective"]["production"]["status"], "pending")
        self.assertFalse(result["measurements"])

    def test_measurements_need_sources_and_have_no_universal_threshold(self):
        rows = [dict(variant="A", metric=metric, actual=x, reference=y, basis="meter",
                     reference_basis="brief") for metric, x, y in
                (("integrated_lufs", -18, -16), ("music_end_s", 23.6, 24),
                 ("video_kbps", 12340, 12000))]
        reports = closeout.compare_measurements(rows)
        self.assertEqual([r["delta"] for r in reports], [-2, -0.4, 340])
        self.assertTrue(all("pass" not in r for r in reports))
        for diff in (dict(reference_basis=""), dict(actual=True), dict(actual=float("nan"))):
            with self.assertRaises(ValueError):
                closeout.compare_measurements([dict(rows[0], **diff)])

    def test_private_cli_whole_cycle(self):
        self.rig()
        def run(*args, data):
            return command("screening.py", args, data)
        response = run("seal", self.journal, data=self.batch)
        self.assertEqual(response.returncode, 0)
        token = json.loads(response.stdout)["receipt"]
        listing = run("slate", self.journal, token, data=self.order)
        view = json.loads(listing.stdout)
        self.assertEqual(view["order"], ["T01", "T02"])
        self.assertTrue(all(x not in response.stdout + listing.stdout
                            for x in ["held breath", "raw-blue", "third hand", "axis", "fault", "rank"]))
        answer = dict(viewing=view["viewing"], watched=view["order"], director="Second")
        inspection = self.folder / "inspection.json"
        inspection.write_text(json.dumps(self.inspection), encoding="utf-8")
        def finish(receipt):
            return command("closeout.py", [self.journal, receipt, inspection], self.spec)
        self.assertEqual(finish(token).returncode, 2)
        shared = run("exchange", self.journal, token, data=answer)
        self.assertEqual(shared.returncode, 0)
        exchange = json.loads(shared.stdout)
        self.assertEqual(exchange["response"]["response"]["director"], "Second")
        again = run("reopen", self.journal, exchange["exchange_sha256"], data="")
        self.assertEqual(json.loads(again.stdout), exchange)
        rejected = run("exchange", self.journal, token, data=answer)
        self.assertEqual(rejected.returncode, 2)
        self.assertNotIn("Second", rejected.stdout + rejected.stderr)
        closed = finish(exchange["exchange_sha256"])
        self.assertEqual(closed.returncode, 0, closed.stderr)
        result = json.loads(closed.stdout)
        self.assertEqual(result["takes"][0]["routing"], dict(technical=[2], director=[3],
                         candidates=[0, 1], discuss_salvage=True, reshoot_authorized=False))
        self.assertEqual(result["timeline_id"], self.timeline.identity)
        self.assertEqual(self.project.writes, [])
        self.assertEqual(self.inspection["base_sha256"], result["base_sha256"])

    def test_documented_batch_and_closeout_round_trip(self):
        def examples(name):
            doc = (ROOT / "references" / name).read_text(encoding="utf-8")
            return [json.loads(s.split("```")[0]) for s in doc.split("```json")[1:]]
        self.batch, self.order, self.reply = examples("screening.md")
        self.a, self.b = self.batch["takes"]
        self.rig()
        seal = screening.seal(self.journal, self.batch)
        view = screening.slate(self.journal, seal["receipt"], self.order)
        self.reply["viewing"] = view["viewing"]
        self.record = screening.exchange(self.journal, seal["receipt"], self.reply)
        spec, = examples("closeout.md")
        spec["base_sha256"] = self.inspection["base_sha256"]
        spec["bindings"]["blue-r2"]["signature"] = self.inspection["snapshot"]["sources"]["clip-1"]["signature"]
        self.spec = spec
        report = self.compare()
        self.assertEqual(report["measurements"][0]["delta"], -0.4)
        self.assertEqual(report["takes"][0]["tracks"]["picture"]["unique_frames"], 42)
        self.assertEqual(report["retrospective"]["production"]["status"], "recorded")
        self.assertFalse(report["facts"]["publication"])
        self.assertFalse(self.project.writes)

    def test_half_open_math_against_individual_frame_sets(self):
        placements = [dict(item=str(i), lane="V1", src=[a, b], rec=[i*10, i*10+b-a])
                      for i, (a, b) in enumerate([(0, 3), (2, 6), (0, 3), (7, 8)])]
        for a in range(9):
            for b in range(a+1, 10):
                result = closeout.contrast(dict(src=[a, b]), placements, 9)
                expected = [(p["item"], n, p["rec"][0]+n-p["src"][0]) for p in placements
                            for n in range(*p["src"]) if a <= n < b]
                hits = [(p["item"], n, t) for p in result["overlaps"]
                        for n, t in zip(range(*p["src"]), range(*p["rec"]))]
                self.assertEqual(hits, expected)
                indices = {n for _, n, _ in expected}
                self.assertEqual(result["mapped"]["unique_frames"], len(indices))
                self.assertEqual(result["mapped"]["placed_frames"], len(expected))
                self.assertEqual({n for pair in result["not_matched"] for n in range(*pair)},
                                 set(range(a, b)) - indices)
