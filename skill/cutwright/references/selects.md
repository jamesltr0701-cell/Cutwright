# Selects exchange

Use only for a requested structured handoff. Preserve the project's existing format where possible. A compact JSON example follows. All times are decimal **source seconds** relative to the beginning of the identified media, with an exclusive out. An export can be its own source. Use its own ID. Separate source IDs for different versions. A proposed range does not imply matching timeline coordinates.

```json
{
  "sources": {"shop-A": 8.5, "shop-B": 6},
  "selects": [
    {"source":"shop-A","track":"picture","in":5.4,"out":7.2,"precision":"estimate","reason":"The clerk looks up after the key leaves frame."},
    {"source":"shop-B","track":"audio","in":1.1,"out":1.7,"precision":"estimate","reason":"Clean latch for the incoming cut. Check perspective."}
  ]
}
```

Use verified durations. If a duration is unavailable, keep the finding provisional in prose. Track is picture or audio. Precision is estimate or verified. Reserve verified for directly checked boundaries. Overlap is allowed, including alternate edits. Empty selects are valid when nothing works. Record missing coverage separately. Omit a track when unreviewed.

From the installed skill directory run `python3 scripts/check_selects.py path/to/selects.json`. The script checks structure and bounds and reports the union of available seconds per source and track. It cannot verify the footage, approval, sync or edited running time.

For an authorized rough cut carry the existing document into the plan as `selects`, or transfer verified intervals in whole source frames. See [Assembly and recovery](assembly.md). A valid estimate remains an estimate. Do not round an approximate second boundary into a verified frame.

## Critical review windows

Keep normal viewing notes informal. For a disputed change or a state that matters, an assistant can use `python3 -B scripts/review.py -` with JSON on stdin, or pass an existing file path. Run only on evidence from actual inspection. For example, the courier is visible before the critical interval and gone afterwards.

```json
{"sources":{"platform-B":{"frames":180}},"review":[
  {"source":"platform-B","kind":"action","window":[88,97],"expected":"A continuous exit to the right",
   "observed":"Visible at 88, empty at 96","covered":[[88,89],[96,97]],"result":"unknown"}
]}
```

Use source frame intervals [in,out). A covered pair means **every frame** was inspected, or the whole sound span heard for `sound`. A single sampled frame n covers only [n,n+1). Pick the window to include the relevant action, including preparation and consequence. Use `state` for the applicable beat and `action` for the transition. Only report `match` after a real comparison. Give the decisive source frame in `at` for an action. Use `mismatch` for a failure and `unknown` for insufficient evidence. The example leaves [89,96) unexamined. Exit codes are 0 for complete reported matches, 1 for local holds and 2 for invalid input.

For assembly, carry existing checks in the plan's optional `review` list, preserving their scope and source version. A hold blocks only edits intersecting that source, track and window. Split around unusable material or resolve it on the actual footage. A reported match never creates verified coverage or director approval. The checker finds missing evidence and conflicting use. It cannot identify a costume, interpret movement, hear a cue or discover an omitted problem. The v0.1 selects format stays unchanged.
