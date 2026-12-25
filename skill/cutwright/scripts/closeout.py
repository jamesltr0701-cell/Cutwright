"""Compare a private exchanged screening to an identified final timeline. Offline only."""
import argparse
from collections import defaultdict
import json
import math
from pathlib import Path
import sys

from cut_plan import digest, fields, label, rate, require, span, tc_frames
from review import uncovered
from revision import linear
from screening import TRACKS, read_json, reopen, union


def compare_measurements(checks):
    """Expose deltas against supplied references. No implied targets or pass thresholds."""
    require(isinstance(checks, list), "expected a list of measurements")
    output = []
    for check in checks:
        fields(check, "variant metric actual basis", ("reference", "reference_basis", "listening"))
        metric = check["metric"]
        require(metric in ("integrated_lufs", "video_kbps", "container_kbps", "music_end_s"),
                "unknown metric")
        label(check["variant"])
        label(check["basis"])
        require(("reference" in check) == ("reference_basis" in check), "missing reference evidence")
        if "listening" in check:
            label(check["listening"])
        for k in ("actual", "reference"):
            if k not in check:
                continue
            v = check[k]
            require(type(v) in (float, int) and math.isfinite(v), "invalid measurement")
            if metric.endswith("_kbps"):
                require(v > 0, "invalid bitrate")
            if metric == "music_end_s":
                require(v >= 0, "invalid media time")
        row = dict(check)
        if "reference" in check:
            label(check["reference_basis"])
            row["delta"] = round(check["actual"] - check["reference"], 6)
            require(math.isfinite(row["delta"]), "invalid delta")
        output.append(row)
    return output


def facts(doc):
    keys = ("asset_approval", "export", "publication")
    fields(doc, "", keys)
    result = {}
    for key in keys:
        result[key] = doc.get(key, [])
        require(isinstance(result[key], list), "invalid evidence list")
        for row in result[key]:
            fields(row, "subject status basis")
            label(row["subject"])
            label(row["basis"])
            require(row["status"] in ("confirmed", "denied", "unknown"), "invalid fact")
    return result


def identify(record, inspection, spec):
    fields(spec, "project project_id base_id base_sha256 bindings",
           ("facts", "measurements", "work", "production", "mix"))
    fields(inspection, "status snapshot base_sha256")
    snap = inspection["snapshot"]
    require(isinstance(snap, dict), "missing timeline data")
    batch = record["first"]["batch"]
    require(inspection["status"] == "inspected" and digest(snap) ==
            inspection["base_sha256"] == spec["base_sha256"], "unverified snapshot")
    require(batch["project"] == spec["project"] and
            snap["project_id"] == label(spec["project_id"]) and
            snap["base_id"] == label(spec["base_id"]), "wrong project or timeline")
    require(tc_frames(snap["start_tc"], rate(snap["fps"])) == snap["origin"],
            "timeline clock mismatch")
    if "mix" in spec:
        mix = spec["mix"]
        require(mix["status"] == "DIFF_CHECKED" and mix["errors"] == []
                and mix["timeline_sha256"] == inspection["base_sha256"]
                and all(type(mix["master"][k]) in (float,int) and math.isfinite(mix["master"][k])
                        for k in ("lufs","lra","dbtp")), "missing or stale mix check")
    sources = {take["source"]: take for take in batch["takes"]}
    bindings = spec["bindings"]
    require(isinstance(bindings, dict) and bindings.keys() <= sources.keys(), "unknown take")
    mapping = {}
    for name, link in bindings.items():
        fields(link, "media signature basis")
        label(link["basis"])
        uid = label(link["media"])
        require(uid in snap["sources"] and uid not in mapping, "missing or ambiguous media UID")
        actual = snap["sources"][uid]
        require(label(link["signature"]) == actual["signature"], "media signature changed")
        mapping[uid] = name
    return snap, sources, mapping


def placement(row, snap, take, lane):
    """Only map simple, verified one-to-one placements. Preserve uncertain rows separately."""
    part = "picture" if row["track"].startswith("V") else "audio"
    require(snap["progressive"], "timeline field order")
    require(row["kind"] == ("video" if part == "picture" else "audio"), "unsupported item")
    require("take selector" not in row["protected"], "take selector")
    linear(row, lane, snap["sources"], snap["fps"])
    require(take["frames"] == snap["sources"][row["media"]]["frames"]
            and rate(take["fps"]) == rate(snap["fps"]), "different source length or rate")
    span(row["rec"], snap["duration"])
    span(row["src"], take["frames"])
    return part


def totals(uses):
    intervals = [row["src"] for row in uses]
    merged = union(intervals)
    return dict(placements=len(uses), placed_frames=sum(b-a for a, b in intervals),
                unique_frames=sum(b-a for a, b in merged), source_ranges=merged)


def contrast(note, placements, size):
    lo, hi = note["src"]
    hits = []
    for item in placements:
        a, b = item["src"]
        start, stop = max(a, lo), min(b, hi)
        if start < stop:
            offset = item["rec"][0] - a
            hits.append(dict(item=item["item"], lane=item["lane"], src=[start, stop],
                             rec=[start+offset, stop+offset]))
    missing = uncovered([lo, hi], [p["src"] for p in hits], size)
    return dict(note=note, overlaps=hits, mapped=totals(hits), not_matched=missing)


def compare(record, inspection, spec):
    snap, sources, mapping = identify(record, inspection, spec)
    uses, pending, disabled, titles = defaultdict(list), [], [], []
    seen = set()
    for row in snap["items"]:
        key = label(row["id"])
        require(key not in seen, "duplicate timeline item")
        seen.add(key)
        lane = snap["tracks"][row["track"]]
        item = dict(item=key, lane=row["track"], media=row["media"], rec=row["rec"], src=row["src"])
        if lane["enabled"] is False or row["enabled"] is False:
            disabled.append(item)
            continue
        if row["kind"] == "subtitle" and row["track"].startswith("S"):
            titles.append(item)
            continue
        name = mapping.get(row["media"])
        if name is None:
            pending.append(dict(item, reason="unbound item"))
            continue
        try:
            part = placement(row, snap, sources[name], lane)
        except ValueError as exc:
            pending.append(dict(item, source=name, reason=str(exc)))
            continue
        uses[name, part].append(dict(item, inspect=row["protected"]))

    comparisons = []
    for index, take in enumerate(sources.values(), 1):
        code = f"T{index:02d}"
        name = take["source"]
        assessment = record["assessment"][code]
        tracks = {}
        for part in TRACKS:
            placed = uses[name, part]
            coverage = assessment["coverage"][part]
            for item in placed:
                item["unreviewed"] = uncovered(item["src"], coverage["inspected"], take["frames"])
            tracks[part] = dict(totals(placed), items=placed, coverage=coverage)
        notes = [contrast(n, uses[name, n["track"]], take["frames"]) for n in assessment["notes"]]
        comparisons.append(dict(take=code, source=name, bound=name in mapping.values(),
                                frames=take["frames"], fps=take["fps"], tracks=tracks,
                                comparisons=notes, risk=assessment["risk"],
                                risk_pending=assessment["risk_pending"],
                                routing=assessment["routing"]))
    reviews = {}
    for section in ("work", "production"):
        entries = spec.get(section, [])
        require(isinstance(entries, list), "invalid retrospective")
        for entry in entries:
            fields(entry, "finding basis")
            label(entry["finding"])
            label(entry["basis"])
        reviews[section] = dict(entries=entries, status="recorded" if entries else "pending")

    return dict(status="structural_only", project=spec["project"],
                exchange_sha256=record["exchange_sha256"],
                director=record["response"]["response"]["director"],
                project_id=snap["project_id"], timeline=snap["timeline"], timeline_id=snap["base_id"],
                base_sha256=inspection["base_sha256"], fps=snap["fps"], origin=snap["origin"],
                duration=snap["duration"], bindings=spec["bindings"], takes=comparisons,
                unresolved=pending, disabled=disabled, subtitles=titles,
                facts=facts(spec.get("facts", {})),
                measurements=compare_measurements(spec.get("measurements", [])),
                retrospective=reviews, playback="unreviewed")


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("directory", type=Path)
    parser.add_argument("exchange_sha256")
    parser.add_argument("inspection", type=Path)
    args = parser.parse_args()
    try:
        record = reopen(args.directory, args.exchange_sha256)
        with args.inspection.open(encoding="utf-8") as stream:
            report = compare(record, read_json(stream), read_json(sys.stdin))
        print(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False))
    except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError):
        print("Stopped. Check exchange receipt, inspection and private evidence.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
