"""Compile a reviewed rough-cut plan to source offsets and timeline frame positions."""
import hashlib
import json
import re
from fractions import Fraction

import check_selects
import review


def require(ok, message):
    if not ok:
        raise ValueError(message)


def fields(row, needed, optional=()):
    required = set(needed.split())
    require(isinstance(row, dict) and required <= row.keys() <= required.union(optional),
            f"expected fields {needed}, optional {', '.join(optional) or 'none'}")


def label(value):
    require(isinstance(value, str) and value and value == value.strip()
            and value.isprintable(), "expected nonblank name or ID")
    return value


def frame(value):
    require(type(value) is int and value >= 0, "expected nonnegative whole frame")
    return value


def span(value, length):
    require(isinstance(value, list) and len(value) == 2
            and frame(value[0]) < frame(value[1]) <= length, f"invalid source range {value}")
    return value


def digest(value):
    data = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(data.encode()).hexdigest()


def rate(value):
    """Resolve displays rounded labels. Keep time arithmetic rational."""
    require(type(value) in (int, float, str), "invalid fps")
    raw = str(value)
    require(re.fullmatch(r"[0-9]{1,5}(?:[.][0-9]{1,6}|/1001)?", raw), "invalid fps label")
    n = Fraction(raw)
    for display, exact in (("23.976", 24000), ("29.97", 30000), ("59.94", 60000)):
        if n in (Fraction(display), Fraction(exact, 1001)):
            return Fraction(exact, 1001)
    require(n in (24, 25, 30, 48, 50, 60), f"unsupported fps {value}")
    return n


def tc_frames(tc, fps):
    """A timecode label expressed as frames since midnight, never a source in."""
    match = re.fullmatch(r"([0-9]{2}):([0-9]{2}):([0-9]{2})([:;])([0-9]{2})", label(tc))
    require(match, f"bad timecode {tc}")
    h, m, s, f = (int(match[i]) for i in (1, 2, 3, 5))
    nominal = round(fps)
    require(h < 24 and m < 60 and s < 60 and f < nominal, f"bad timecode {tc}")
    minutes = h * 60 + m
    count = (minutes * 60 + s) * nominal + f
    if match[4] == ";":
        require(fps in (Fraction(30000, 1001), Fraction(60000, 1001)), "invalid DF rate")
        skip = 2 if nominal == 30 else 4
        require(m % 10 == 0 or s != 0 or f >= skip, "nonexistent drop-frame label")
        count -= skip * (minutes - minutes // 10)
    return count


def verified_ranges(plan, fps):
    sources = plan["sources"]
    require(isinstance(sources, dict) and sources, "missing sources")
    windows, ids = {}, set()
    for key, source in sources.items():
        label(key)
        fields(source, "uid fps frames start_tc", ("verified", "signature"))
        if "signature" in source:
            require(re.fullmatch("[a-f0-9]{64}", label(source["signature"])), "bad source signature")
        uid = label(source["uid"])
        require(uid not in ids, "same media UID used under multiple source IDs")
        ids.add(uid)
        require(rate(source["fps"]) == fps, f"{key}: mixed frame rates need conform")
        tc_frames(source["start_tc"], fps)
        require(frame(source["frames"]) > 0, "empty source")
        tracks = source.get("verified", {})
        require(isinstance(tracks, dict) and tracks.keys() <= {"picture", "audio"},
                f"{key}: invalid verified tracks")
        for kind, ranges in tracks.items():
            require(isinstance(ranges, list), "invalid verified spans")
            windows[key, kind] = [span(pair, source["frames"]) for pair in ranges]

    if "selects" in plan:
        require(all("verified" not in src for src in sources.values()),
                "use either embedded v0.1 selects or verified frame ranges")
        doc = plan["selects"]
        check_selects.validate(doc)
        for row in doc["selects"]:
            key = row["source"]
            if key not in sources or row["precision"] != "verified":
                continue
            length = sources[key]["frames"]
            require(Fraction(str(doc["sources"][key])) * fps == length,
                    f"{key}: duration mismatch, verify on source frames")
            pair = [Fraction(str(row[k])) * fps for k in ("in", "out")]
            require(all(n.denominator == 1 for n in pair),
                    f"{key}: fractional boundary, verify on source frames")
            windows.setdefault((key, row["track"]), []).append(span(list(map(int, pair)), length))
    return windows


def distinct_ids(values):
    require(isinstance(values, list), "expected list of IDs")
    ids = {label(x) for x in values}
    require(len(ids) == len(values), "duplicate ID")
    return ids


def check_cues(plan, by_id):
    """Prevent any placement of annotated revealing audio before its picture event."""
    cues = plan.get("cues", [])
    require(isinstance(cues, list), "invalid cues")
    checks = []
    for cue in cues:
        fields(cue, "source src picture frame")
        key = label(cue["source"])
        require(key in plan["sources"], "unknown cue source")
        lo, hi = span(cue["src"], plan["sources"][key]["frames"])
        pic = by_id.get(label(cue["picture"]))
        reveal = frame(cue["frame"])
        require(pic and pic["track"] == "V1" and pic["src"][0] <= reveal < pic["src"][1],
                "missing picture anchor or trimmed reveal")
        limit = pic["at"] + reveal - pic["src"][0]
        for row in by_id.values():
            if row["track"] == "V1" or row["source"] != key:
                continue
            a, b = row["src"]
            if max(lo, a) < min(hi, b):
                first = row["at"] + max(lo, a) - a
                require(first >= limit, f"{row['id']}: cue {limit-first} frames early")
                checks.append({"audio": row["id"], "first": first, "not_before": limit})
    return checks


def check_revision(plan, base, by_id):
    """Compare the whole replacement edit to a specific previously verified version."""
    rev = plan.get("revision")
    if "revision" not in plan:
        require(base is None, "base supplied without revision")
        return
    fields(rev, "base_id feedback change")
    label(rev["base_id"])
    label(rev["feedback"])
    change = distinct_ids(rev["change"])
    require(change, "empty revision")
    if base is None:  # Only acceptable for reading a parent as a snapshot.
        return
    require(plan["timeline"].casefold() != base["timeline"].casefold(), "reuse of old name")
    require(plan["project_id"] == base["project_id"] and plan["start_tc"] == base["start_tc"]
            and rate(plan["fps"]) == rate(base["fps"]), "changed project or timeline clock")
    for key in base["sources"].keys() & plan["sources"].keys():
        a, b = base["sources"][key], plan["sources"][key]
        require(all(a[k] == b[k] for k in ("uid", "frames", "fps", "start_tc"))
                and ("signature" not in a or a["signature"] == b.get("signature")),
                f"{key}: use a new source ID for a replacement")
    for old in base.get("review", []):
        if old["source"] in plan["sources"]:
            require(any(all(new[k] == old[k] for k in ("source", "kind", "window"))
                        for new in plan.get("review", [])), "missing prior review window")
    previous = {x["id"]: x for x in base["edits"]}
    changed = {i for i in previous.keys() | by_id.keys() if previous.get(i) != by_id.get(i)}
    keep = set(base.get("keep", []))
    require(keep <= set(plan.get("keep", [])) and not changed & keep, "locked edit changed")
    require(all(cue in plan.get("cues", []) for cue in base.get("cues", [])), "removed cue lock")
    for cue in base.get("cues", []):
        anchor = cue["picture"]
        require(previous[anchor]["source"] == by_id[anchor]["source"], "changed reveal source")
    require(changed == change, f"feedback scope mismatch, actual changes {sorted(changed)}")


def _compile(plan, base=None):
    fields(plan, "project_id timeline fps start_tc sources edits",
           ("selects", "keep", "cues", "revision", "intent", "review"))
    label(plan["project_id"])
    label(plan["timeline"])
    if "intent" in plan:
        label(plan["intent"])
    fps = rate(plan["fps"])
    origin = tc_frames(plan["start_tc"], fps)
    windows = verified_ranges(plan, fps)
    reports = review.assess(plan["sources"], plan.get("review", []))
    require(isinstance(plan["edits"], list) and plan["edits"], "no edits")
    by_id, tracks, placements = {}, {}, []
    for row in plan["edits"]:
        fields(row, "id source track src at", ("sync",))
        key, name = label(row["source"]), label(row["id"])
        track = label(row["track"])
        require(name not in by_id and key in plan["sources"], f"{name}: duplicate or unknown source")
        require(track == "V1" or re.fullmatch(r"A[1-9][0-9]*", track), "expected V1 or An")
        require(len(track) <= 6 and int(track[1:]) <= len(plan["edits"]), "sparse track index")
        kind = "picture" if track == "V1" else "audio"
        start, end = span(row["src"], plan["sources"][key]["frames"])
        require(any(a <= start and end <= b for a, b in windows.get((key, kind), [])),
                f"{name}: outside a verified {kind} interval")
        review.guard(reports, key, kind, [start, end])
        at = frame(row["at"])
        out = at + end - start
        tracks.setdefault(track, []).append((at, out))
        by_id[name] = row
        placements.append({"id": name, "track": track, "source": key,
                           "uid": plan["sources"][key]["uid"],
                           "src": [start, end], "rec": [at, out],
                           "absolute": [origin + at, origin + out]})
    require("V1" in tracks, "missing V1")
    require(all(f"A{i}" in tracks for i in range(1, len(tracks))), "audio tracks must start at A1")
    require(distinct_ids(plan.get("keep", [])) <= by_id.keys(), "unknown locked edit")
    length = max(b for a, b in tracks["V1"])
    gaps = {}
    for track, ranges in tracks.items():
        cursor = 0
        gaps[track] = []
        for a, b in sorted(ranges):
            require(cursor <= a and b <= length, f"{track}: overlap or outside picture")
            if cursor < a:
                require(track != "V1", "uncovered picture")
                gaps[track].append([cursor, a])
            cursor = b
        if cursor < length:
            gaps[track].append([cursor, length])

    splits = []
    for row in by_id.values():
        if "sync" not in row:
            continue
        pic = by_id.get(label(row["sync"]))
        require(row["track"] != "V1" and pic and pic["track"] == "V1"
                and pic["source"] == row["source"], "invalid sync pair")
        a, b = row["src"]
        p, q = pic["src"]
        require(row["at"] - a == pic["at"] - p and max(a, p) < min(b, q),
                f"{row['id']}: sync drift or no shared frames")
        splits.append({"audio": row["id"], "picture": pic["id"],
                       "J_lead": max(0, p-a), "L_tail": max(0, b-q)})
    checks = check_cues(plan, by_id)
    check_revision(plan, base, by_id)
    return {"timeline": plan["timeline"], "project_id": plan["project_id"],
            "plan_sha256": digest(plan), "fps": str(fps), "start_tc": plan["start_tc"],
            "start_frame": origin,
            "source_tc": {key: s["start_tc"] for key, s in plan["sources"].items()},
            "duration_frames": length, "placements": placements, "gaps": gaps,
            "review": reports, "splits": splits, "cue_checks": checks, "keep": plan.get("keep", []),
            "picture_cuts": sorted(a for a, _ in tracks["V1"] if a),
            "revision": plan.get("revision"), "intent": plan.get("intent")}


def compile_plan(plan, base=None):
    require(isinstance(plan, dict) and ("revision" in plan) == (base is not None),
            "a revision requires its base plan")
    parent = _compile(base) if base is not None else None
    return _compile(plan, base), parent
