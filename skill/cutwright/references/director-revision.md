# Revising a director's cut

## Start with the feedback

“The first meeting feels rushed.” Watch the reviewed version with its lead-in, sound and next scene. Locate the first look, its reception and the point where the exchange ends. Check the same sources just beyond the current cut. If the look continues, try letting it finish before the reply. Test whether that steals a necessary response. Compare both versions at speed and at the same level. A small pause can change who appears to initiate the meeting.

Keep the director's selected performances and order. A local instruction allows only the agreed in/out changes and recovery from the same continuous performance. Use the actual brief and approved boundaries. Do not set a target shot length. If there is no room, explain which action is missing or what the next scene would lose. Another take, a new shot even inside the same file, a change next door, a mix repair or an unrelated creative improvement stays a suggestion. A separately authorized demonstration stays separate until accepted. New timing across a scene boundary also needs specific authority.

Start with the actual timeline, including work done since the rough cut. Preserve the original and each revision. For an independent assembly use [Assembly and recovery](assembly.md). Keep receipts, media and feedback inside the private project. The assistant prepares machine inputs from existing decisions. No per-take form is required.

## Inspect and plan

Run from the installed skill directory. Connected operations use the already open project, Resolve Studio 21.2.1 scripting API and the host's configured scripting Python. Use the exact project and timeline `GetUniqueId()` values. Never open, switch or save projects for inspection. Only `apply` writes to Resolve. Without access use a paper proposal or an existing inspection.

```sh
python3 -B scripts/director_cut.py inspect --project-id "$PROJECT_ID" --base-id "$BASE_ID"
```

Keep that JSON result as `inspection.json` in authorized private working storage. It includes names, actual item IDs, track state, media bindings, relative positions and a digest. In a host providing a Resolve object, import `director_cut` from the scripts folder and call `run("inspect", resolve=resolve, project_id=project_id, base_id=base_id)`. For the offline check pass the inspection as `baseline`, with the two decoded documents as `scope` and `proposal`.

All ranges are whole frames, half-open [in,out). The inspection's `rec` and the scope's `range` start from timeline zero, independent of its start timecode. Source frames start from media zero. Use the actual item UID for each placement, including linked audio. Check original sound and picture separately. Do not subtract source timecode from timeline timecode to find handles.

For this fictional roll, both picture items use their own source frames [24,48). The first plays at [24,48) on the timeline and the reply at [48,72). Replace the placeholders with the actual inspected IDs and hash.

**scope.json** records the independent commission. The fingerprint is the inspection's `base_sha256`. List only authorized items. Each `handles` pair bounds a verified continuous source interval including the retained frames. Check those handles against the original performance and any internal cuts. Neither a file's length nor an offered trim establishes usable coverage.

```json
{
  "project_id":"demo-project","base_id":"original-id","base_sha256":"inspection-hash",
  "range":[24,72],"handles":{"look":[24,56],"reply":[20,48]}
}
```

**proposal.json** names a fresh version and requests source in/out pairs. Let the look finish and give up six frames of the reply's lead. The change is illustrative. It leaves both outer boundaries fixed and keeps the original audio in place.

```json
{
  "timeline":"Meeting v2","feedback":"The meeting feels rushed.",
  "trims":{"look":[24,54],"reply":[30,48]}
}
```

The picture join moves from relative frame 48 to 54. A 24 fps timeline starting at 01:00:00:00 now cuts at absolute frame 86454. Never hand the absolute value to `trims`. If a sound edge must also change, include the authorized audio item in both documents. Linked audio and video keep source phase and overlap. Listen to the resulting J or L cut.

Optional entries belong in the scope.

| Entry | Use |
| --- | --- |
| `cuts` | Internal source shot boundaries by item ID, e.g. `{"look":[56]}`. No marked shot can be added or removed by a trim. Use conservative handles when internal boundaries are unknown. |
| `review` | Existing [critical windows](selects.md#critical-review-windows) with `source` set to the inspection's media pool UID. A held overlap stops the affected trim. |
| `cues` | A list such as `[{"picture":"reply","frame":30,"audio":"call","src":[0,8]}]`. Use timeline item IDs with source frames. Keep the picture anchor and the indicated audio range present. Every enabled audio placement of this pool item is checked for an early overlap. Check other imports, stems, subtitles, overlays, gestures and music by viewing and listening. |
| `tail_delta` | Default 0. Only use a signed, specifically authorized whole-frame shift when the segment ends at a V1 cut. That edge must change by exactly the same amount. All items starting at or after the old boundary shift uniformly, including titles or subtitles where supported. Their source content is fixed. No adjacent trim. Review every listed move and the new duration. |

## Check, preview and stop

```sh
python3 -B scripts/director_cut.py check --snapshot inspection.json --scope scope.json --proposal proposal.json
python3 -B scripts/director_cut.py preview --scope scope.json --proposal proposal.json
```

`check` runs without Resolve. `preview` rereads the live base and checks the context read-only. Compare every source interval, record interval, link, sound tail and shifted item. Resolve cannot infer a shot, attention, intention, intelligibility or acceptance from metadata. A proposal cannot widen its own scope. Leave the commission unchanged unless the director changes it.

Proceed only for supported, online, progressive, constant-rate, normal-speed media with known frame bounds. Review fractional positions, retimes, offline media, effects, fades, markers, take selectors, locked or disabled targets, transitions, track overlaps and ambiguous bindings manually. A continuous mix straddling the shift, timeline markers, or a protected downstream item can block a ripple. Do not unlock, mute, strip effects or relink to pass. If Resolve omits required values, stop. An unavailable command or an incompatible snapshot never licenses a rebuild.

## Apply once, verify and watch

Only with permission covering the intended version and the reviewed changes, use the returned `preview_sha256`. It detects drift and carries no authority. Never chain a preview directly into a write. Prevent simultaneous edits, rendering and timeline changes. Resolve exposes no transaction for this operation.

```sh
python3 -B scripts/director_cut.py apply --scope scope.json --proposal proposal.json --approve "$PREVIEW_SHA256"
```

The adapter duplicates the exact base, checks the duplicate and its item identities, trims inward before shifting or extending, disables automatic linked changes and checks each destination. It compares all readable track placements and properties against the expected edit, rereads the original and tries to restore the previously active timeline. It never deletes an attempt or saves a project. A stop can leave an active or partial duplicate. Locate it by name, confirm its ID and inspect before any further action. Never retry by writing to it.

```sh
python3 -B scripts/director_cut.py verify --scope scope.json --proposal proposal.json --timeline-id "$TIMELINE_ID"
```

Use the same documents for verification. An occupied name, stale origin or changed context calls for a fresh inspection. For a further revision use the chosen actual timeline as the next base. Each new version has its own scope.

A match covers structure and the fields exposed to the adapter. Source metadata cannot prove that file bytes stayed identical. Grades, mix routing, automation, keyframes, title contents, subtitle styling, nested effects and active-only properties can be opaque. A duplicate or an unsupported read may fail conservatively. Play back the approved comparison in context using [Viewing notes](viewing.md). State what was heard and seen, what remains unreviewed and whether the requested change helps. Leave export, save, relink and any other intervention to a separate instruction.
