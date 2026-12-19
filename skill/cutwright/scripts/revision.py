"""Offline limits and before/after checks for revisions. All frame ranges are half-open."""
from copy import deepcopy

import review
from cut_plan import digest, fields, frame, label, rate, require, span, tc_frames


def limits(scope, project_id, base_id, fingerprint, duration, rows, *, director):
    """Authority is supplied separately from the edit proposal."""
    options = ("cuts", "tail_delta", "review", "cues") if director else ("cuts",)
    fields(scope, "project_id base_id base_sha256 range handles", options)
    require(scope["project_id"] == project_id and scope["base_id"] == base_id
            and scope["base_sha256"] == fingerprint, "stale or wrong revision scope")
    a, b = span(scope["range"], duration)
    allowed = scope["handles"]
    require(isinstance(allowed, dict) and allowed and allowed.keys() <= rows.keys(),
            "unknown or empty item scope")
    cuts = scope.get("cuts", {})
    require(isinstance(cuts, dict) and cuts.keys() <= allowed.keys(), "unknown shot boundary")
    for key, pair in allowed.items():
        row = rows[key]
        require(row.get("src") is not None and type(row["length"]) is int,
                f"{key}: missing source frames or duration")
        lo, hi = span(pair, row["length"])
        x, y = span(row["src"], row["length"])
        require(lo <= x < y <= hi, f"{key}: limits must include retained frames")
        require(isinstance(cuts.get(key, []), list), "expected a list of internal cuts")
        for edge in cuts.get(key, []):
            require(0 < frame(edge) < row["length"], "bad shot boundary")
    return a, b


def check_trim(scope, key, old, new):
    require(key in scope["handles"], f"{key}: outside commissioned items")
    lo, hi = scope["handles"][key]
    x, y = old["src"]
    p, q = span(new["src"], old["length"])
    require(lo <= p < q <= hi and max(x, p) < min(y, q),
            f"{key}: outside reviewed handles or a different shot")
    for edge in scope.get("cuts", {}).get(key, []):
        require((x < edge < y) == (p < edge < q), f"{key}: changes internal shots")
    a, b = scope["range"]
    left, right = old["rec"]
    require(max(a, left) < min(b, right), f"{key}: adjacent item outside range")
    if left < a or right > b:
        require(new["rec"][0]-p == left-x, f"{key}: source drift outside range")
    for was, now in zip(old["rec"], new["rec"]):
        if was != now:
            require(a <= was <= b and a <= now <= b + scope.get("tail_delta", 0),
                    f"{key}: edit outside commissioned range")


def check_plan_scope(scope, plan, info, base, parent):
    """Limit a full-plan revision independently of its self-reported changed IDs."""
    old = {r["id"]: dict(r, length=base["sources"][r["source"]]["frames"])
           for r in parent["placements"]}
    new = {r["id"]: r for r in info["placements"]}
    limits(scope, plan["project_id"], plan["revision"]["base_id"], parent["plan_sha256"],
           parent["duration_frames"], old, director=False)
    require(old.keys() == new.keys(), "insert or removal requires separate selection")
    require(info["duration_frames"] == parent["duration_frames"], "plan duration changed")
    def order(rows):
        return sorted(rows, key=lambda k: (rows[k]["track"], rows[k]["rec"]))
    require(order(old) == order(new), "changed edit order")
    previous = {e["id"]: e for e in base["edits"]}
    proposed = {e["id"]: e for e in plan["edits"]}
    for key in plan["revision"]["change"]:
        require(previous[key].get("sync") == proposed[key].get("sync"), "sync pairing changed")
        before, after = old[key], new[key]
        require(all(before[k] == after[k] for k in ("uid", "source", "track")),
                f"{key}: source or track change requires separate selection")
        check_trim(scope, key, before, after)
    info["scope_sha256"] = digest(scope)


def linear(row, track, sources, fps):
    key = row["id"]
    require(row["enabled"] is True and track["enabled"] is True, f"{key}: disabled")
    require(row["kind"] == {"V": "video", "A": "audio"}.get(row["track"][0])
            and row["src"] is not None, f"{key}: unsupported item or wrong lane")
    require(row["speed"] == 100 and row["rec"][1]-row["rec"][0] == row["src"][1]-row["src"][0],
            f"{key}: retime or duration mismatch")
    src = sources[row["media"]]
    require(type(src["frames"]) is int, f"{key}: missing source duration")
    span(row["src"], src["frames"])
    require(src["online"] and src["progressive"] and rate(src["fps"]) == rate(fps)
            and src["type"] in (row["kind"].title(), "Video + Audio"),
            f"{key}: check media, rate or field order")
    tc_frames(src["start_tc"], rate(src["fps"]))
    for value in row["rec"]:
        frame(value)


def editable(row, track, sources, fps):
    require(track["locked"] is False, f"{row['id']}: locked")
    linear(row, track, sources, fps)
    require(not row["protected"], f"{row['id']}: inspect effects, fades, markers or takes manually")


def compare_anchor(cues, target, tracks, sources, fps):
    """Protect the full revealing interval across all enabled uses of the sound source."""
    require(isinstance(cues, list), "invalid cue list")
    for cue in cues:
        fields(cue, "picture frame audio src")
        pic = target.get(label(cue["picture"]))
        audio = target.get(label(cue["audio"]))
        require(pic and pic["kind"] == "video" and audio and audio["kind"] == "audio",
                "unknown picture or audio cue")
        for anchor in (pic, audio):
            linear(anchor, tracks[anchor["track"]], sources, fps)
        point = frame(cue["frame"])
        lo, hi = span(cue["src"], sources[audio["media"]]["frames"])
        require(pic["src"][0] <= point < pic["src"][1]
                and audio["src"][0] <= lo < hi <= audio["src"][1], "trimmed locked cue")
        reveal = pic["rec"][0] + point - pic["src"][0]
        for row in target.values():
            if row["track"][0] != "A" or row["media"] != audio["media"]:
                continue
            lane = tracks[row["track"]]
            if lane["enabled"] is False or row["enabled"] is False:
                continue
            linear(row, lane, sources, fps)
            start, stop = row["src"]
            first = max(start, lo)
            if first < min(stop, hi):
                lead = reveal - (row["rec"][0] + first - start)
                require(lead <= 0, f"{row['id']}: cue would reveal {lead} frames early")


def plan_trims(snapshot, scope, proposal):
    """Plan edge edits only. A suffix may shift uniformly by an explicitly authorized delta."""
    fields(proposal, "timeline feedback trims")
    name = label(proposal["timeline"])
    label(proposal["feedback"])
    require(name.casefold() != snapshot["timeline"].casefold(), "choose a fresh timeline name")
    edits = proposal["trims"]
    require(isinstance(edits, dict) and edits, "no trims")
    old = {r["id"]: r for r in snapshot["items"]}
    require(len(old) == len(snapshot["items"]), "ambiguous item IDs")
    for r in old.values():
        if r["id"] in edits:
            require(r["src"] is not None, "unavailable source")
    sources = snapshot["sources"]
    originals = {k: dict(r, length=sources[r["media"]]["frames"]) for k, r in old.items()
                 if r["media"] in sources}
    a, b = limits(scope, snapshot["project_id"], snapshot["base_id"], digest(snapshot),
                  snapshot["duration"], originals, director=True)
    require(edits.keys() <= scope["handles"].keys(), "uncommissioned item")
    delta = scope.get("tail_delta", 0)
    require(type(delta) is int and b + delta > a, "bad downstream shift")
    require(snapshot["progressive"], "interlaced timeline")
    require(tc_frames(snapshot["start_tc"], rate(snapshot["fps"])) == snapshot["origin"],
            "timeline origin and timecode disagree")
    reports = review.assess(sources, scope.get("review", []))
    tracks = snapshot["tracks"]
    target = deepcopy(old)
    differences, moves, trims = [], [], []
    boundary = False
    if delta:
        require(not snapshot["markers"], "timeline markers require separate retiming review")

    for key, row in old.items():
        after = target[key]
        start, stop = row["rec"]
        lane = tracks[row["track"]]
        if delta and start < b < stop:
            raise ValueError(f"{key}: spans the downstream shift, review sync separately")
        if key in edits:
            editable(row, lane, sources, snapshot["fps"])
            x, y = row["src"]
            p, q = span(edits[key], originals[key]["length"])
            require([x, y] != [p, q], f"{key}: unchanged trim")
            after["src"] = [p, q]
            after["rec"] = [start+p-x, stop+q-y]
            check_trim(scope, key, originals[key], after)
            kind = "picture" if row["kind"] == "video" else "audio"
            review.guard(reports, row["media"], kind, after["src"])
            if delta and row["track"] == "V1" and stop == b and stop+q-y == b+delta:
                boundary = True
            for side, diff in enumerate((p-x, q-y)):
                if diff:
                    expanding = (diff < 0) if side == 0 else (diff > 0)
                    trims.append((expanding, key, side, after["rec"][side]))
        elif delta and start >= b:
            require(lane["enabled"] is True and lane["locked"] is False and row["enabled"] is True,
                    f"{key}: cannot move protected suffix")
            if row["kind"] != "subtitle":
                editable(row, lane, sources, snapshot["fps"])
            require(type(start) is int and type(stop) is int, "subframe suffix")
            after["rec"] = [start+delta, stop+delta]
            moves.append((start, key, "move", start+delta))
        if after != row:
            differences.append({"item": key, "track": row["track"], "media": row["media"],
                                "src_before": row["src"], "src_after": after["src"],
                                "rec_before": row["rec"], "rec_after": after["rec"],
                                "operation": "trim" if key in edits else "shift"})
    require(not delta or boundary, "shift must match the commissioned V1 endpoint")

    def shift(item_id):
        was, now = old[item_id], target[item_id]
        require(was["src"] is not None, "unsupported linked item")
        return now["rec"][0]-was["rec"][0] - (now["src"][0]-was["src"][0])

    # A roll can make a J/L cut. The source-to-record phase must not drift.
    for key, row in old.items():
        after = target[key]
        for other in row["links"]:
            require(other in old, "unknown linked item")
            if row == after and old[other] == target[other]:
                continue
            require(key in old[other]["links"], "inconsistent item links")
            require(shift(key) == shift(other), "linked sync drift")
            require(max(after["rec"][0], target[other]["rec"][0]) <
                    min(after["rec"][1], target[other]["rec"][1]), "lost linked overlap")

    for track in tracks:
        keys = [k for k in old if old[k]["track"] == track]
        for left, right in zip(keys, keys[1:]):
            if target[left] == old[left] and target[right] == old[right]:
                continue
            gap = old[right]["rec"][0] - old[left]["rec"][1]
            remaining = target[right]["rec"][0] - target[left]["rec"][1]
            require(min(gap, remaining) >= 0, f"{track}: overlap or transition")
            if track.startswith("V"):
                shifted = (delta if track != "V1" and old[left]["rec"][1] < b
                           and old[right]["rec"][0] >= b else 0)
                require(remaining == gap+shifted, f"{track}: unexpected picture gap")
        if track == "V1" and keys:
            require(target[keys[0]]["rec"][0] == old[keys[0]]["rec"][0]
                    and target[keys[-1]]["rec"][1] == old[keys[-1]]["rec"][1] + delta,
                    "unexpected change to picture edges")
    require(max(row["rec"][1] for row in target.values()) == snapshot["duration"] + delta,
            "unexpected change to overall duration")
    compare_anchor(scope.get("cues", []), target, tracks, sources, snapshot["fps"])
    ops = [(k, s, pos) for expand, k, s, pos in trims if not expand]
    ops.extend((k, s, pos) for _, k, s, pos in sorted(moves, reverse=delta > 0))
    ops.extend((k, s, pos) for expand, k, s, pos in trims if expand)
    return differences, target, ops
