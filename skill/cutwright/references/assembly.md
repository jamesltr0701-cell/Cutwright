# Assembly and recovery

Use for a new rough cut of progressive, constant-rate pool sources. When a director has edited the timeline, switch to [Director revision](director-revision.md). Work in a private project area. Keep existing selects, actual source evidence and feedback there. The [fictional plan](example.json) runs offline. Its IDs do not identify real media.

## Choose the operation

From the skill directory, Python 3.9+ can run this without Resolve or third-party packages.

```sh
python3 -B scripts/rough_cut.py check references/example.json
```

For connected operations use a host with the Resolve Studio scripting module available and the intended project already open. The adapter targets the Studio 21.2.1 API. Use the host's configured Python and scripting paths. In a scripting host that supplies a Resolve object, import `rough_cut` from this skill's scripts directory and use `run("preview", plan, resolve=resolve)`. Supply the same keyword options as the CLI with underscores. Do not weaken access settings, launch a project, import media or save a project to overcome a failed check.

1. **Check** compiles JSON offline. Compare tracks, cut positions, audio gaps, lead/tail frames, cue limits and version scope with what was actually seen and heard.
2. **Preview** resolves project and pool IDs, source signatures, clocks, the selected bin and the existing active timeline without changing them. It checks that the name is free. Review the result and honor the requested stop.
3. **Apply** only under explicit authority covering this version. Use the exact `preview_sha256` from that preview. The digest detects changes. It conveys no consent. Never automate preview straight into apply. Prevent concurrent editing, bin changes or timeline switching during the operation. Resolve appends to whichever timeline is current and provides no transaction around that check.
4. **Verify** reads an existing timeline by its exact UID and compares the full placement list. Compare plan and source signatures against the version's prior result. Read back a revision with the same base plan used to build it. For the separate viewing pass follow [Viewing notes](viewing.md).

```sh
python3 -B scripts/rough_cut.py check cut.json
python3 -B scripts/rough_cut.py preview cut.json
```

Only after authorization for the previewed version, using its digest in the shell variable.

```sh
python3 -B scripts/rough_cut.py apply cut.json --approve "$PREVIEW_SHA256"
```

For a later read-only check, use the returned `timeline_id`.

```sh
python3 -B scripts/rough_cut.py verify cut.json --timeline-id "$TIMELINE_ID"
```

Reports go to stdout. A stop gives a nonzero exit and diagnostic on stderr. Retain the existing plan and result with the project if requested. Do not put real plans, receipts or media in the skill repository.

## Build from the existing evidence

Use the current project's `GetUniqueId()` for `project_id`. Get source `uid` values from the corresponding MediaPoolItem's `GetUniqueId()`. Match the actual path, revision and content privately before pinning IDs. A name can match several clips. Read `FPS`, `Frames` and `Start TC` from `GetClipProperty()`. Audio-only sources can use a duration timecode when frame count is blank. The adapter checks online status, identity, clock and duration. Optional source `signature` pins the preview's `source_signatures` value against later relinks. Preview again after adding it. This metadata fingerprint cannot detect every replacement of a file in place.

| Plan field | Meaning |
| --- | --- |
| `timeline`, `fps`, `start_tc` | Fresh name, project rate and explicit timeline origin. `intent` is optional context. |
| `sources` | Map of version-specific source names to `uid`, `fps`, `frames`, `start_tc` and verified coverage. |
| `verified` on each source | Whole-frame `picture` and/or `audio` windows. Each edit must fit one checked window on its own track. |
| `selects` at root | Alternative to all `verified` fields. Embed the complete [v0.1 document](selects.md). Estimates confer no coverage. Verified source seconds and duration must convert exactly. If decimals are insufficient, recheck the boundaries on frames. |
| `edits` | Each has a stable `id`, `source`, `track`, `src` pair and `at`. Keep V1 continuous from zero. Use A1, A2, … for independent sound, dense track numbers and separate tracks for overlaps. Sound must fit inside the picture span. Review gaps and silence intentionally. |
| `sync` on audio | Optional matching picture edit ID. Requires the same source, shared frames and identical source-to-record offset. J lead and L tail are the extensions beyond that picture. Other takes may supply independent sound without this field. Check sync by ear. |
| `review` | Carry relevant [review windows](selects.md#critical-review-windows) on the corresponding source IDs. A held picture span can still have usable sound. |
| `keep` | Optional IDs whose entire edit rows remain unchanged in later versions. Use for required inclusions too. |
| `cues` | Optional timing locks. Each names a revealing audio `source` and protected `src` range, plus a `picture` edit ID and the first permitted `frame` on that picture's **source**. Every overlap of those audio frames is checked against the mapped picture event. A cue alone does not require its inclusion. |

**Clocks.** All frame pairs are half-open `[in,out)`. Source frame zero is the start of that source, even when its timecode reads 10:00:00:00. `at` and output `rec` are relative to timeline start. At 24 fps, a timeline starting at 01:00:00:00 has origin 86400. Source [24,72) at relative 48 maps to absolute [86448,86496). The adapter sends both source bounds, including the exclusive `endFrame`, plus absolute `recordFrame`, `trackIndex` and picture-only or audio-only `mediaType`. It checks the created timeline's actual start and frame rate before appending.

Supported rates are 24, 25, 30, 48, 50, 60 and 24000/1001, 30000/1001, 60000/1001 (also 23.976, 29.97, 59.94). Use HH:MM:SS:FF for non-drop and HH:MM:SS;FF for valid 29.97/59.94 drop-frame labels. Match the project's drop mode. Reconcile mixed rates, VFR, interlacing, subframe edits, speed changes, nonstandard audio mapping or missing metadata first. Never force project settings or round to fit. The adapter builds straight cuts on one picture track with independent frame-aligned audio placements and adds stereo tracks as needed. It does not set clip linking, create transitions, carry grades, copy effects or mix sound.

## Revise from feedback

Copy the complete reviewed plan to the new version, change `timeline`, edit only the affected placements and add a `revision` object. For the example, move `call.at` from 48 to 54 and keep the picture and rustle unchanged.

```json
{"base_id":"previous-timeline-uid","feedback":"Let the ticket register for six frames.","change":["call"]}
```

From v0.3.0 use `--base previous.json --scope scope.json` for check, preview and apply. Keep the scope independent of the proposal's `change` list. Derive it from the commission and inspected handles. For this example use the previous plan's actual `plan_sha256` and its timeline UID.

```json
{"project_id":"demo-project","base_id":"previous-timeline-uid","base_sha256":"previous-plan-hash",
 "range":[48,78],"handles":{"call":[0,24]}}
```

```sh
python3 -B scripts/rough_cut.py check new.json --base previous.json --scope scope.json
```

Here `range` is timeline-relative, and `handles` and optional internal `cuts` use source frames keyed by **edit ID**. Only the existing call may move within those bounds. The checker protects the edit set, sources, tracks, sync pairs, existing locks, cues, duration and scope. It checks the exact changes against the feedback list. For readback of an older revision, `verify` still accepts `--base` alone. Include the scope for current revisions.

Connected preview and apply check the identified base against the previous plan. This route rebuilds a complete plan. It does not carry unplanned grades, effects or mix changes. Once someone cuts or finishes the timeline by hand, use its actual edit as the baseline. Recheck the meaning of any moved cue with sound.

## Recover and report

- On a stale preview, changed project, missing source or occupied name, stop. Verify the intended version by UID. Do not retry writes against an existing timeline, resume by appending, delete partials or overwrite anything.
- After creation the adapter checks the active project and new timeline before each append. It checks the returned item immediately, then rereads all tracks, media IDs, source and record ranges, enabled state, speed and duration. It attempts to restore the original timeline on success or interruption when still safe. If there was no timeline, the new one may remain active.
- A timeout, process death or failed restore can leave a partial or complete new timeline active. Locate it by the reported name and confirm its UID from the project. Use `verify` first. If incomplete, keep it for diagnosis, return to the intended context with appropriate authority and preview a fresh name before a separately covered attempt.
- A matched structure is still `playback: unreviewed`. It cannot prove sync, performance, source freshness, audibility, story order or a saved project. View the actual cut and disclose any gaps before reporting an editorial result. No automatic save, render, pickup or delivery follows.
