"""Check evidence on critical source intervals. No decoding or semantic inference."""
import argparse
import json
import sys
from pathlib import Path

from check_selects import distinct_keys


def interval(pair, length):
    if (not isinstance(pair, list) or len(pair) != 2
            or any(type(n) is not int for n in pair) or not 0 <= pair[0] < pair[1] <= length):
        raise ValueError(f"invalid review interval {pair}")
    return pair


def uncovered(window, covered, length):
    """Coverage consists only of contiguous runs actually checked at source cadence."""
    if not isinstance(covered, list):
        raise ValueError("invalid coverage")
    pos, stop = window
    missing = []
    for a, b in sorted(interval(pair, length) for pair in covered):
        if a >= stop:
            break
        if pos < a:
            missing.append([pos, a])
        pos = max(pos, b)
    if pos < stop:
        missing.append([pos, stop])
    return missing


def assess(sources, checks):
    """Return local holds by source and track, including the actual missing runs."""
    if not isinstance(sources, dict) or not isinstance(checks, list):
        raise ValueError("expected sources and review list")
    out = []
    allowed = {"source", "kind", "window", "expected", "observed", "covered", "result", "at"}
    for row in checks:
        if not isinstance(row, dict) or not row.keys() <= allowed:
            raise ValueError("unknown review fields")
        key, kind = row.get("source"), row.get("kind")
        if not isinstance(key, str) or not key.strip() or key not in sources:
            raise ValueError("unknown review source")
        source = sources[key]
        length = source.get("frames") if isinstance(source, dict) else None
        if type(length) is not int or length <= 0 or kind not in ("state", "action", "sound"):
            raise ValueError(f"{key}: invalid length or review kind")
        a, b = interval(row.get("window"), length)
        result = row.get("result", "unknown")
        if result not in ("match", "mismatch", "unknown"):
            raise ValueError("invalid review result")
        missing = uncovered([a, b], row.get("covered", []), length)
        at = row.get("at")
        if at is not None and (type(at) is not int or not a <= at < b):
            raise ValueError("decisive frame outside review window")
        issues = []
        for field in ("expected", "observed"):
            value = row.get(field)
            if not isinstance(value, str) or not value.strip():
                issues.append("missing_" + field)
        if missing:
            issues.append("unheard" if kind == "sound" else "unseen")
        if kind == "action" and (at is None or b-a < 2):
            issues.append("unconfirmed_action")
        if result != "match":
            issues.append(result)
        out.append({"source": key, "track": "audio" if kind == "sound" else "picture",
                    "window": [a, b], "kind": kind, "missing": missing,
                    "issues": issues, "hold": bool(issues)})
    return out


def guard(reports, source, track, pair):
    for r in reports:
        if r["hold"] and (r["source"], r["track"]) == (source, track):
            a, b = r["window"]
            if max(a, pair[0]) < min(b, pair[1]):
                raise ValueError(f"{source} {track} review hold [{a},{b}): {r['issues']}"
                                 f" missing {r['missing']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", help="JSON file or - for stdin")
    path = parser.parse_args().file
    try:
        raw = sys.stdin.read() if path == "-" else Path(path).read_text(encoding="utf-8")
        doc = json.loads(raw, object_pairs_hook=distinct_keys)
        if not isinstance(doc, dict) or not doc.get("review"):
            raise ValueError("no review windows supplied")
        reports = assess(doc.get("sources"), doc["review"])
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(reports, ensure_ascii=False, indent=2))
    return int(any(r["hold"] for r in reports))


if __name__ == "__main__":
    sys.exit(main())
