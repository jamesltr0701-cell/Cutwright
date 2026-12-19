"""Check proposed source intervals and count unique coverage per track."""
import argparse
import json
import math
from pathlib import Path


def seconds(value):
    if type(value) not in (float, int) or not math.isfinite(value) or value < 0:
        raise ValueError("expected finite, non-negative seconds")
    return value


def unique_duration(intervals):
    total = end = 0
    for start, stop in sorted(intervals):
        total += max(0, stop - max(start, end))
        end = max(end, stop)
    return round(total, 6)


def validate(doc):
    if not isinstance(doc, dict) or set(doc) != {"sources", "selects"}:
        raise ValueError("expected sources and selects")
    sources, rows = doc["sources"], doc["selects"]
    if not isinstance(sources, dict) or not sources or not isinstance(rows, list):
        raise ValueError("expected nonempty source map and selects array")
    for key, duration in sources.items():
        if not key.strip() or seconds(duration) == 0:
            raise ValueError("missing source ID or zero duration")
    ranges = {}
    for n, row in enumerate(rows, 1):
        try:
            if not isinstance(row, dict) or set(row) != {"source", "track", "in", "out", "precision", "reason"}:
                raise ValueError("check fields against the selects format")
            key, track = row["source"], row["track"]
            if not isinstance(key, str) or key not in sources:
                raise ValueError("unknown source")
            if track not in ("picture", "audio") or row["precision"] not in ("estimate", "verified"):
                raise ValueError("invalid track or precision")
            if not isinstance(row["reason"], str) or not row["reason"].strip():
                raise ValueError("missing reason")
            start, stop = seconds(row["in"]), seconds(row["out"])
            if not start < stop <= sources[key]:
                raise ValueError("interval reversed, empty or beyond source")
            ranges.setdefault(key, {}).setdefault(track, []).append((start, stop))
        except ValueError as error:
            raise ValueError(f"select {n}: {error}") from error
    return {k: {t: unique_duration(v) for t, v in tracks.items()} for k, tracks in ranges.items()}


def distinct_keys(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError(f"duplicate key: {key}")
        result[key] = value
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    args = parser.parse_args()
    try:
        doc = json.loads(args.file.read_text(encoding="utf-8"), object_pairs_hook=distinct_keys)
        print(json.dumps({"unique_source_seconds": validate(doc)}, ensure_ascii=False))
    except (OSError, ValueError, OverflowError) as error:
        parser.error(str(error))
