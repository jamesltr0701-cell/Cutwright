"""Record a private first impression, serve a neutral slate and exchange after viewing."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import stat
import sys
import tempfile

from check_selects import distinct_keys
from cut_plan import digest, fields, frame, label, rate, require, span
from review import uncovered

PICTURE = ("axis", "face", "torso", "joints", "balance", "causality", "liquid", "surroundings")
SOUND = ("offscreen",)
TRACKS = ("picture", "audio")


def union(pairs):
    runs = []
    for a, b in sorted(pairs):
        if runs and a <= runs[-1][1]:
            runs[-1][1] = max(runs[-1][1], b)
        else:
            runs.append([a, b])
    return runs


def evidence(take):
    fields(take, "source frames fps picture audio notes", ("risk",))
    label(take["source"])
    size = frame(take["frames"])
    require(size > 0, "empty take")
    rate(take["fps"])
    coverage = {}
    for track in TRACKS:
        samples = take[track]
        require(isinstance(samples, list), "coverage must be a list")
        runs = union(span(pair, size) for pair in samples)
        gaps = uncovered([0, size], runs, size)
        mode = "complete" if not gaps else ("partial" if runs else "unavailable")
        coverage[track] = dict(mode=mode, inspected=runs, missing=gaps)

    notes = take["notes"]
    require(isinstance(notes, list), "invalid observations")
    assessed = []
    for i, note in enumerate(notes):
        fields(note, "track src kind why", ("check",))
        track, kind = note["track"], note["kind"]
        require(track in TRACKS and kind in ("pick", "fault", "question", "observed"),
                "invalid track or observation")
        label(note["why"])
        if "check" in note:
            require(note["check"] in (PICTURE if track == "picture" else SOUND),
                    "wrong check for track")
        a, b = span(note["src"], size)
        missing = uncovered([a, b], coverage[track]["inspected"], size)
        require(kind == "question" or not missing or
                (kind == "pick" and missing != [[a, b]]), "insufficient coverage")
        assessed.append(dict(index=i, **note, missing=missing,
                             provisional=bool(missing) or kind == "question"))
    for pick in assessed:
        if pick["kind"] != "pick":
            continue
        pick["review_first"] = [n["index"] for n in assessed
                                if n["track"] == pick["track"] and n["kind"] in ("question", "fault")
                                and max(n["src"][0], pick["src"][0]) < min(n["src"][1], pick["src"][1])]
        pick["provisional"] |= bool(pick["review_first"])

    pending = []
    if "risk" in take:
        window = span(take["risk"], size)
        require(window[1] - window[0] >= 2, "process needs adjacent frames")
        for check in PICTURE + SOUND:
            seen = [n["src"] for n in assessed if n.get("check") == check
                    and not n["provisional"]]
            gaps = uncovered(window, seen, size)
            if gaps:
                pending.append(dict(check=check, unconfirmed=gaps))
        for n in assessed:
            if n["kind"] == "pick" and any(
                    (p["check"] in SOUND) == (n["track"] == "audio")
                    and any(max(a, n["src"][0]) < min(b, n["src"][1])
                            for a, b in p["unconfirmed"]) for p in pending):
                n["provisional"] = True
    picks = [n["index"] for n in assessed if n["kind"] == "pick"]
    faults = [n["index"] for n in assessed if n["kind"] == "fault"]
    questions = [n["index"] for n in assessed if n["kind"] == "question"]
    routing = dict(technical=faults, director=questions, candidates=picks,
                   discuss_salvage=bool(faults and picks), reshoot_authorized=False)
    return dict(coverage=coverage, notes=assessed, risk=take.get("risk"),
                risk_pending=pending, routing=routing)


def review_batch(batch):
    fields(batch, "project takes")
    label(batch["project"])
    takes = batch["takes"]
    require(isinstance(takes, list) and takes, "no takes")
    reports = {}
    for i, take in enumerate(takes, 1):
        reports[f"T{i:02d}"] = evidence(take)
    require(len({t["source"] for t in takes}) == len(takes), "repeated source")
    require(any(r["notes"] and any(c["inspected"] for c in r["coverage"].values())
                for r in reports.values()), "no independent observations")
    return reports


def read_json(stream):
    return json.load(stream, object_pairs_hook=distinct_keys)


def private_dir(root):
    require(root.is_dir() and not root.is_symlink() and
            root.stat().st_mode & 0o077 == 0, "private directory required")


def store_once(root, name, body):
    """Publish a complete file without replacing an existing or racing writer."""
    private_dir(root)
    envelope = dict(utc=datetime.now(timezone.utc).isoformat(), **body)
    receipt = digest(envelope)
    with tempfile.NamedTemporaryFile(dir=root, mode="w", encoding="utf-8") as f:
        json.dump(envelope, f, ensure_ascii=False, allow_nan=False)
        f.flush()
        os.fsync(f.fileno())
        os.link(f.name, root / name)
    return receipt


def get(root, name, receipt):
    private_dir(root)
    path = root / name
    mode = path.lstat().st_mode
    require(stat.S_ISREG(mode) and not mode & 0o077, "private regular file required")
    with path.open(encoding="utf-8") as stream:
        body = read_json(stream)
    require(digest(body) == receipt, "record mismatch")
    return body


def seal(root, batch):
    reports = review_batch(batch)
    root.mkdir(mode=0o700, exist_ok=False)
    receipt = store_once(root, "first.json", {"batch": batch})
    return dict(status="sealed", receipt=receipt, order=list(reports))


def first_pass(root, receipt):
    first = get(root, "first.json", receipt)
    reports = review_batch(first["batch"])
    return first, reports


def viewing_key(first, receipt):
    return digest([receipt, [t["source"] for t in first["batch"]["takes"]]])


def slate(root, receipt, originals):
    first, reports = first_pass(root, receipt)
    require(originals == [t["source"] for t in first["batch"]["takes"]],
            "original order or version changed")
    return dict(status="originals", viewing=viewing_key(first, receipt), order=list(reports))


def watched(response, reports, first, receipt):
    fields(response, "viewing watched director")
    require(response["viewing"] == viewing_key(first, receipt), "wrong screening")
    label(response["director"])
    ids = response["watched"]
    require(isinstance(ids, list) and len(ids) == len(reports) and set(ids) == set(reports),
            "await full viewing")


def exchange(root, receipt, response):
    first, reports = first_pass(root, receipt)
    watched(response, reports, first, receipt)
    token = store_once(root, "response.json", dict(receipt=receipt, response=response))
    return reopen(root, token)


def reopen(root, token):
    reply = get(root, "response.json", token)
    first, reports = first_pass(root, reply["receipt"])
    watched(reply["response"], reports, first, reply["receipt"])
    return dict(status="exchanged", exchange_sha256=token, first=first,
                response=reply, assessment=reports)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    sub = parser.add_subparsers(dest="action", required=True)
    for action in ("seal", "slate", "exchange", "reopen"):
        cmd = sub.add_parser(action, allow_abbrev=False)
        cmd.add_argument("directory", type=Path)
        if action != "seal":
            cmd.add_argument("exchange_sha256" if action == "reopen" else "receipt")
    args = parser.parse_args()
    try:
        if args.action == "seal":
            result = seal(args.directory, read_json(sys.stdin))
        elif args.action == "slate":
            result = slate(args.directory, args.receipt, read_json(sys.stdin))
        elif args.action == "exchange":
            result = exchange(args.directory, args.receipt, read_json(sys.stdin))
        else:
            result = reopen(args.directory, args.exchange_sha256)
    except (OSError, ValueError, KeyError, TypeError, OverflowError, RecursionError):
        # Never echo private filenames, arbitrary JSON keys, labels or judgments.
        print("Stopped. Check the private input, receipt, viewing and record state.", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
