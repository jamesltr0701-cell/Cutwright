"""Check offline, preview read-only, assemble a NEW Resolve timeline or verify one."""
import argparse
import json
import sys
from pathlib import Path

from check_selects import distinct_keys
from revision import check_plan_scope
from cut_plan import compile_plan, digest, label, rate, require, tc_frames

TRACKS = {"V": "video", "A": "audio"}


def uid(item):
    require(item is not None, "missing Resolve object")
    return label(item.GetUniqueId())


def project_now(resolve, expected):
    project = resolve.GetProjectManager().GetCurrentProject()
    require(uid(project) == expected, "wrong active project")
    return project


def timelines(project):
    return [project.GetTimelineByIndex(i) for i in range(1, project.GetTimelineCount() + 1)]


def check_clock(obj, info):
    settings = obj.GetSettings()
    require(rate(settings["timelineFrameRate"]) == rate(info["fps"]), "Resolve fps mismatch")
    require(str(settings["timelineInterlaceProcessing"]) == "0", "unsupported interlaced project")
    df = str(settings["timelineDropFrameTimecode"])
    require(df == ("1" if ";" in info["start_tc"] else "0"), "Resolve DF mode mismatch")


def check_origin(timeline, info):
    check_clock(timeline, info)
    require(timeline.GetName() == info["timeline"] and timeline.GetStartFrame() == info["start_frame"]
            and timeline.GetStartTimecode() == info["start_tc"], "timeline name or origin mismatch")


def clips_in(folder):
    yield from folder.GetClipList()
    for sub in folder.GetSubFolderList():
        yield from clips_in(sub)


def sources_in(pool, existing, plans):
    """Resolve exact IDs across bins. Keep file locations out of the report."""
    needed = {s["uid"] for p in plans for s in p["sources"].values()}
    nested = {uid(item) for item in (t.GetMediaPoolItem() for t in existing) if item is not None}
    require(not needed & nested, "timeline used as source")
    clips = {}
    for clip in clips_in(pool.GetRootFolder()):
        key = uid(clip)
        if key in needed:
            require(key not in clips, "ambiguous media UID")
            clips[key] = clip
    require(needed == clips.keys(), "missing pool source")
    return clips


def source_signature(clip, source, tracks):
    props = clip.GetClipProperty()
    fps = rate(source["fps"])
    require(uid(clip) == source["uid"] and props["Online Status"] == "Online", "offline or wrong source")
    require(rate(props["FPS"]) == fps and props["Start TC"] == source["start_tc"],
            "source fps or start TC changed")
    kind = props["Type"]
    require(kind in ("Video", "Audio", "Video + Audio"), "unsupported pool item type")
    if kind != "Audio":
        require(props.get("Field Dominance") == "Progressive", "unverified progressive source")
    require("V" not in tracks or "Video" in kind, "no picture in source")
    require("A" not in tracks or "Audio" in kind, "no audio in source")
    count = props.get("Frames")
    if count in ("", None) and kind == "Audio":
        count = tc_frames(props["Duration"], fps)
    require(str(count) == str(source["frames"]), "source duration changed")
    return digest([label(clip.GetMediaId()), label(props["File Path"]), kind,
                   props.get("Date Modified"), props.get("Audio Ch"), props.get("Audio Offset"),
                   props.get("Synced Audio"), props.get("Proxy Media Path")])


def bindings(clips, plan):
    result = {}
    for key, src in plan["sources"].items():
        tracks = {row["track"][0] for row in plan["edits"] if row["source"] == key}
        try:
            result[key] = source_signature(clips[src["uid"]], src, tracks)
            require(src.get("signature", result[key]) == result[key], "source signature changed")
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"{key}: {exc}") from exc
    return result


def items_in(timeline):
    for prefix, kind in [*TRACKS.items(), ("S", "subtitle")]:
        for i in range(1, timeline.GetTrackCount(kind) + 1):
            for item in timeline.GetItemListInTrack(kind, i):
                require(timeline.GetIsTrackEnabled(kind, i) and item.GetClipEnabled(),
                        f"disabled track or clip on {prefix}{i}")
                yield f"{prefix}{i}", item


def actual_item(track, item):
    media = item.GetMediaPoolItem()
    require(media is not None, f"unexpected item on {track}")
    require(item.GetSpeed()["Percentage"] == 100, f"retime on {track}")
    return (track, item.GetStart(True), item.GetEnd(True), uid(media),
            item.GetSourceStartFrame(), item.GetSourceEndFrame())


def expected_item(row):
    return (row["track"], *row["absolute"], row["uid"], *row["src"])


def readback(timeline, info):
    check_origin(timeline, info)
    actual = [actual_item(track, item) for track, item in items_in(timeline)]
    expected = [expected_item(p) for p in info["placements"]]
    require(len(actual) == len(expected), f"readback count {len(actual)}, expected {len(expected)}")
    for got, needed in zip(sorted(actual), sorted(expected)):
        require(got == needed, f"readback mismatch, got {got}, expected {needed}")
    require(timeline.GetEndFrame() - timeline.GetStartFrame() == info["duration_frames"],
            "readback timeline duration mismatch")
    return {"timeline_id": uid(timeline), "items": len(actual), "structure": "matched",
            "playback": "unreviewed"}


def find_version(available, identity):
    matches = [t for t in available if uid(t) == identity]
    require(len(matches) == 1, "missing or ambiguous timeline ID")
    return matches[0]


def prepare(resolve, plan, info, base, parent, verify_id):
    project = project_now(resolve, info["project_id"])
    pool = project.GetMediaPool()
    existing = timelines(project)
    plans = [plan]
    if parent is not None:
        previous = find_version(existing, plan["revision"]["base_id"])
        readback(previous, parent)
        plans.append(base)
    clips = sources_in(pool, existing, plans)
    fingerprints = [bindings(clips, p) for p in plans]
    report = {**info, "source_signatures": fingerprints[0]}
    if verify_id is not None:
        target = find_version(existing, verify_id)
        return {**report, **readback(target, info), "status": "verified"}, None

    check_clock(project, info)
    require(not project.IsRenderingInProgress(), "render in progress")
    require(all(t.GetName().casefold() != info["timeline"].casefold() for t in existing),
            "timeline name taken, verify by ID or preview a fresh version")
    before = project.GetCurrentTimeline()
    current_id = uid(before) if before is not None else None
    require(current_id in {uid(t) for t in existing} if existing else current_id is None,
            "unknown active timeline")
    bin_id = uid(pool.GetCurrentFolder())
    proof = digest([info["plan_sha256"], info.get("scope_sha256"),
                    parent and parent["plan_sha256"], fingerprints,
                    current_id, bin_id])
    report.update(status="preview", preview_sha256=proof, previous_timeline_id=current_id,
                  bin_id=bin_id)
    return report, (pool, clips, before, existing, plans, fingerprints)


def append_guard(resolve, info, new_id):
    project = project_now(resolve, info["project_id"])
    require(not project.IsRenderingInProgress(), "render in progress")
    current = project.GetCurrentTimeline()
    require(uid(current) == new_id and current.GetName() == info["timeline"],
            "current timeline changed, stopped")
    return project


def restore(resolve, info, before, new_id):
    if before is None:
        return "no previous timeline"
    project = project_now(resolve, info["project_id"])
    before = find_version(timelines(project), uid(before))
    current = uid(project.GetCurrentTimeline())
    if current == uid(before):
        return "already on previous timeline"
    require(current == new_id, "unexpected active timeline, left untouched")
    require(not project.IsRenderingInProgress(), "render in progress, left untouched")
    require(project.SetCurrentTimeline(before) and uid(project.GetCurrentTimeline()) == uid(before),
            "could not restore previous timeline")
    return "restored"


def _assemble(resolve, plan, report, parent, context):
    pool, clips, before, existing, plans, fingerprints = context
    prior_ids = {uid(t) for t in existing}
    name = report["timeline"]
    completed = 0
    new_id = None
    problem = None
    try:
        project = project_now(resolve, plan["project_id"])
        require(all(t.GetName().casefold() != name.casefold() for t in timelines(project)),
                "timeline name became unavailable")
        active = project.GetCurrentTimeline()
        require((uid(active) if active is not None else None) == report["previous_timeline_id"]
                and uid(pool.GetCurrentFolder()) == report["bin_id"], "active timeline or bin changed")
        require(not project.IsRenderingInProgress(), "render in progress")
        timeline = pool.CreateEmptyTimeline(name, plan["start_tc"])
        identity = uid(timeline)
        require(identity not in prior_ids and timeline.GetName() == name, "unexpected new timeline")
        new_id = identity
        project = project_now(resolve, plan["project_id"])
        active = project.GetCurrentTimeline()
        require(active is None or uid(active) in (report["previous_timeline_id"], new_id),
                "unexpected timeline switch")
        require(not project.IsRenderingInProgress(), "render in progress")
        require(project.SetCurrentTimeline(timeline), "could not select new timeline")
        append_guard(resolve, report, new_id)
        check_origin(timeline, report)
        require(not list(items_in(timeline)), "new timeline is not empty")
        for prefix, kind in TRACKS.items():
            needed = max([int(p["track"][1:]) for p in report["placements"]
                          if p["track"].startswith(prefix)], default=0)
            count = timeline.GetTrackCount(kind)
            for i in range(count + 1, needed + 1):
                append_guard(resolve, report, new_id)
                ok = timeline.AddTrack(kind, "stereo") if kind == "audio" else timeline.AddTrack(kind)
                require(ok and timeline.GetTrackCount(kind) == i, f"unable to add {prefix}{i}")

        for row in report["placements"]:
            track = row["track"]
            kind, index = TRACKS[track[0]], int(track[1:])
            require(timeline.GetIsTrackEnabled(kind, index) and
                    timeline.GetIsTrackLocked(kind, index) is False, f"unavailable {track}")
            request = {"mediaPoolItem": clips[row["uid"]], "mediaType": 1 if kind == "video" else 2,
                       "trackIndex": index, "recordFrame": row["absolute"][0],
                       "startFrame": row["src"][0], "endFrame": row["src"][1]}
            append_guard(resolve, report, new_id)
            items = pool.AppendToTimeline([request])
            require(items and len(items) == 1, f"append failed on {row['id']}")
            placed = items[0]
            require(tuple(placed.GetTrackTypeAndIndex()) == (kind, index)
                    and actual_item(track, placed) == expected_item(row),
                    f"immediate readback mismatch on {row['id']}")
            completed += 1

        project = append_guard(resolve, report, new_id)
        versions = timelines(project)
        target = find_version(versions, new_id)
        result = readback(target, report)
        current_clips = sources_in(pool, versions, plans)
        require([bindings(current_clips, p) for p in plans] == fingerprints,
                "source changed during assembly")
        if parent is not None:
            readback(find_version(versions, plan["revision"]["base_id"]), parent)
    except (Exception, KeyboardInterrupt) as exc:
        problem = f"{type(exc).__name__}: {exc}"
    finally:
        try:
            restored = restore(resolve, report, before, new_id)
        except Exception as exc:
            restored = f"restore failed: {exc}"
            problem = problem or "check current timeline"
    if problem:
        raise RuntimeError(f"{problem}. Inspect {name!r} (ID {new_id}, {completed} appends confirmed). "
                           f"{restored}. Nothing deleted. Verify before any new attempt.")
    return {**report, **result, "status": "assembled", "previous": restored}


def run(action, plan, *, resolve=None, base=None, scope=None, approve=None, timeline_id=None):
    require(action in ("check", "preview", "apply", "verify"), "unknown action")
    require((action == "verify") == (timeline_id is not None), "verify needs --timeline-id")
    require((action == "apply") == (approve is not None), "apply needs --approve from preview")
    info, parent = compile_plan(plan, base)
    if parent is not None and (action != "verify" or scope is not None):
        require(scope is not None, "a revision needs a separate --scope")
        check_plan_scope(scope, plan, info, base, parent)
    else:
        require(scope is None, "scope only applies to revisions")
    if action == "check":
        return {**info, "status": "checked"}
    if resolve is None:
        import DaVinciResolveScript
        resolve = DaVinciResolveScript.scriptapp("Resolve")
    require(resolve is not None, "Resolve unavailable")
    report, context = prepare(resolve, plan, info, base, parent, timeline_id)
    if action != "apply":
        return report
    require(approve == report["preview_sha256"], "missing or stale preview approval")
    return _assemble(resolve, plan, report, parent, context)


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=distinct_keys)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("action", choices=["check", "preview", "apply", "verify"])
    parser.add_argument("plan")
    parser.add_argument("--base", help="previous plan for a revision")
    parser.add_argument("--scope", help="independent scope of an authorized plan revision")
    parser.add_argument("--approve", help="authorized preview SHA-256, apply only")
    parser.add_argument("--timeline-id", help="existing timeline UID, verify only")
    args = parser.parse_args()
    try:
        result = run(args.action, load(args.plan), base=load(args.base) if args.base else None,
                     scope=load(args.scope) if args.scope else None,
                     approve=args.approve, timeline_id=args.timeline_id)
    except Exception as exc:
        print(json.dumps({"status": "stopped", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
