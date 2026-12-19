"""Inspect and revise a hand-cut Resolve timeline. Only apply may mutate a duplicate."""
import argparse
import json
import sys
from copy import deepcopy

from cut_plan import digest, label, rate, require, tc_frames
from revision import plan_trims
from rough_cut import (append_guard, find_version, load, project_now, restore,
                       timelines, uid)


def number(value):
    require(type(value) in (int, float), "missing frame position")
    return int(value) if value == int(value) else value


def source_info(media):
    props = media.GetClipProperty()
    field = props.get("Field Dominance")
    if field == "Auto":
        field = media.GetClipProperty("Field Dominance")
    frames = props.get("Frames")
    if not frames and props.get("Type") == "Audio" and props.get("Duration") and props.get("FPS"):
        frames = tc_frames(props["Duration"], rate(props["FPS"]))
    keys = ("File Path", "Date Modified", "Audio Ch", "Audio Offset", "Synced Audio",
            "Proxy Media Path", "Resolution", "Start TC", "Type", "Field Dominance")
    return {"frames": int(frames) if str(frames).isdigit() else None,
            "fps": props.get("FPS"), "start_tc": props.get("Start TC"),
            "resolution": props.get("Resolution"), "type": props.get("Type"),
            "online": props.get("Online Status") == "Online" and bool(props.get("File Path")),
            "progressive": props.get("Type") == "Audio" or field == "Progressive",
            "signature": digest([media.GetMediaId()] + [props.get(k) for k in keys])}


def record(item, track, origin, sources):
    key = uid(item)
    rec = [number(v)-origin for v in (item.GetStart(True), item.GetEnd(True))]
    kind = "subtitle" if track.startswith("S") else item.GetType()
    row = dict(id=key, name=item.GetName(), track=track, kind=kind, rec=rec, src=None,
               enabled=item.GetClipEnabled(), media=None, speed=None, links=[], protected=[])
    require(tuple(item.GetTrackTypeAndIndex()) == (
        {"V": "video", "A": "audio", "S": "subtitle"}[track[0]], int(track[1:])),
        f"{key}: track identity mismatch")
    properties = item.GetProperties()
    markers = item.GetMarkers()
    row["settings"] = digest([properties, markers])
    if kind == "subtitle":
        return row
    if kind not in ("video", "audio"):
        row["protected"].append(kind)
        return row
    media = item.GetMediaPoolItem()
    if media is None:
        row["protected"].append("no media binding")
        return row
    identity = uid(media)
    if identity not in sources:
        sources[identity] = source_info(media)
    row["media"] = identity
    row["src"] = [number(item.GetSourceStartFrame()), number(item.GetSourceEndFrame())]
    speed = item.GetSpeed()
    row["speed"] = speed["Percentage"]
    row["links"] = sorted({uid(t) for t in item.GetLinkedItems()} - {key})
    fades = item.GetFades()
    effects = []
    for category in (("audio",) if kind == "audio" else ("fusion", "ofx")):
        for fx in item.GetEffects(category):
            effects.append([fx.GetInfo(), fx.GetIsEnabled()])
    comp_count = item.GetFusionCompCount() if kind == "video" else 0
    takes = item.GetTakesCount()
    mapping = item.GetSourceAudioChannelMapping() if kind == "audio" else None
    for reason, present in (("effects", effects or comp_count), ("fades", any(fades.values())),
                            ("markers", markers), ("take selector", takes),
                            ("dynamic zoom", properties.get("DynamicZoomEnabled"))):
        if present:
            row["protected"].append(reason)
    row["settings"] = digest([properties, speed, effects, comp_count, fades, markers, mapping, takes,
                              item.GetSelectedTakeIndex()])
    return row


def snapshot(project_id, timeline):
    """Read arbitrary track layouts including muted backups, subtitle lanes and audio tails."""
    rows, tracks, sources = [], {}, {}
    origin = timeline.GetStartFrame()
    settings = timeline.GetSettings()
    for prefix, kind in (("V", "video"), ("A", "audio"), ("S", "subtitle")):
        for i in range(1, timeline.GetTrackCount(kind) + 1):
            lane = f"{prefix}{i}"
            tracks[lane] = dict(name=timeline.GetTrackName(kind, i),
                                enabled=timeline.GetIsTrackEnabled(kind, i),
                                locked=timeline.GetIsTrackLocked(kind, i))
            items = [record(item, lane, origin, sources)
                     for item in timeline.GetItemListInTrack(kind, i)]
            rows.extend(sorted(items, key=lambda r: (r["rec"], r["kind"], str(r["name"]))))
    require(len({r["id"] for r in rows}) == len(rows), "duplicate item identity")
    markers = timeline.GetMarkers()
    return dict(project_id=project_id, base_id=uid(timeline), timeline=timeline.GetName(),
                origin=origin, duration=timeline.GetEndFrame()-origin,
                fps=str(rate(settings["timelineFrameRate"])), start_tc=timeline.GetStartTimecode(),
                progressive=str(settings["timelineInterlaceProcessing"]) == "0",
                settings=digest(settings), tracks=tracks, sources=sources, items=rows,
                markers=digest(markers) if markers else None)


def comparable(data):
    """Resolve issues new item IDs on duplication. Compare link topology by lane order."""
    view = deepcopy(data)
    view.pop("base_id")
    view.pop("timeline")
    order = {r["id"]: i for i, r in enumerate(view["items"])}
    for row in view["items"]:
        row.pop("id")
        require(all(link in order for link in row["links"]), "unresolved link")
        row["links"] = sorted(order[link] for link in row["links"])
    return view


def compare(expected, actual, stage):
    left, right = comparable(expected), comparable(actual)
    for field in left:
        if left[field] != right[field]:
            if field == "items":
                for i, (a, b) in enumerate(zip(left[field], right[field])):
                    if a != b:
                        keys = sorted(k for k in a.keys() | b.keys() if a.get(k) != b.get(k))
                        raise ValueError(f"{stage}: {a['track']} item {i+1} differs in {keys}")
            raise ValueError(f"{stage}: {field} changed")
    return digest(right)


def check_live_item(item, current, origin):
    actual = [item.GetStart(True)-origin, item.GetEnd(True)-origin]
    require(actual == current["rec"], "record range mismatch")
    if current["media"] is not None:
        require(uid(item.GetMediaPoolItem()) == current["media"], "changed media")
        require([item.GetSourceStartFrame(), item.GetSourceEndFrame()] == current["src"],
                "source range mismatch")


def edit_edge(timeline, item_id, expected, op, position, origin):
    """Recheck the actual duplicate and destination before each potentially overwriting call."""
    lane = expected["track"]
    kind = {"V": "video", "A": "audio", "S": "subtitle"}[lane[0]]
    index = int(lane[1:])
    require(timeline.GetIsTrackEnabled(kind, index) and
            timeline.GetIsTrackLocked(kind, index) is False, "track no longer editable")
    item, = timeline.GetItemsByUniqueIds([item_id])
    require(uid(item) == item_id and item.GetClipEnabled(), "wrong or disabled target")
    check_live_item(item, expected, origin)
    a, b = expected["rec"]
    if op == "move":
        rec = [position, position+b-a]
    else:
        rec = [a, b]
        rec[op] = position
    require(0 <= rec[0] < rec[1], "invalid intermediate range")
    on_lane = False
    for neighbor in timeline.GetItemListInTrack(kind, index):
        if uid(neighbor) == item_id:
            on_lane = True
        else:
            require(neighbor.GetEnd(True) <= origin+rec[0] or neighbor.GetStart(True) >= origin+rec[1],
                    f"{lane}: destination occupied")
    require(on_lane, "item moved to a different track")
    if op == "move":
        ok = item.SetPosition({"startFrame": origin+position}, False, False)
    else:
        setter = item.SetStart if op == 0 else item.SetEnd
        ok = setter(origin+position, False, False)
        expected["src"][op] += position-expected["rec"][op]
    require(ok, f"{lane}: trim or move failed")
    expected["rec"] = rec
    fresh, = timeline.GetItemsByUniqueIds([item_id])
    check_live_item(fresh, expected, origin)


def confirm_base(project, report):
    base = find_version(timelines(project), report["base_id"])
    require(digest(snapshot(report["project_id"], base)) == report["base_sha256"], "stale base")
    return base


def _apply(resolve, original, before, versions, report, target, ops):
    project_id, name = report["project_id"], report["timeline"]
    existing = {uid(t) for t in versions}
    new_id, problem, completed = None, None, 0
    try:
        project = project_now(resolve, project_id)
        require(uid(project.GetCurrentTimeline()) == uid(before), "active timeline changed")
        require(uid(project.GetMediaPool().GetCurrentFolder()) == report["bin_id"], "bin changed")
        current = timelines(project)
        require({uid(t) for t in current} == existing
                and all(t.GetName().casefold() != name.casefold() for t in current),
                "timeline list changed before duplication")
        base = confirm_base(project, report)
        require(not project.IsRenderingInProgress(), "render in progress")
        copy = base.DuplicateTimeline(name)
        identity = uid(copy)
        require(identity not in existing and copy.GetName() == name, "unexpected duplicate")
        new_id = identity
        project = project_now(resolve, project_id)
        require(uid(project.GetCurrentTimeline()) in (uid(before), new_id),
                "unexpected active timeline")
        require(not project.IsRenderingInProgress(), "render in progress")
        confirm_base(project, report)
        copy = find_version(timelines(project), new_id)
        require(project.SetCurrentTimeline(copy), "cannot activate duplicate")
        append_guard(resolve, report, new_id)
        duplicate = snapshot(project_id, copy)
        compare(original, duplicate, "duplicate")
        ids = {old["id"]: new["id"] for old, new in zip(original["items"], duplicate["items"])}
        require(set(ids).isdisjoint(ids.values()), "duplicate shares base item IDs")
        working = {r["id"]: deepcopy(r) for r in original["items"]}
        for key, side, position in ops:
            append_guard(resolve, report, new_id)
            edit_edge(copy, ids[key], working[key], side, position, original["origin"])
            completed += 1
        project = append_guard(resolve, report, new_id)
        after = snapshot(project_id, find_version(timelines(project), new_id))
        compare(target, after, "revision")
        require([r["id"] for r in after["items"]] == list(ids.values()), "item IDs changed")
        confirm_base(project, report)
    except (Exception, KeyboardInterrupt) as exc:
        problem = f"{type(exc).__name__}: {exc}"
    finally:
        try:
            restored = restore(resolve, report, before, new_id)
        except Exception as exc:
            restored = f"restore failed: {exc}"
            problem = problem or "check active timeline"
    if problem:
        raise RuntimeError(f"{problem}. Inspect {name!r} (ID {new_id}, {completed} operations verified). "
                           f"{restored}. No cleanup or automatic retry. Verify by ID.")
    return {**report, "status": "revised", "timeline_id": new_id, "previous": restored,
            "structure": "matched", "base_unchanged": True, "playback": "unreviewed"}


def run(action, *, resolve=None, project_id=None, base_id=None, scope=None, proposal=None,
        baseline=None, approve=None, timeline_id=None):
    require(action in ("inspect", "check", "preview", "apply", "verify"), "unknown action")
    require((action == "apply") == (approve is not None), "apply needs --approve")
    require((action == "verify") == (timeline_id is not None), "verify needs --timeline-id")
    require((action == "check") == (baseline is not None), "offline check needs --snapshot")
    if action == "inspect":
        require(scope is None and proposal is None, "inspect takes only the project and base IDs")
        label(project_id)
        label(base_id)
    else:
        require(project_id is None and base_id is None, "project and base IDs come from scope")
        require(isinstance(scope, dict) and isinstance(proposal, dict), "need scope and proposal")
        project_id, base_id = label(scope.get("project_id")), label(scope.get("base_id"))
    if action == "check":
        original = baseline["snapshot"]
        require(baseline.get("base_sha256") == digest(original), "invalid inspection digest")
    else:
        if resolve is None:
            import DaVinciResolveScript
            resolve = DaVinciResolveScript.scriptapp("Resolve")
        require(resolve is not None, "Resolve unavailable")
        project = project_now(resolve, project_id)
        versions = timelines(project)
        base = find_version(versions, base_id)
        original = snapshot(project_id, base)
    if action == "inspect":
        return {"status": "inspected", "base_sha256": digest(original), "snapshot": original}

    changes, rows, ops = plan_trims(original, scope, proposal)
    target = {**original, "items": list(rows.values()),
              "duration": original["duration"] + scope.get("tail_delta", 0)}
    name = proposal["timeline"]
    report = dict(project_id=project_id, base_id=base_id, base_sha256=digest(original),
                  timeline=name, feedback=proposal["feedback"], changes=changes,
                  tail_delta=scope.get("tail_delta", 0), scope_sha256=digest(scope),
                  target_sha256=digest(comparable(target)), playback="unreviewed",
                  manual_checks=["performance and joins", "audible mix and reveal",
                                 "titles, subtitles, effects, grades and keyframes"])
    if action == "check":
        return {**report, "status": "checked"}
    if action == "verify":
        revised = find_version(versions, label(timeline_id))
        require(uid(revised) != base_id and revised.GetName() == name, "wrong revision")
        actual = snapshot(project_id, revised)
        require({r["id"] for r in original["items"]}.isdisjoint(r["id"] for r in actual["items"]),
                "revision shares base item IDs")
        compare(target, actual, "revision")
        return {**report, "status": "verified", "timeline_id": timeline_id,
                "structure": "matched", "base_unchanged": True}
    require(not project.IsRenderingInProgress(), "render in progress")
    require(all(t.GetName().casefold() != name.casefold() for t in versions),
            "timeline name taken, verify by ID")
    before = project.GetCurrentTimeline()
    require(uid(before) in {uid(t) for t in versions}, "unknown current timeline")
    report.update(previous_timeline_id=uid(before), bin_id=uid(project.GetMediaPool().GetCurrentFolder()))
    proof = digest([report, proposal])
    if action == "preview":
        return {**report, "status": "preview", "preview_sha256": proof}
    require(approve == proof, "stale or missing preview approval")
    return _apply(resolve, original, before, versions, report, target, ops)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("action", choices=["inspect", "check", "preview", "apply", "verify"])
    for key in ("scope", "proposal", "snapshot", "project-id", "base-id", "timeline-id", "approve"):
        parser.add_argument("--" + key)
    options = vars(parser.parse_args())
    try:
        for key in ("scope", "proposal", "snapshot"):
            if options[key] is not None:
                options[key] = load(options[key])
        options["baseline"] = options.pop("snapshot")
        result = run(**options)
    except Exception as exc:
        print(json.dumps({"status": "stopped", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
