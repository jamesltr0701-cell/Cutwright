# Director cut to editable mix

Preserve the hand-cut timeline and its reference playback. Work on a separately authorized duplicate. Keep picture, captions, grades, J/L cuts, intentional silence, disabled backups and natural tails. Use the actual source clips and their handles. Give each lane a control purpose and each clip an event name. Separate speakers and actions where independent control helps. Leave inseparable sync, clothing and room sound together. Keep a continuous source playing once, including across picture cuts.

1. Inventory before editing. Listen without music. Directly join aligned clips even across tracks, leaving both native fades at zero. Try a straight cut across compatible room sound too. Crossfade only inside a real overlap with useful handles. Listen for doubled syllables, phase shifts and holes. Openings, endings and isolated effects are separate decisions.
2. Set dialogue perspective with clip gain and local automation. Match levels when auditioning repairs. Add room sound only where needed, then spot effects at real events with their natural tails. Keep them individually editable. Full-length stems are for delivery or archive. Fit music last.
3. Run the check on the saved version and its exported master. Listen to every changed join in isolation and in context, then play through at normal speed. Check low playback level, mono and the intended devices. Record any gaps. Keep creative edits and grading under separate authority.

## Commands

Run from scripts with the Resolve scripting environment for capture. Keep JSON private. Capture each identified timeline twice internally to detect drift.

```sh
python3 -B mix.py capture PROJECT_ID DIRECTOR_ID > base.json
python3 -B mix.py capture PROJECT_ID MIX_ID > candidate.json
python3 -B mix.py inventory candidate.json --sync A1 A2
python3 -B mix.py check candidate.json --base base.json --sync A1 A2 --effects A3 A4 --master render.mov --ffmpeg ffmpeg --ceiling -1 > report.json
```

List interchangeable sync tracks together. Declare all added effects lanes or pass --effects with no values if none. Use the agreed true peak ceiling in dBTP. The default provides 1 dB of headroom. Integrated LUFS and LRA inform listening. The check decodes the first audio stream and compares duration within 100 ms. Check additional languages separately. Verify export identity independently. Preserve report.json under the mix key of closeout evidence.

Frame ranges are half-open. New fades on abutting same-lane, continuous-source or declared sync pairs and new matching-phase playback of the same source stop delivery. Track labels, captured picture settings, source coverage, enabled states and existing fades are checked. Inventory reports inherited issues without changing them. For new effects spanning at least 90% of the timeline, 90% silence below −70 dB in runs of 250 ms or more stops delivery for cue preparation. Review long continuous beds separately.

The comparison covers linear frame mappings, and requires unchanged placements for unsupported remaps. If an authorized change conflicts with the protected baseline, document it and capture the newly approved baseline separately. Check source channels, reimports, subframe sync, bus routing, automation, plugin latency, links, grades and playback manually. A successful report cannot certify those or grant approval.
