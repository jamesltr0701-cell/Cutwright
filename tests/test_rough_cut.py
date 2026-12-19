import json
import sys
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from fake_resolve import Resolve, Timeline

ROOT = Path(__file__).resolve().parents[1] / "skill" / "cutwright"
sys.path.insert(0, str(ROOT / "scripts"))
from rough_cut import load, run
from cut_plan import digest


class AssemblyTest(unittest.TestCase):
    def setUp(self):
        self.plan = load(ROOT / "references" / "example.json")
        self.resolve = Resolve(self.plan)
        self.project = self.resolve.project
        self.pool = self.project.pool

    def call(self, action, **options):
        return run(action, self.plan, resolve=self.resolve, **options)

    def preview(self):
        return self.call("preview")["preview_sha256"]

    def build(self):
        return self.call("apply", approve=self.preview())

    def test_read_only_and_authorization(self):
        result = self.call("preview")
        self.assertNotIn("/fiction", json.dumps(result))
        self.assertEqual(result["previous_timeline_id"], "original-id")
        for options in [{}, {"approve": "yes"}, {"approve": result["plan_sha256"]}]:
            with self.assertRaises(ValueError):
                self.call("apply", **options)
        for action in ("preview", "check", "verify"):
            with self.assertRaises(ValueError):
                self.call(action, approve=result["preview_sha256"])
        self.plan["approved"] = True
        with self.assertRaises(ValueError):
            self.call("apply", approve=result["preview_sha256"])
        self.assertEqual(self.project.writes, [])

    def test_changes_between_preview_and_apply(self):
        proof = self.preview()
        self.plan["edits"][-1]["at"] += 1
        with self.assertRaisesRegex(ValueError, "stale"):
            self.call("apply", approve=proof)
        self.plan["edits"][-1]["at"] -= 1
        self.pool.clips[1].properties["File Path"] = "/fiction/replaced"
        with self.assertRaisesRegex(ValueError, "stale"):
            self.call("apply", approve=proof)
        self.assertEqual(self.project.writes, [])

    def test_pin_sources_and_destination_bin(self):
        first = self.call("preview")
        self.pool.bin_id = "different-bin"
        with self.assertRaisesRegex(ValueError, "stale"):
            self.call("apply", approve=first["preview_sha256"])
        self.plan["sources"]["wait-1"]["signature"] = first["source_signatures"]["wait-1"]
        self.pool.clips[0].properties["File Path"] = "/fiction/relinked"
        with self.assertRaisesRegex(ValueError, "signature"):
            self.call("preview")
        self.assertFalse(self.project.writes)

    def test_media_preflight_before_create(self):
        proof = self.preview()
        for field, value in [("FPS", 25), ("Online Status", "Offline"), ("Type", "Video"),
                             ("Start TC", "00:00:00:00"), ("Field Dominance", "Upper"),
                             ("Frames", "90")]:
            with self.subTest(field=field), patch.dict(self.pool.clips[0].properties, {field: value}):
                with self.assertRaises(ValueError):
                    self.call("apply", approve=proof)
        self.pool.clips.append(self.pool.clips[0])
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            self.call("apply", approve=proof)
        self.pool.clips.pop()
        self.pool.clips.pop()
        with self.assertRaisesRegex(ValueError, "missing"):
            self.call("apply", approve=proof)
        self.plan["sources"]["voice-1"]["uid"] = "nested-original-id"
        with self.assertRaisesRegex(ValueError, "timeline used"):
            self.call("preview")
        self.assertEqual(self.project.writes, [])

    def test_project_pins_and_preexisting_timeline(self):
        proof = self.preview()
        for key, value in [("timelineFrameRate", "25"), ("timelineDropFrameTimecode", "1"),
                           ("timelineInterlaceProcessing", "1")]:
            with patch.dict(self.project.settings, {key: value}), self.assertRaises(ValueError):
                self.call("apply", approve=proof)
        with patch.object(self.project, "identity", "other"), self.assertRaises(ValueError):
            self.call("apply", approve=proof)
        self.project.original.name = "draw V01"
        with self.assertRaisesRegex(ValueError, "name taken"):
            self.call("apply", approve=proof)
        self.assertEqual(self.project.writes, [])

    def test_create_restore_and_readback_including_audio_duration_fallback(self):
        self.pool.clips[2].properties.update(Frames="", Duration="00:00:02:00")
        built = self.build()
        self.assertEqual(built["status"], "assembled")
        self.assertEqual(built["playback"], "unreviewed")
        self.assertEqual(built["items"], 5)
        self.assertIs(self.project.active, self.project.original)
        self.assertEqual(self.project.original.GetEndFrame(), 86400)
        self.assertEqual(self.project.original.tracks, {"video": [[]], "audio": [[]], "subtitle": []})
        pulls = [(q["startFrame"], q["endFrame"], q["recordFrame"], q["mediaType"], q["trackIndex"])
                 for q in self.pool.requests]
        self.assertEqual(pulls, [(12, 60, 86400, 1, 1), (24, 72, 86448, 1, 1),
                                 (12, 66, 86400, 2, 1), (12, 72, 86436, 2, 2),
                                 (0, 24, 86448, 2, 3)])
        writes = self.project.writes.copy()
        checked = self.call("verify", timeline_id=built["timeline_id"])
        self.assertEqual(checked["structure"], "matched")
        self.assertEqual(checked["status"], "verified")
        self.assertEqual(self.project.writes, writes)

    def test_cannot_append_to_empty_returned_old_timeline(self):
        proof = self.preview()
        with patch.object(self.pool, "CreateEmptyTimeline", return_value=self.project.original):
            with self.assertRaisesRegex(RuntimeError, "unexpected new timeline"):
                self.call("apply", approve=proof)
        self.assertEqual(self.project.writes, [])

    def test_empty_project_and_repeat_never_duplicates(self):
        self.project.active = None
        self.project.versions = []
        proof = self.preview()
        result = self.call("apply", approve=proof)
        self.assertEqual(result["previous"], "no previous timeline")
        writes = self.project.writes.copy()
        with self.assertRaisesRegex(ValueError, "name taken"):
            self.call("apply", approve=proof)
        with self.assertRaisesRegex(ValueError, "name taken"):
            self.call("preview")
        self.assertEqual(self.project.writes, writes)
        self.assertEqual(self.project.GetTimelineCount(), 1)

    def test_interrupted_append_stays_recoverable_and_retry_blocked(self):
        def interrupt(item):
            if len(self.pool.requests) == 2:
                raise KeyboardInterrupt()
        self.pool.after_append = interrupt
        proof = self.preview()
        with self.assertRaisesRegex(RuntimeError, "KeyboardInterrupt.*timeline-2.*restored"):
            self.call("apply", approve=proof)
        self.assertIs(self.project.active, self.project.original)
        self.assertEqual(self.project.versions[1].GetTrackCount("video"), 1)
        self.assertEqual(len(self.project.versions[1].tracks["video"][0]), 2)
        writes = self.project.writes.copy()
        with self.assertRaisesRegex(ValueError, "count"):
            self.call("verify", timeline_id="timeline-2")
        with self.assertRaisesRegex(ValueError, "name taken"):
            self.call("apply", approve=proof)
        self.assertEqual(self.project.writes, writes)
        self.pool.after_append = None
        self.plan["timeline"] = "Draw retry"
        self.assertEqual(self.build()["timeline_id"], "timeline-3")
        self.assertEqual(len(self.project.versions[1].tracks["video"][0]), 2)

    def test_switch_mid_append_never_writes_to_other_timeline(self):
        other = Timeline(self.project, "Other", "01:00:00:00", "unrelated")
        self.project.versions.append(other)
        self.pool.after_append = lambda _: setattr(self.project, "active", other)
        with self.assertRaisesRegex(RuntimeError, "current timeline changed.*left untouched"):
            self.build()
        self.assertIs(self.project.active, other)
        self.assertEqual(len(self.pool.requests), 1)
        self.assertEqual(other.GetEndFrame(), other.GetStartFrame())

    def test_restore_failure_is_reported_even_after_valid_readback(self):
        set_timeline = self.project.SetCurrentTimeline
        with patch.object(self.project, "SetCurrentTimeline",
                          side_effect=lambda t: False if t == self.project.original else set_timeline(t)):
            with self.assertRaisesRegex(RuntimeError, "restore failed"):
                self.build()
        self.assertEqual(self.call("verify", timeline_id="timeline-2")["items"], 5)

    def test_readback_rejects_wrong_end_even_if_return_count_is_right(self):
        self.pool.after_append = lambda item: setattr(item, "out", item.out+1)
        with self.assertRaisesRegex(RuntimeError, "readback mismatch"):
            self.build()
        self.assertIs(self.project.active, self.project.original)

    def test_stops_on_bad_first_item_and_empty_append_return(self):
        self.pool.after_append = lambda item: setattr(item, "track", ["audio", 2])
        with self.assertRaisesRegex(RuntimeError, "readback mismatch on wait"):
            self.build()
        self.assertEqual(len(self.pool.requests), 1)
        self.plan["timeline"] = "Another version"
        with patch.object(self.pool, "AppendToTimeline", return_value=[]):
            with self.assertRaisesRegex(RuntimeError, "append failed on wait"):
                self.build()
        self.assertIs(self.project.active, self.project.original)

    def test_drop_frame_absolute_and_source_offsets(self):
        self.plan.update(fps="30000/1001", start_tc="01:00:00;00")
        for s in self.plan["sources"].values():
            s["fps"] = 29.97
        for clip in self.pool.clips:
            clip.properties["FPS"] = "29.97"
        self.project.settings.update(timelineFrameRate=29.97, timelineDropFrameTimecode="1")
        create = self.pool.CreateEmptyTimeline

        def create_df(name, tc):
            timeline = create(name, tc)
            timeline.origin = 107892
            return timeline

        with patch.object(self.pool, "CreateEmptyTimeline", side_effect=create_df):
            self.assertEqual(self.build()["duration_frames"], 96)
        self.assertEqual(self.pool.requests[1]["recordFrame"], 107940)
        self.assertEqual(self.pool.requests[1]["startFrame"], 24)

    def test_mismatch_in_new_timeline_clock_aborts_before_append(self):
        self.plan["start_tc"] = "00:00:00:00"
        with self.assertRaisesRegex(RuntimeError, "origin mismatch"):
            self.build()
        self.assertEqual(self.pool.requests, [])
        self.assertIs(self.project.active, self.project.original)

    def test_verify_finds_placement_identity_speed_and_unplanned_items(self):
        uid = self.build()["timeline_id"]
        timeline = self.project.versions[1]
        item = timeline.tracks["audio"][1][0]
        writes = self.project.writes.copy()
        for key, value in [("start", 86436.1), ("end", 86495), ("source", 13),
                           ("media", self.pool.clips[0]), ("enabled", False), ("speed", 99)]:
            with self.subTest(key=key), patch.object(item, key, value), self.assertRaises(ValueError):
                self.call("verify", timeline_id=uid)
        with patch.object(timeline, "mute", True), self.assertRaises(ValueError):
            self.call("verify", timeline_id=uid)
        timeline.tracks["subtitle"].append([item])
        with self.assertRaises(ValueError):
            self.call("verify", timeline_id=uid)
        self.assertEqual(writes, self.project.writes)

    def revision(self):
        result = self.build()
        old = self.plan
        self.plan = deepcopy(old)
        self.plan["timeline"] = "Draw v02"
        self.plan["revision"] = {"base_id": result["timeline_id"], "change": ["call"],
                                 "feedback": "Let the result register for six frames."}
        self.plan["edits"][-1]["at"] += 6
        self.scope = dict(project_id=old["project_id"], base_id=result["timeline_id"],
                          base_sha256=digest(old), range=[48, 78], handles={"call": [0, 24]})
        return old

    def test_feedback_rebuild_keeps_both_versions(self):
        old = self.revision()
        preview = self.call("preview", base=old, scope=self.scope)
        self.call("apply", base=old, scope=self.scope, approve=preview["preview_sha256"])
        self.assertEqual(self.project.GetTimelineCount(), 3)
        self.assertIs(self.project.active, self.project.original)
        self.assertEqual(self.project.versions[1].tracks["audio"][2][0].start, 86448)
        self.assertEqual(self.project.versions[2].tracks["audio"][2][0].start, 86454)
        self.assertEqual(self.call("verify", base=old, timeline_id="timeline-3")["items"], 5)

    def test_self_declared_change_does_not_expand_plan_scope(self):
        old = self.revision()
        with self.assertRaisesRegex(ValueError, "separate --scope"):
            self.call("preview", base=old)
        self.plan["edits"][3]["src"] = [13, 72]
        self.plan["edits"][3]["at"] += 1
        self.plan["revision"]["change"].append("room")
        with self.assertRaisesRegex(ValueError, "outside commissioned"):
            self.call("preview", base=old, scope=self.scope)

    def test_reveal_bound_to_original_picture_source(self):
        old = self.revision()
        replacement = deepcopy(self.plan["sources"]["turn-1"])
        replacement["uid"] = "other-version"
        self.plan["sources"]["other"] = replacement
        self.plan["edits"][1]["source"] = "other"
        self.plan["edits"][3]["source"] = "other"
        self.plan["revision"]["change"] += ["room", "flip"]
        with self.assertRaisesRegex(ValueError, "changed reveal source"):
            self.call("check", base=old)

    def test_wrong_base_unlock_or_scope_drift(self):
        old = self.revision()
        writes = self.project.writes.copy()
        with self.assertRaisesRegex(ValueError, "base plan"):
            self.call("preview")
        for change in [{"base_id": "original-id"}, {"change": ["flip"]}]:
            with patch.dict(self.plan["revision"], change), self.assertRaises(ValueError):
                self.call("preview", base=old)
        for field in ("keep", "cues"):
            with patch.dict(self.plan, {field: []}), self.assertRaises(ValueError):
                self.call("preview", base=old)
        with patch.dict(self.plan["edits"][2], {"src": [12, 65]}), self.assertRaisesRegex(
                ValueError, "locked"):
            self.call("preview", base=old)
        proof = self.call("preview", base=old, scope=self.scope)["preview_sha256"]
        self.project.versions[1].tracks["audio"][0][0].end -= 1
        with self.assertRaisesRegex(ValueError, "readback mismatch"):
            self.call("apply", base=old, scope=self.scope, approve=proof)
        self.assertEqual(self.project.writes, writes)

    def test_published_revision_scope_and_preview_binding(self):
        old = self.revision()
        docs = (ROOT / "references/assembly.md").read_text(encoding="utf-8")
        revision, scope = [json.loads(x.split("```")[0]) for x in docs.split("```json")[1:]]
        scope.update(base_id=self.scope["base_id"], base_sha256=digest(old))
        revision.update(base_id=scope["base_id"])
        self.plan["revision"] = revision
        proof = self.call("preview", base=old, scope=scope)["preview_sha256"]
        previous = self.project.writes.copy()
        scope.update(range=[47, 78])
        with self.assertRaisesRegex(ValueError, "stale"):
            self.call("apply", base=old, scope=scope, approve=proof)
        self.assertEqual(previous, self.project.writes)

    def test_revision_cannot_rebind_audio_add_or_remove_a_take(self):
        old = self.revision()
        voice = self.plan["edits"][-1]
        with patch.dict(voice, {"source": "turn-1", "src": [24, 48]}), self.assertRaisesRegex(
                ValueError, "source or track change"):
            self.call("check", base=old, scope=self.scope)
        with patch.dict(self.plan, {"edits": self.plan["edits"][:-1]}), self.assertRaisesRegex(
                ValueError, "insert or removal"):
            self.call("check", base=old, scope=self.scope)
        self.plan["edits"].append(dict(voice, id="new-take", track="A4"))
        self.plan["revision"]["change"].append("new-take")
        with self.assertRaisesRegex(ValueError, "insert or removal"):
            self.call("check", base=old, scope=self.scope)
