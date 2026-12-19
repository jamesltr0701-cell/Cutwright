# Final timeline and retrospective

## Read the selected version

At closeout confirm the director's final timeline ID and version from the actual decision. A last modified or currently active timeline may be a different cut. Use an existing [inspection](director-revision.md) of that exact version. When authorized to inspect an already open project, the read-only command is `python3 -B scripts/director_cut.py inspect --project-id "$PROJECT_ID" --base-id "$FINAL_ID"`. Keep the complete response privately. Never switch timelines, duplicate, save, relink, render or reopen a project for this comparison. Without such a snapshot report the gap. A plan or a list of selected takes cannot establish actual use.

Compare the frozen readback with the director's final choice and retain its `base_sha256` independently. If the cut changes, get a new readback. Check each original against the actual pool source by provenance, version and content. Bind its private review ID to the exact media pool UID and the inspection's source signature. A matching filename or duration alone is insufficient. Metadata cannot detect every file replacement. Leave ambiguous, absent, conformed or alternate sources unbound. Never guess a source offset.

## Compare after exchange

For each [exchanged batch](screening.md), prepare the following private evidence from existing records. The project key is the one used at screening. Use the actual project UID, final timeline UID, inspection hash and verified media bindings in place of the illustration. Optional sections may be omitted.

```json
{
 "project":"room","project_id":"demo-project","base_id":"original-id",
 "base_sha256":"replace-with-final-inspection-hash",
 "bindings":{"blue-r2":{"media":"clip-1","signature":"replace-with-source-signature",
                         "basis":"Original version checked against pool master"}},
 "facts":{"export":[{"subject":"Main file","status":"confirmed","basis":"Output inspected"}]},
 "measurements":[{"variant":"Main file","metric":"music_end_s","actual":23.6,
                  "reference":24,"basis":"Auditioned tail","reference_basis":"Card first frame",
                  "listening":"The room carries through the last chord."}],
 "work":[{"finding":"The longer pause lets the reply land.","basis":"Compare the two entrances."}],
 "production":[{"finding":"A clean pour survived the failed take.","basis":"Audio placement and original."}]
}
```

```sh
python3 -B scripts/closeout.py "$BATCH" "$EXCHANGE_SHA256" "$PRIVATE/inspection.json" < "$PRIVATE/evidence.json"
```

The comparison runs offline. Keep the report private. It identifies the timeline and uses half-open frames. Each original note has intersections with actual enabled placements, including the item ID, lane, source range and timeline-relative range. Add `origin` only for absolute record positions. The frame counts distinguish repeated placements across lanes from the union of source frames. These counts are neither film duration nor a judgment of rhythm. Look at the intervals used beyond the original picks, uncovered spans, and fault or question overlaps too.

- `not_matched` means no confirmed placement for that part of the note in this comparison. Check unbound sources and unresolved rows before drawing conclusions. One batch can leave the rest of the film unbound. Never add counts across batches without deduplicating item IDs.
- Disabled backups and subtitles are separate. Retimes, take selectors, uncertain sources, non-integer positions and incompatible clocks need individual checks. Enabled placements establish timeline structure. Watch and listen for actual visibility under overlays, effects, nested media, mix routing, automation and silence. Keep the original timeline intact.
- An exact segment in the cut does not approve the take or identity asset. Record `asset_approval`, `export` and `publication` separately by subject and evidence, each with `confirmed`, `denied` or `unknown`. Empty lists mean no evidence supplied. Never infer publication from a file.

## Check the deliverables

Use the approved brief for each variant. Compare the actual output to that reference. Each measurement needs its source. Supply a reference only with its basis. The script reports actual minus reference without a default threshold. Missing data stays unknown.

- **Sound.** Measure integrated loudness over the same programme range and channel layout as the agreed reference. Use the configured ffmpeg loudness meter where permitted. Record `integrated_lufs`, inspect true peak separately and listen at matched playback levels for dialogue, room changes and distortion. Do not normalize or set a universal loudness from another film.
- **Ending.** Listen from the final action through the card and silence. Locate the last audible decay and the natural musical phrase ending. Check for an abrupt fade, clipped reverb or a competing hit. For `music_end_s` use the audible end and, if useful, the first card frame in seconds from the same origin. A negative delta means the music finishes earlier. Judge the ending by ear. A measured gap cannot establish a natural resolution.
- **Delivery.** Check each output with the configured ffprobe. Verify dimensions, rate, codec, duration, audio and subtitle variants. Compare actual average video stream bitrate in decimal kb/s (`video_kbps`) to the corresponding target. Keep container bitrate (`container_kbps`) separate. When the stream rate is missing, measure video packet bytes over the matching span or leave it unknown. Check the complete export for playback, sync, subtitle breaks, safe areas and intended phone framing where relevant.

## Open two discussions

1. **Film.** What did the audience learn, when did it land and which performances survived? Contrast the independent observation, director response and actual edit. Invite the director to explain a disagreement. Keep an unconfirmed reason open.
2. **Production.** What prevented rework or caused it? Separate a missed check from a new idea after playback. Keep actual spend, estimates and unresolved charges distinct and cite their sources. Send execution issues back to coordination only as authorized.

Use a few strong before/after comparisons, at most five, in the existing project record. Keep conditions, counterexamples and uncertainty. Record objective measurements by source. Treat creative lessons as local until the director confirms a broader rule. Do not update a private profile automatically.
