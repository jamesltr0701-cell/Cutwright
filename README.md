# Cutwright

<p align="center"><img src="docs/assets/cutwright-hero-banner.png" alt="Cutwright — Footage review, selects and rough cuts" width="100%"></p>

[Wright Family](https://github.com/jamesltr0701-cell/Wright-Family)　·　[简体中文](README.zh-CN.md)

> Find the performance worth keeping, build a rough cut in DaVinci Resolve and see what still needs to be shot.

[Timeline handoff](skill/cutwright/references/turnover.md) checks the named cut, originals and rendered master before returning usage evidence to production.

## Try a scene

```text
$cutwright The tag flips too early in take two, but the clerk’s glance is perfect. Can we keep the glance? Show the usable range and where the sound can bridge.
```

`v0.6.0` · Codex Skill · Source available

[Mix handoff](skill/cutwright/references/mix.md) compares a director cut with an editable mix, checks actual overlaps and measures a rendered master.

The key doubles for a moment. Two seconds later, the shopkeeper looks back at the customer. Can you keep that look? Cutwright reviews live-action or generated footage against what the audience needs to understand. It can recommend a few frames of picture from one take and a usable sound from another.

## Independent screening and closeout in 0.4.0

```text
$cutwright Review this batch independently. Give me all the originals first.
Wait until I've watched before sharing your picks.
```

[Independent screening](skill/cutwright/references/screening.md) keeps the initial observations in a private local record. A neutral list checks original order and versions. After the director confirms viewing in conversation, compare both opinions. Preserve uncertain calls, viewing gaps, sound coverage and usable fragments alongside technical defects.

[Closeout](skill/cutwright/references/closeout.md) compares the exchanged notes against a read-only inspection of the final timeline. It distinguishes repeated placements from unique source frames and flags unverified intervals. Review the film and the production separately. Delivery references belong to each project. These offline tools have no playback sensor and never edit a project or publish a film.

## Bring a take or a cut

| Material | What to ask |
| --- | --- |
| Rushes | Which moments carry the performance? What can we salvage? |
| Alternate takes | Which one serves the scene, and what do we lose? |
| Rough cut | Where does the movement restart? Is the reaction readable? |
| Verified selects | How will the picture and sound overlap on a new timeline? |
| Feedback | Which frames need to move, and what stays locked in the next version? |
| Pickup list | Which gaps survive a trim, an insert or a sound bridge? |

## Try it

Attach footage or give an accessible path. Include any locked choices.

```text
$cutwright Compare takes A and B. We need to see her change her mind
before the door closes. Pick the best picture and sound separately.
Give me source ranges and tell me if a pickup is necessary.
```

For a fictional scene, the recommendation might be short.

> Keep A from about 5.4 to 7.2 seconds. Her hand stops on the latch before she looks back. Try B's latch at 1.1–1.7 seconds under that look. Check the room tone across the join. Hold off on the reverse angle until we see whether her change of mind reads in context.

## Revising a director's cut in 0.3.0

```text
$cutwright The first meeting feels rushed. See if we can recover the end
of her look from this take. Preview only. Keep the next scene intact.
```

Start from the director's timeline. Inspect it read-only, compare a proposed change with the commission and preview the exact frames that would move. Try the same performance first. Other takes, new shots, adjacent scenes and extra fixes stay suggestions until approved. A separate demo needs its own permission.

With authorization, [director_cut.py](skill/cutwright/references/director-revision.md) duplicates that timeline, adjusts only the scoped edges and checks all tracks against the expected result. A downstream shift requires an exact authorized frame count. Preserve the old version, verify the new one by ID and listen through the join. Review timing, effects, graphics, subtitles and mix in context. A structural match cannot confirm those.

## What changed in 0.2.1

Review the first take for the whole scene, then look for what later takes add. Keep a good middle or an isolated sound from a take with a broken ending. Return choices by scene and stop at the agreed handoff. Make a selects timeline only on request.

For critical moments the [optional coverage check](skill/cutwright/references/selects.md#critical-review-windows) separates a missing reference from a gap in viewing. It reports the exact missing spans and protects affected intervals in a plan. It relies on an editor's observations and makes no automatic content judgment.

## A new rough cut in Resolve

```text
$cutwright Use the checked selects. The audience learns the result when
the ticket turns over. Preserve the hesitation. Preview the timing only.
```

In the [fictional plan](skill/cutwright/references/example.json), the ticket turns at frame 48. Letting neutral room sound arrive 12 frames early can smooth the cut. Moving the announcement there would reveal the result half a second early. The checker can enforce a marked cue. Only watching and listening can tell you which sound gives it away.

- **Check** a plan offline, or **preview** it read-only against the active project. Compare source and timeline positions, J/L cuts, cues and feedback scope.
- **Apply** only when authorized for that version. The adapter creates a fresh timeline, checks every placement and tries to restore the previously active timeline. Interrupted attempts stay available for inspection. A taken name blocks another write.
- **Verify** by timeline ID and play the actual cut with sound. From 0.3.0, plan-based revision checks, previews and writes require a separate `--scope` alongside `--base`. Use a new name. The previous version stays intact. Review the remaining gap before requesting a pickup.

See the [workflow, commands and recovery steps](skill/cutwright/references/assembly.md). The adapter targets the Resolve Studio 21.2.1 scripting API, with progressive, same-rate, normal-speed material already in the media pool, continuous V1 and separate audio tracks. The independent rough-cut route rebuilds the placements in the plan. Existing effects, grades and mixes stay on the old timeline. No automatic project save, media generation, director approval or release.

[Playwright](https://github.com/jamesltr0701-cell/Playwright) can supply story intent and [Framewright](https://github.com/jamesltr0701-cell/framewright) can plan missing coverage. Both are optional. Use only a project's chosen profile for open decisions. Keep personal direction and real production data in that project.

## Install

Copy the complete [skill/cutwright](skill/cutwright) directory to `$CODEX_HOME/skills/cutwright` (usually `~/.codex/skills/cutwright`). Keep its references and scripts together. Open a new conversation and use `$cutwright`.

## Media and verification

Use a host with video inspection capabilities. Video Understanding may upload local media. For private offline work, specify local-only and provide local decoding tools such as ffmpeg and ffprobe. State which ranges were sampled and whether audio could be heard. Unavailable media limits the conclusions.

The [v0.1 selects format](skill/cutwright/references/selects.md) and its checker still work. Run the tests and the fictional plan offline with Python 3.9+ and the standard library from this repository.

```sh
python3 -B -m unittest discover -s tests
python3 -B skill/cutwright/scripts/rough_cut.py check skill/cutwright/references/example.json
```

For your own selects use `python3 -B skill/cutwright/scripts/check_selects.py selects.json`. This measures unique source coverage per track. Only intervals verified on the correct track can enter an assembly. The adapter tests use synthetic data and an in-memory Resolve model. No live project was edited for this release. A matched readback still needs an actual viewing pass.

## License

© 2026 Tairan Li · Apache License 2.0 with Commons Clause 1.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).
