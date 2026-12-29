"""Read a named cut or assemble a local usage handoff. No timeline edits or uploads."""
import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import sys

from cut_plan import digest, label, rate, require, tc_frames
from director_cut import snapshot, source_info
from rough_cut import find_version, project_now, timelines, uid


def checksum(path):
    result = sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1024*1024), b""):
            result.update(chunk)
    return result.hexdigest()


def unique(pairs):
    row = {}
    for k, v in pairs:
        require(k not in row and k != "$file", "duplicate or reserved input key")
        row[k] = v
    return row


def read(path):
    obj = json.loads(path.read_bytes(), object_pairs_hook=unique)
    digest(obj)
    return obj


def local(root, text):
    path = Path(label(text))
    require(not path.is_absolute() and ".." not in path.parts and str(path) == text
            and (root/path).resolve() == root/path, "expected canonical relative path")
    return root/path


def pinned(root, ref):
    path = local(root, ref["path"])
    require(path.is_file() and path.stat().st_size > 0 and checksum(path) == ref["sha256"],
            "missing or changed evidence")
    return path


def capture(resolve, project_id, base_id):
    """Only use the requested timeline. Keep local paths out of console summaries."""
    project = project_now(resolve, label(project_id))
    timeline = find_version(timelines(project), label(base_id))
    snap = snapshot(project_id, timeline)
    inventory = {}
    for kind in ("video", "audio"):
        for i in range(1, timeline.GetTrackCount(kind)+1):
            for item in timeline.GetItemListInTrack(kind, i):
                media = item.GetMediaPoolItem()
                if media is None:
                    continue
                mid = uid(media)
                props = media.GetClipProperty()
                info = source_info(media)
                require(snap["sources"][mid] == info, "source changed during readback")
                proxy = props.get("Proxy Media Path")
                row = dict(path=props.get("File Path"), signature=info["signature"],
                           proxy=bool(proxy) if isinstance(proxy, str) else None)
                require(inventory.get(mid, row) == row, "unstable media identity")
                inventory[mid] = row
    require(project_now(resolve, project_id) is not None and snap == snapshot(project_id, timeline),
            "cut changed during readback")
    return dict(status="inspected", snapshot=snap, base_sha256=digest(snap),
                inventory=inventory, inventory_sha256=digest(inventory))


def check_export(root, spec, target, issues):
    export = spec.get("export")
    if not export:
        return None
    try:
        require(export["timeline_sha256"] == target, "wrong render")
        label(export["basis"])
        pinned(root, export)
        return export["sha256"]
    except (KeyError, TypeError, OSError, ValueError):
        issues.append("check export file, timeline and evidence")
        return None


def check_mix(root, spec, target, master, issues):
    if "mix" not in spec:
        return None
    try:
        ref = spec["mix"]
        report_path = pinned(root, ref)
        report = read(report_path)
        require(checksum(report_path) == ref["sha256"], "mix report changed")
        require(report["status"] == "DIFF_CHECKED" and report["errors"] == []
                and report["timeline_sha256"] == target and master is not None
                and report["master_sha256"] == master and isinstance(report["listen"], list)
                and all(type(report["master"][k]) in (int, float) and math.isfinite(report["master"][k])
                        for k in ("lufs", "lra", "dbtp")), "mix check mismatch")
        return dict(listen=report["listen"], master=report["master"], playback="unreviewed")
    except (KeyError, TypeError, OSError, ValueError):
        issues.append("check mix report against the same cut and master")
        return None


def in_bounds(clip, snap, source):
    src, rec = clip.get("src"), clip.get("rec")
    if not all(isinstance(v, list) and len(v) == 2 and
               all(type(n) in (int, float) and math.isfinite(n) for n in v) for v in (src, rec)):
        return False
    frames = source.get("frames")
    return (type(frames) is int and 0 <= min(src) < frames and max(src) <= frames
            and 0 <= rec[0] < rec[1] <= snap["duration"])


def assemble(root, captured, spec):
    """Bind verified local originals. Do not interpret a placement as visibility or delivery."""
    snap = captured["snapshot"]
    inventory = captured["inventory"]
    project = label(spec["project"])
    require(len(project.split("/")) == 2 and all(project.split("/")), "expected title/version")
    label(spec["basis"])
    target = spec["base_sha256"]
    require(captured["status"] == "inspected" and target == captured["base_sha256"] == digest(snap)
            and label(spec["project_id"]) == snap["project_id"]
            and label(spec["base_id"]) == snap["base_id"], "wrong cut or snapshot")
    require(spec["inventory_sha256"] == captured["inventory_sha256"] == digest(inventory),
            "wrong source inventory")
    require(snap["tracks"] and snap["items"] and snap["duration"] > 0
            and tc_frames(snap["start_tc"], rate(snap["fps"])) == snap["origin"], "unknown clock")
    ledger_path = pinned(root, spec["takes"])
    ledger = read(ledger_path)
    require(checksum(ledger_path) == spec["takes"]["sha256"], "take ledger changed")
    require(ledger["project"] == project and isinstance(ledger["takes"], list) and ledger["takes"],
            "wrong take list")
    ids, paths, issues, bindings = set(), {}, [], {}
    for t in ledger["takes"]:
        key = label(t["id"])
        path = str(local(root, t["path"]))
        require(key not in ids and path not in paths, "ambiguous take identity")
        ids.add(key)
        paths[path] = t
        label(t["gu"])
        if t.get("selected") is not None:
            require(type(t["selected"]) is bool, "ambiguous selection")
            label(t["decision"])
            label(t["resource"])
        try:
            pinned(root, t)
        except (OSError, ValueError):
            paths[path] = None
            issues.append("unverified original " + key)
    for mid, src in snap["sources"].items():
        info = inventory.get(mid, {})
        t = paths.get(info.get("path"))
        if (not t or info.get("proxy") is not False or src.get("online") is not True
                or not src.get("signature") or info.get("signature") != src["signature"]
                or "resolution" in t and t["resolution"] != src.get("resolution")):
            issues.append("unbound or uncertain media " + mid)
            continue
        bindings[mid] = dict(take=t["id"], path=info["path"], signature=src["signature"], proxy=False)
    seen, active, disabled, review = set(), set(), set(), []
    for item in snap["items"]:
        key = label(item["id"])
        require(key not in seen, "duplicate timeline item")
        seen.add(key)
        if item["kind"] == "subtitle":
            continue
        mid = item.get("media")
        if mid not in bindings:
            if mid not in snap["sources"]:
                issues.append("no media binding " + key)
            continue
        track = snap["tracks"].get(item["track"], {})
        if (type(track.get("enabled")) is not bool or type(item.get("enabled")) is not bool
                or not in_bounds(item, snap, snap["sources"][mid])
                or "take selector" in item.get("protected", [])):
            issues.append("review item " + key)
            review.append(mid)
            continue
        lane = active if item["enabled"] and track["enabled"] else disabled
        lane.add((mid, key))
    # A binding covers a media ID. Avoid passing uncertain placements for that ID as verified.
    for mid in review:
        bindings.pop(mid, None)
    def used(items):
        return sorted({bindings[mid]["take"] for mid, _ in items if mid in bindings})
    master = check_export(root, spec, target, issues)
    mix = check_mix(root, spec, target, master, issues)
    enabled = used(active)
    selected = sorted(t["id"] for t in ledger["takes"] if t.get("selected") is True)
    for t in ledger["takes"]:
        if t.get("selected") is not None and t["selected"] != (t["id"] in enabled):
            issues.append("review selection against placements " + t["id"])
    edit = dict(project=project, project_id=snap["project_id"], base_id=snap["base_id"],
                snapshot=snap, snapshot_sha256=target, bindings=bindings)
    result = dict(selected=selected, enabled=enabled, disabled=used(disabled),
                  master_sha256=master, mix=mix, issues=issues, decision=spec["basis"],
                  inventory_sha256=digest(inventory), takes_sha256=spec["takes"]["sha256"])
    return dict(project=project, edit=edit, takes=ledger["takes"], turnover=result, can_submit=False)


def exchange(root, inspection, decision):
    """Pass stable references to Slatewright. Replacing a source invalidates the handoff."""
    for path in (inspection, decision):
        require(path.parent.resolve() == root and not path.is_symlink(), "keep evidence together")
    before = (checksum(inspection), checksum(decision))
    spec = read(decision)
    data = assemble(root, read(inspection), spec)
    require(before == (checksum(inspection), checksum(decision)), "handoff changed")
    data["takes"] = {"$file": spec["takes"]["path"], "sha256": spec["takes"]["sha256"],
                     "keys": ["takes"]}
    data["edit"]["snapshot"] = {"$file": inspection.name, "sha256": before[0],
                                "keys": ["snapshot"]}
    data["edit"]["snapshot_sha256"] = {"$file": decision.name, "sha256": before[1],
                                       "keys": ["base_sha256"]}
    return data


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cmd = cli.add_subparsers(dest="action", required=True)
    capture_cli = cmd.add_parser("capture", allow_abbrev=False)
    capture_cli.add_argument("--project-id", required=True)
    capture_cli.add_argument("--base-id", required=True)
    check = cmd.add_parser("assemble", allow_abbrev=False)
    check.add_argument("capture", type=Path)
    check.add_argument("decision", type=Path)
    for parser in (capture_cli, check):
        parser.add_argument("--out", required=True, type=Path)
    args = cli.parse_args()
    try:
        require(not args.out.exists() and not args.out.is_symlink(), "choose a new output")
        if args.action == "capture":
            import DaVinciResolveScript
            session = DaVinciResolveScript.scriptapp("Resolve")
            require(session is not None, "Resolve unavailable")
            data = capture(session, args.project_id, args.base_id)
            summary = dict(status="INSPECTED", base_sha256=data["base_sha256"],
                           inventory_sha256=data["inventory_sha256"])
        else:
            root = args.decision.parent.resolve()
            require(args.out.parent.resolve() == root, "write next to the decision")
            data = exchange(root, args.capture, args.decision)
            stats = data["turnover"]
            summary = dict(status="REVIEW" if stats["issues"] else "CHECKED",
                           selected=len(stats["selected"]), enabled=len(stats["enabled"]),
                           disabled=len(stats["disabled"]), export_matched=bool(stats["master_sha256"]),
                           issues=len(stats["issues"]), first=stats["issues"][:4])
        text = json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2)
        with args.out.open("x", encoding="utf-8") as f:
            f.write(text+"\n")
        print(json.dumps(dict(summary, can_submit=False), ensure_ascii=False))
        return int(summary["status"] == "REVIEW")
    except (KeyError, IndexError, ValueError, AttributeError, TypeError, OSError, ImportError,
            ArithmeticError, RuntimeError) as exc:
        print(json.dumps(dict(status="HOLD", reason=str(exc)[:200], can_submit=False)))
        return 2


if __name__ == "__main__":
    sys.exit(main())
