"""Read-only Resolve capture and offline mix handoff checks."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
import re
import subprocess
import sys

from cut_plan import digest, label, rate, require
from director_cut import snapshot, project_now, timelines, find_version
from screening import read_json


def capture(project_id, timeline):
    before = snapshot(project_id, timeline)
    rows, files = [], {}
    for i in range(1, timeline.GetTrackCount("audio") + 1):
        for item in timeline.GetItemListInTrack("audio", i):
            media = item.GetMediaPoolItem()
            files[media.GetUniqueId()] = media.GetClipProperty("File Path")
            rows.append([i, timeline.GetTrackName("audio", i), item.GetName(),
                         item.GetStart(True)-before["origin"], item.GetEnd(True)-before["origin"],
                         item.GetFades(), item.GetProperties()["Volume"], item.GetClipEnabled()])
    require(snapshot(project_id, timeline) == before, "timeline changed during capture")
    result = dict(timeline=before, mix_items=rows, files=files)
    unpack(result)
    return dict(result, capture_sha256=digest(result))


def finite(value):
    return type(value) in (float, int) and math.isfinite(value)


def unpack(data):
    t = data["timeline"]
    for field in ("project_id", "base_id", "settings", "start_tc"):
        label(t[field])
    require(rate(t["fps"]) > 0 and finite(t["duration"]) and t["duration"] > 0, "clock")
    if "capture_sha256" in data:
        require(data["capture_sha256"] == digest({k: data[k] for k in ("timeline","mix_items","files")}),
                "capture changed")
    raw = {}
    for number, lane, name, start, end, fades, gain, enabled in data["mix_items"]:
        key = ("A" + str(number), start, end)
        require(key not in raw and type(number) is int and type(enabled) is bool and finite(gain)
                and set(fades) == {"FadeIn", "FadeOut"}
                and all(finite(v) and 0 <= v <= end-start for v in fades.values()), "invalid audio row")
        raw[key] = (lane, name, fades, gain, enabled)
    result = []
    for item in t["items"]:
        track = item["track"]
        if not track.startswith("A"):
            continue
        cfg = t["tracks"][track]
        a, b = item["rec"]
        x, y = item["src"]
        require(all(map(finite, (a,b,x,y,item["speed"]))) and 0 <= a < b <= t["duration"]
                and 0 <= x < y and type(cfg["enabled"]) is bool and type(item["enabled"]) is bool,
                "invalid audio placement")
        lane, name, fades, gain, enabled = raw.pop((track,a,b))
        require((lane,name,enabled) == (cfg["name"],item["name"],item["enabled"]), "audio drift")
        src = t["sources"][item["media"]]
        result.append(dict(item, lane=lane, gain=gain, active=enabled and cfg["enabled"],
                           source=label(src["signature"]), fade=(fades["FadeIn"],fades["FadeOut"])))
    require(not raw and any(i["active"] for i in result), "missing audio coverage")
    return t, result


def picture(t):
    tracks = {k:v for k,v in t["tracks"].items() if not k.startswith("A")}
    items = [{k:v for k,v in i.items() if k not in ("id","links")}
             for i in t["items"] if i["track"] in tracks]
    sources = {i["media"]:t["sources"][i["media"]]["signature"] for i in items if i["media"]}
    return [tracks, items, sources] + [t[k] for k in (
        "project_id","origin","duration","fps","start_tc","progressive","settings","markers")]


def edge(i, side):
    return (i["source"], i["rec"][side], i["src"][side], i["speed"], side, i["active"])


def protected(rows):
    return Counter((edge(i, j), length) for i in rows for j,length in enumerate(i["fade"]) if length)


def coverage(i, rows):
    # Preserve source sync even when an editor has split the original across lanes.
    a,b = i["rec"]
    for other in sorted(rows, key=lambda x:x["rec"]):
        x,y = other["rec"]
        if (i["source"],i["active"],i["speed"]) != (other["source"],other["active"],other["speed"]):
            continue
        if i["rec"] == other["rec"] and i["src"] == other["src"]:
            return True
        if (i["speed"] == 100 and i["src"][1]-i["src"][0] == b-i["rec"][0]
                and other["src"][1]-other["src"][0] == y-x
                and i["src"][0]-i["rec"][0] == other["src"][0]-x and x <= a < y):
            a = y
            if a >= b:
                return True
    return False


def analyze(rows, sync):
    active = sorted((i for i in rows if i["active"]), key=lambda i:i["rec"])
    issues, listen = Counter(), set()
    joins = faded = 0
    for n, i in enumerate(active):
        a,b = i["rec"]
        for j in active[n+1:]:
            x,y = j["rec"]
            if x > b:
                break
            same = i["source"] == j["source"]
            where = str(x)
            if x < b:
                if same and i["speed"] == j["speed"] == 100 and i["src"][0]-a == j["src"][0]-x:
                    issues[("duplicate", where, i["source"], min(b,y))] += 1
                elif same or {i["track"],j["track"]} <= sync:
                    listen.add("overlap@" + where)
                continue
            continuous = same and i["src"][1] == j["src"][0]
            if continuous:
                joins += 1
                if i["gain"] != j["gain"] or i["speed"] != j["speed"]:
                    listen.add("level_or_speed@" + where)
            if continuous or i["track"] == j["track"] or {i["track"],j["track"]} <= sync:
                if i["fade"][1] or j["fade"][0]:
                    faded += int(continuous)
                    issues[("fade_without_overlap",where,edge(i,1),edge(j,0),i["fade"][1],j["fade"][0])] += 1
    return issues, listen, joins, faded


def ffmpeg(binary, source, filters, options=()):
    source = Path(source)
    require(source.is_file(), "missing audio source")
    p = subprocess.run([binary,"-nostdin","-hide_banner","-nostats","-progress","pipe:2","-xerror","-i",str(source.resolve()),
                        "-map","0:a:0",*options,"-af",filters,"-f","null","-"],
                       stderr=subprocess.PIPE, text=True)
    require(p.returncode == 0, "audio scan failed")
    return p.stderr


def measure(binary, source, expected=None):
    log = ffmpeg(binary, source, "ebur128=peak=true:framelog=verbose")
    if expected is not None:
        times = re.findall(r"out_time_us=(\d+)", log)
        require(times and abs(int(times[-1])/1000000 - expected) <= .1, "master duration mismatch")
    summary = log.split("Summary:")[-1]
    result = {}
    for key, token in (("lufs","I"),("lra","LRA"),("dbtp","Peak")):
        m = re.search(r"\b" + token + r":\s+(-?\d+(?:\.\d+)?)\s+", summary)
        require(m, "missing or silent master measurement")
        result[key] = float(m[1])
    return result


def sparse(binary, file, seconds):
    log = ffmpeg(binary, file, "silencedetect=noise=-70dB:d=0.25", ["-t",str(seconds)])
    return sum(float(x) for x in re.findall(r"silence_duration: ([0-9.]+)",log)) >= seconds*.9


def audit(data, sync=(), base=None, effects=(), binary="ffmpeg"):
    t, rows = unpack(data)
    sync = set(sync)
    require((sync | set(effects)) <= {i["track"] for i in rows}, "unknown lane")
    issues, listen, joins, faded = analyze(rows, sync)
    errors = set()
    prior = Counter()
    if base is not None:
        b, old = unpack(base)
        require(b["base_id"] != t["base_id"], "use a separate timeline")
        if picture(t) != picture(b):
            errors.add("picture_clock_or_marks_changed")
        if protected(old) - protected(rows):
            errors.add("director_fade_changed")
        for i in old:
            if not coverage(i, rows):
                errors.add("source_or_mute_changed@" + str(i["rec"][0]))
        prior = analyze(old, sync)[0]
        for i in rows:
            if not i["active"]:
                continue
            label(i["name"])
            if re.fullmatch(r"(?:Audio|Track|A)\s*\d+",label(i["lane"]),re.I):
                errors.add("name_lane@" + i["track"])
            if i["track"] in effects and i["rec"][1]-i["rec"][0] >= .9*t["duration"] and not coverage(i, old):
                file = data.get("files",{}).get(i["media"]) or t["sources"][i["media"]].get("source_file")
                require(file and i["src"][0] == 0 and i["speed"] == 100, "verify long effect source")
                if sparse(binary, file, (i["rec"][1]-i["rec"][0])/float(rate(t["fps"]))):
                    errors.add("sparse_full_length_effect@" + i["track"])
    for problem in issues:
        target = errors if base is not None and issues[problem] > prior[problem] else listen
        target.add(problem[0] + "@" + problem[1])
    return dict(status="HOLD" if errors else ("DIFF_CHECKED" if base else "INVENTORY"),
                errors=sorted(errors), listen=sorted(listen), continuous=joins, faded=faded,
                timeline_sha256=digest(t), playback="unreviewed")


def load(path):
    with Path(path).open(encoding="utf-8") as f:
        return read_json(f)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    sub = parser.add_subparsers(dest="mode",required=True)
    capture_args = sub.add_parser("capture")
    capture_args.add_argument("project")
    capture_args.add_argument("timeline")
    for mode in ("inventory","check"):
        p = sub.add_parser(mode)
        p.add_argument("candidate")
        p.add_argument("--sync", nargs="+", required=mode=="check")
        if mode == "check":
            p.add_argument("--base", required=True)
            p.add_argument("--effects", nargs="*", required=True)
            p.add_argument("--master", required=True)
            p.add_argument("--ffmpeg", default="ffmpeg")
            p.add_argument("--ceiling", type=float, default=-1)
    args = parser.parse_args()
    if args.mode == "capture":
        import DaVinciResolveScript
        project = project_now(DaVinciResolveScript.scriptapp("Resolve"),args.project)
        return capture(args.project, find_version(timelines(project),args.timeline))
    if args.mode == "inventory":
        return audit(load(args.candidate),args.sync or ())
    require(finite(args.ceiling), "peak ceiling")
    candidate = load(args.candidate)
    report = audit(candidate, args.sync, load(args.base), args.effects, args.ffmpeg)
    t = candidate["timeline"]
    from turnover import checksum
    report["master_sha256"] = checksum(args.master)
    report["master"] = measure(args.ffmpeg, args.master, t["duration"]/float(rate(t["fps"])))
    require(checksum(args.master) == report["master_sha256"], "master changed during measurement")
    if report["master"]["dbtp"] > args.ceiling:
        report["errors"].append("true_peak_above_ceiling")
        report["status"] = "HOLD"
    return report


if __name__ == "__main__":
    try:
        report = main()
        print(json.dumps(report,ensure_ascii=False,allow_nan=False))
        sys.exit(int(report.get("status") == "HOLD"))
    except Exception as exc:
        print(json.dumps(dict(status="HOLD",error=str(exc))))
        sys.exit(2)
