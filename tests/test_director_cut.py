"""A hand-cut timeline is the authority. There is no base edit plan for it."""
import json
import subprocess
import tempfile
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fake_resolve import Item, Resolve

ROOT = Path(__file__).resolve().parents[1] / "skill" / "cutwright"
sys.path.insert(0, str(ROOT / "scripts"))
from director_cut import run
from rough_cut import load


def put(timeline, track, source, start, lo, hi, name="clip"):
    kind = {"V": "video", "S": "subtitle", "A": "audio"}[track[0]]
    index = int(track[1:])
    while timeline.GetTrackCount(kind) < index:
        timeline.tracks[kind].append([])
    obj = Item(dict(mediaPoolItem=source, mediaType=1 if kind == "video" else 2,
                    trackIndex=index, recordFrame=timeline.origin+start, startFrame=lo,
                    endFrame=hi, name=name))
    obj.track = [kind, index]
    obj.owner = timeline
    timeline.tracks[kind][index-1].append(obj)
    return obj


class HandCutTest(unittest.TestCase):
    def setUp(self):
        self.r = Resolve(load(ROOT / "references/example.json"))
        self.p = self.r.project
        self.t = self.p.original
        x, y, z = self.p.pool.clips
        self.prev = put(self.t, "V1", x, 0, 0, 24)
        self.look = put(self.t, "V1", x, 24, 24, 48)
        self.reply = put(self.t, "V1", y, 48, 24, 48)
        self.next = put(self.t, "V1", y, 72, 48, 72)
        self.card = put(self.t, "V2", x, 96, 0, 10)
        self.sync = put(self.t, "A1", x, 24, 24, 48)
        self.sync.links, self.look.links = [self.look], [self.sync]
        self.tail = put(self.t, "A2", z, 66, 0, 44)
        self.backup = put(self.t, "A3", x, 0, 0, 24)
        self.t.disabled.add(("audio", 3))
        self.t.locked.add(("video", 2))
        self.subtitle = put(self.t, "S1", None, 74, 0, 16, "Hello")
        self.proposal = dict(timeline="Meeting v2", feedback="The meeting feels rushed.",
                             trims={self.look.identity: [24, 54], self.reply.identity: [30, 48]})
        self.scope = dict(project_id=self.p.identity, base_id=self.t.identity, range=[24, 72],
                          handles={self.look.identity: [24, 56], self.reply.identity: [20, 48]})
        self.pin()

    def inspect(self):
        return run("inspect", resolve=self.r, project_id=self.p.identity, base_id=self.t.identity)

    def pin(self):
        self.original = self.inspect()
        self.scope["base_sha256"] = self.original["base_sha256"]

    def call(self, action, **kwargs):
        return run(action, resolve=self.r, scope=self.scope, proposal=self.proposal, **kwargs)

    def preview(self):
        return self.call("preview")["preview_sha256"]

    def build(self):
        return self.call("apply", approve=self.preview())

    def test_inspection_includes_muted_backups_subtitle_card_and_long_sound(self):
        data = self.original["snapshot"]
        self.assertEqual(data["duration"], 110)
        self.assertEqual(data["origin"], 86400)
        self.assertEqual(len(data["items"]), 9)
        self.assertFalse(data["tracks"]["A3"]["enabled"])
        self.assertTrue(data["tracks"]["V2"]["locked"])
        self.assertEqual(data["items"][-1]["name"], "Hello")
        self.assertNotIn("/fiction", json.dumps(data))
        report = run("check", scope=self.scope, proposal=self.proposal,
                     baseline=json.loads(json.dumps(self.original)))
        self.assertEqual(report["changes"], self.call("preview")["changes"])
        self.assertEqual(self.p.writes, [])

    def test_restore_six_frames_without_other_changes_on_duplicate(self):
        result = self.build()
        self.assertEqual(self.inspect(), self.original)
        self.assertIs(self.p.active, self.t)
        self.assertEqual(len(self.p.versions), 2)
        new = self.p.versions[-1]
        left, right = new.tracks["video"][0][1:3]
        self.assertEqual((left.out, left.end, right.source, right.start), (54, 86454, 30, 86454))
        self.assertEqual([r[0] for r in self.p.writes], ["duplicate", "set", "start", "end", "set"])
        self.assertEqual(left.links, [new.tracks["audio"][0][0]])
        self.assertEqual(new.tracks["audio"][0][0].end, 86448)
        self.assertEqual(result["playback"], "unreviewed")
        self.assertEqual(len(result["changes"]), 2)
        writes = self.p.writes.copy()
        self.assertTrue(self.call("verify", timeline_id=result["timeline_id"])["base_unchanged"])
        self.assertEqual(self.p.writes, writes)

    def test_return_previous_current_when_base_was_not_active(self):
        other = self.t.DuplicateTimeline("Different")
        self.p.writes.clear()
        self.build()
        self.assertIs(self.p.active, other)
        self.assertEqual(self.inspect(), self.original)

    def test_same_file_another_shot_retake_insert_and_prior_scene_are_excluded(self):
        u = self.look.identity
        for changes in [{u: [54, 56]}, {"other-take": [20, 40]}, {"insert": [0, 12]},
                        {self.prev.identity: [0, 23]}, {self.tail.identity: [0, 38]},
                        {u: [24, 57]}, {u: [24, 54], "source": "new"},
                        {u: [24, 54], "id": u}, {u: [24, 54], "track": "A1"}]:
            with self.subTest(changes=changes), patch.dict(self.proposal["trims"], changes):
                with self.assertRaises(ValueError):
                    self.preview()
        with patch.dict(self.scope, {"cuts": {u: [48]}}), self.assertRaisesRegex(ValueError, "shot"):
            self.preview()
        with patch.dict(self.proposal, {"advice": "fix previous sound"}), self.assertRaises(ValueError):
            self.preview()
        self.assertFalse(self.p.writes)

    def test_held_review_window_and_no_handles(self):
        self.scope["review"] = [dict(source="clip-1", kind="action", window=[48, 50],
                                     covered=[[49, 50]], result="unknown")]
        with self.assertRaisesRegex(ValueError, "review hold"):
            self.preview()
        self.scope.pop("review")
        self.scope["handles"][self.look.identity] = [24, 48]
        with self.assertRaisesRegex(ValueError, "handles"):
            self.preview()
        self.assertEqual(self.p.writes, [])

    def test_scope_window_gap_overlap_and_cue(self):
        with patch.dict(self.scope, {"range": [24, 53]}), self.assertRaisesRegex(ValueError, "range"):
            self.preview()
        for edge in (29, 31):
            with patch.dict(self.proposal["trims"], {self.reply.identity: [edge, 48]}):
                with self.assertRaisesRegex(ValueError, "overlap|gap"):
                    self.preview()
        self.scope["cues"] = [dict(picture=self.reply.identity, frame=25,
                                   audio=self.tail.identity, src=[1, 12])]
        with self.assertRaisesRegex(ValueError, "trimmed locked cue"):
            self.preview()
        self.assertFalse(self.p.writes)

    def test_failed_or_stale_approval_never_duplicates(self):
        proof = self.preview()
        for args in [{}, {"approve": "yes"}]:
            with self.assertRaises(ValueError):
                self.call("apply", **args)
        with patch.dict(self.scope, {"range": [22, 73]}), self.assertRaisesRegex(ValueError, "stale"):
            self.call("apply", approve=proof)
        with patch.object(self.subtitle, "name", "New title"), self.assertRaisesRegex(ValueError, "stale"):
            self.call("apply", approve=proof)
        with patch.dict(self.p.pool.clips[0].properties, {"Resolution": "1920x1080"}):
            with self.assertRaisesRegex(ValueError, "stale"):
                self.call("apply", approve=proof)
        with patch.object(self.p, "identity", "elsewhere"), self.assertRaisesRegex(ValueError, "project"):
            self.call("apply", approve=proof)
        self.assertFalse(self.p.writes)

    def test_mute_lock_speed_effect_and_subframe_guards(self):
        fx = SimpleNamespace(GetInfo=lambda: {"id": "FX"}, GetIsEnabled=lambda: True)
        for key, value in [("effects", [fx]), ("speed", 90), ("fades", {"FadeIn": 1}),
                           ("enabled", False), ("start", 86424.25)]:
            with self.subTest(key=key), patch.object(self.look, key, value):
                self.pin()
                with self.assertRaises(ValueError):
                    self.preview()
        self.t.locked.add(("video", 1))
        self.pin()
        with self.assertRaisesRegex(ValueError, "locked"):
            self.preview()
        self.assertFalse(self.p.writes)

    def test_changed_duplicate_or_shared_ids_stops_before_trims(self):
        self.p.after_duplicate = lambda t: t.disabled.clear()
        with self.assertRaisesRegex(RuntimeError, "duplicate: tracks"):
            self.build()
        self.assertIs(self.p.active, self.t)
        self.assertFalse([w for w in self.p.writes if w[0] in ("start", "end")])
        self.assertEqual(self.inspect(), self.original)

    def test_duplicate_returning_original_is_rejected(self):
        with patch.object(self.t, "DuplicateTimeline", return_value=self.t):
            with self.assertRaisesRegex(RuntimeError, "unexpected duplicate"):
                self.build()
        self.assertFalse(self.p.writes)

    def test_interruption_preserves_old_and_partial_and_blocks_retry(self):
        def stop(_):
            raise KeyboardInterrupt()
        proof = self.preview()
        self.p.after_edit = stop
        with self.assertRaisesRegex(RuntimeError, "KeyboardInterrupt.*timeline-2.*restored"):
            self.call("apply", approve=proof)
        self.assertEqual(self.inspect(), self.original)
        self.assertIs(self.p.active, self.t)
        self.assertEqual(len(self.p.versions), 2)
        writes = self.p.writes.copy()
        with self.assertRaisesRegex(ValueError, "name taken"):
            self.call("apply", approve=proof)
        with self.assertRaisesRegex(ValueError, "revision"):
            self.call("verify", timeline_id="timeline-2")
        self.assertEqual(self.p.writes, writes)

    def test_mid_edit_switch_or_readback_error_stops_second_operation(self):
        self.p.after_edit = lambda _: setattr(self.p, "active", self.t)
        with self.assertRaisesRegex(RuntimeError, "current timeline changed"):
            self.build()
        self.assertEqual([w[0] for w in self.p.writes].count("end"), 0)
        self.assertEqual(self.inspect(), self.original)
        self.proposal["timeline"] = "Different name"
        self.p.after_edit = lambda item: setattr(item, "source", item.source+1)
        with self.assertRaisesRegex(RuntimeError, "source range mismatch"):
            self.build()
        self.assertEqual(self.inspect(), self.original)

    def test_full_readback_catches_unrequested_sibling_track_change(self):
        def alter(item):
            item.owner.tracks["audio"][1][0].properties["AudioVolume"] = -8
        self.p.after_edit = alter
        with self.assertRaisesRegex(RuntimeError, "revision: A2"):
            self.build()
        self.assertEqual(self.inspect(), self.original)

    def test_verify_finds_change_in_uncommissioned_content(self):
        result = self.build()
        new = self.p.versions[-1]
        for item, key, value in [(new.tracks["subtitle"][0][0], "name", "Changed"),
                                 (new.tracks["video"][0][0], "source", 1),
                                 (new.tracks["audio"][0][0], "links", []),
                                 (new.tracks["audio"][2][0], "enabled", False)]:
            with patch.object(item, key, value), self.assertRaises(ValueError):
                self.call("verify", timeline_id=result["timeline_id"])

    def ripple(self, delta):
        self.t.locked.clear()
        self.pin()
        self.scope.update(range=[24, 48], handles={self.look.identity: [24, 54]},
                          tail_delta=delta)
        self.proposal["trims"] = {self.look.identity: [24, 48+delta]}

    def test_explicit_downstream_delta_preserves_all_source_frames_and_subtitles(self):
        self.ripple(4)
        result = self.build()
        shifts = [x for x in result["changes"] if x["operation"] == "shift"]
        self.assertEqual(len(shifts), 5)
        for shift in shifts:
            self.assertEqual(shift["src_before"], shift["src_after"])
            self.assertEqual(shift["rec_after"], [f+4 for f in shift["rec_before"]])
        self.assertEqual(self.p.versions[-1].GetEndFrame(), 86400+114)
        self.assertEqual(self.inspect(), self.original)
        self.call("verify", timeline_id=result["timeline_id"])

    def test_shortening_moves_earliest_first_and_rejects_spanning_mix(self):
        self.ripple(-3)
        self.tail.start = 86442
        self.pin()
        with self.assertRaisesRegex(ValueError, "spans"):
            self.preview()
        self.tail.start = 86466
        self.pin()
        self.build()
        self.assertEqual(self.p.versions[-1].GetEndFrame(), 86400+107)
        self.assertEqual([x[3] for x in self.p.writes if x[0] == "move"],
                         [86445, 86463, 86469, 86471, 86493])

    def test_adjacent_item_cannot_be_treated_as_a_trim_even_when_listed(self):
        self.ripple(4)
        later = put(self.t, "A2", self.p.pool.clips[1], 48, 10, 26)
        preceding = put(self.t, "A1", self.p.pool.clips[1], 0, 0, 24)
        self.pin()
        for item, pair, limits in [(later, [14, 26], [10, 26]), (preceding, [0, 25], [0, 25])]:
            with patch.dict(self.scope["handles"], {item.identity: limits}), \
                    patch.dict(self.proposal["trims"], {item.identity: pair}), \
                    self.assertRaisesRegex(ValueError, "adjacent"):
                self.preview()
        self.assertFalse(self.p.writes)

    def test_cannot_remove_an_internal_shot_or_shorten_overall_sound(self):
        with patch.dict(self.scope, {"cuts": {self.reply.identity: [30]}}), \
                self.assertRaisesRegex(ValueError, "internal shots"):
            self.preview()
        self.scope["range"] = [24, 110]
        self.scope["handles"][self.tail.identity] = [0, 44]
        self.proposal["trims"][self.tail.identity] = [0, 30]
        with self.assertRaisesRegex(ValueError, "overall duration"):
            self.preview()
        self.assertFalse(self.p.writes)

    def test_every_audible_occurrence_of_the_protected_interval_is_checked(self):
        extra = put(self.t, "A1", self.p.pool.clips[2], 53, 4, 12)
        self.pin()
        self.scope["cues"] = [dict(picture=self.reply.identity, frame=30,
                                   audio=self.tail.identity, src=[0, 8])]
        self.scope["handles"][extra.identity] = [0, 12]
        for start, lead in [(0, 5), (2, 3)]:
            self.proposal["trims"][extra.identity] = [start, 12]
            with self.assertRaisesRegex(ValueError, f"reveal {lead} frames early"):
                self.preview()
        self.proposal["trims"][extra.identity] = [5, 12]
        self.preview()
        self.assertFalse(self.p.writes)
        self.tail.enabled = False
        self.pin()
        with self.assertRaisesRegex(ValueError, "disabled"):
            self.preview()

    def test_unavailable_duration_wrong_stream_or_lane_blocks_edits(self):
        for prop, value in [("Type", "Audio"), ("Frames", ""), ("FPS", "30"),
                            ("Online Status", "Offline"), ("Field Dominance", "Upper")]:
            with patch.dict(self.look.media.properties, {prop: value}):
                self.pin()
                with self.assertRaises(ValueError):
                    self.preview()
        with patch.object(self.look, "track", ["audio", 1]), self.assertRaisesRegex(
                ValueError, "track identity"):
            self.inspect()
        with patch.object(self.look, "GetType", return_value="audio"):
            self.pin()
            with self.assertRaisesRegex(ValueError, "wrong lane"):
                self.preview()
        self.assertFalse(self.p.writes)

    def test_no_media_titles_and_subtitle_properties_are_fingerprinted(self):
        self.card.media = None
        self.card.properties["Title"] = "Original"
        self.pin()
        proof = self.preview()
        for item, key in [(self.card, "Title"), (self.subtitle, "Font")]:
            with patch.dict(item.properties, {key: "Changed"}), self.assertRaisesRegex(ValueError, "stale"):
                self.call("apply", approve=proof)
        self.assertFalse(self.p.writes)
        result = self.call("apply", approve=proof)
        self.p.versions[-1].tracks["subtitle"][0][0].properties["Font"] = "Different"
        with self.assertRaisesRegex(ValueError, "S1"):
            self.call("verify", timeline_id=result["timeline_id"])

    def test_disappearing_base_is_never_reported_preserved_or_reactivated(self):
        self.p.after_duplicate = lambda _: self.p.versions.remove(self.t)
        with self.assertRaisesRegex(RuntimeError, "missing or ambiguous timeline ID.*restore failed"):
            self.build()
        self.assertEqual([x[0] for x in self.p.writes], ["duplicate"])

    def test_render_start_during_revision_blocks_later_edits(self):
        self.p.after_edit = lambda _: setattr(self.p, "IsRenderingInProgress", lambda: True)
        with self.assertRaisesRegex(RuntimeError, "render in progress"):
            self.build()
        self.assertEqual([x[0] for x in self.p.writes], ["duplicate", "set", "start"])
        self.assertEqual(self.inspect(), self.original)

    def test_earlier_overlay_stays_put_when_later_overlay_moves(self):
        self.ripple(4)
        put(self.t, "V2", self.p.pool.clips[0], 0, 0, 8)
        self.pin()
        self.build()
        self.assertEqual(sorted(x.start for x in self.p.versions[-1].tracks["video"][1]),
                         [86400, 86500])

    def test_reverse_roll_and_linked_sound_extension(self):
        self.scope["handles"][self.sync.identity] = [24, 56]
        self.proposal["trims"][self.sync.identity] = [24, 54]
        self.build()
        self.assertEqual(self.p.versions[-1].tracks["audio"][0][0].end, 86454)
        self.proposal.update(timeline="Meeting v3", trims={
            self.look.identity: [24, 45], self.reply.identity: [21, 48]})
        self.build()
        self.assertEqual(self.p.versions[-1].tracks["video"][0][2].start, 86445)
        self.assertEqual(self.inspect(), self.original)

    def test_documented_local_revision_cli_is_offline_and_matches_preview(self):
        docs = (ROOT / "references/director-revision.md").read_text(encoding="utf-8")
        scope, proposal = [json.loads(x.split("```")[0]) for x in docs.split("```json")[1:]]
        scope["base_sha256"] = self.original["base_sha256"]
        for mapping in [scope["handles"], proposal["trims"]]:
            for alias in ("look", "reply"):
                mapping[getattr(self, alias).identity] = mapping.pop(alias)
        with tempfile.TemporaryDirectory() as td:
            for key, data in [("scope", scope), ("proposal", proposal), ("inspection", self.original)]:
                (Path(td) / f"{key}.json").write_text(json.dumps(data), encoding="utf-8")
            args = [sys.executable, "-B", str(ROOT / "scripts/director_cut.py")]
            inputs = ["--scope", "scope.json", "--proposal", "proposal.json"]
            def command(*opts):
                return subprocess.run(args+list(opts)+inputs, cwd=td, text=True, capture_output=True)
            report = command("check", "--snapshot", "inspection.json")
            self.assertEqual(report.returncode, 0, report.stderr)
            self.assertEqual(json.loads(report.stdout)["changes"], self.call("preview")["changes"])
            missing = command("apply")
            self.assertEqual(missing.returncode, 2)
            self.assertIn("needs --approve", missing.stderr)
            (Path(td) / "proposal.json").write_text('{"trims":{}, "trims":{}}', encoding="utf-8")
            self.assertEqual(command("check", "--snapshot", "inspection.json").returncode, 2)
        self.assertFalse(self.p.writes)

    def test_clock_and_receipt_must_agree_before_edit(self):
        with self.assertRaisesRegex(ValueError, "inspection digest"):
            run("check", baseline=dict(self.original, base_sha256="other"),
                scope=self.scope, proposal=self.proposal)
        with patch.object(self.t, "tc", "01:00:00:01"):
            self.pin()
            with self.assertRaisesRegex(ValueError, "timecode"):
                self.preview()
        with patch.dict(self.look.media.properties, {"Start TC": "00:00:00:26"}):
            self.pin()
            with self.assertRaisesRegex(ValueError, "timecode"):
                self.preview()
        self.assertFalse(self.p.writes)

    def test_partial_link_graph_or_unverified_item_identity_stops(self):
        with patch.object(self.look, "links", []):
            self.pin()
            with self.assertRaisesRegex(ValueError, "inconsistent item links"):
                self.preview()
        self.pin()
        result = self.build()
        self.p.versions[-1].tracks["audio"][2][0].identity = self.backup.identity
        with self.assertRaisesRegex(ValueError, "shares base item IDs"):
            self.call("verify", timeline_id=result["timeline_id"])
