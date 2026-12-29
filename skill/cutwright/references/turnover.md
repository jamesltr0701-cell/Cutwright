# Return the director cut to production

Preserve the actual hand cut and the director’s grades, timing and mix decisions. Follow [mix handoff](mix.md) and [independent review](closeout.md) as applicable. A handoff does not authorize capture, export, submission or closeout. All outputs here contain private project data. Keep them in the project version directory.

## Confirm the cut

Use the current approved readback if available. Only with authorization to inspect this particular open project and timeline, run the read-only capture with the actual IDs. It reads the cut twice without switching timelines. It adds original paths and proxy evidence to the inspection. Missing proxy evidence stays unresolved.

~~~sh
python3 -B scripts/turnover.py capture --project-id PROJECT_ID --base-id TIMELINE_ID --out capture.json
~~~

Use existing decisions. Confirm the project, timeline, inventory and inspection digests independently against the chosen version. The most recent export, current timeline and latest file name are unreliable substitutes. Take the ledger from the current production version. Preserve the approved take IDs, resource identities, project-relative paths and original file hashes. Keep selection unknown when no decision exists.

~~~json
{"project":"demo/v1","takes":[
 {"id":"T1","gu":"GU01","path":"takes/one.mov","sha256":"ORIGINAL_HASH",
  "resource":"output-id","selected":true,"decision":"selection note"}
]}
~~~

## Assemble offline

The operator prepares decision.json from those records. Keep the original timeline UID separate from the film version. Use actual file hashes. Omit export and mix unless those records exist. Preserve every unresolved item for review.

~~~json
{"project":"demo/v1","project_id":"PROJECT_ID","base_id":"TIMELINE_ID",
 "basis":"director cut decision","base_sha256":"SNAPSHOT_DIGEST",
 "inventory_sha256":"INVENTORY_DIGEST","takes":{"path":"takes.json","sha256":"LEDGER_HASH"},
 "export":{"path":"master.mov","sha256":"MASTER_HASH","timeline_sha256":"SNAPSHOT_DIGEST",
           "basis":"verified render record"},
 "mix":{"path":"mix.json","sha256":"REPORT_HASH"}}
~~~

~~~sh
python3 -B scripts/turnover.py assemble capture.json decision.json --out usage.json
~~~

Use the new local file directly as input to Slatewright’s slate.py usage. Keep the capture, decision, original take ledger and issue list. Recheck after any change. A different cut, stale decision inventory or changed ledger stops assembly. A source that cannot be matched stays out of verified totals. Review that source separately. Unrelated originals keep their results. A master or mix issue leaves verified placements intact. REVIEW returns 1 with a partial report. HOLD returns 2. CHECKED returns 0. No result permits execution.

Count a take once per category. Selected, enabled timeline placements and disabled backups can overlap. An enabled clip may be hidden or inaudible. Inspect nested sources, title cards, speed changes, mixed audio and layering separately. Review actual images and sound before delivery. Use the mix report’s listening list and compare at matched level. Only real overlaps justify new crossfades. Preserve an aligned continuous noise floor and the director’s existing processing. A matching master requires independent export evidence. No file match establishes delivery or publication.
