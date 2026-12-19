# Independent screening

Use this for first looks at production batches. For direct critique, revision of a known cut or an already exchanged opinion, answer the request and state any prior knowledge. Never backdate an independent judgment. The assistant handles the records using existing materials. The director watches and speaks in the existing conversation.

## Hold the observation

Use [Viewing notes](viewing.md) on the actual sources first. Distinguish the locked requirement from the director's reaction to these particular takes. Record your own observations, useful fragments and uncertainties before reading that reaction. Keep every original in production order, including a failed or unreviewable take. A technical readiness notice may precede viewing. Do not give away a favored take, defect, trim or conclusion.

Use an authorized private working directory outside repositories, shared folders and any served page. Keep review inputs out of visible messages, command arguments, filenames and logs. If the host displays tool inputs to the director, use an approved private channel for the draft or leave it unsealed and disclose that limit. Never claim a private record without a receipt. The local files use owner-only permissions. They are readable by their owner. This workflow separates presentations and detects changes against retained receipts. It has no encryption, identity verification or playback sensor.

From the skill directory use Python 3.9+ and the standard library. All three inputs below are prepared privately by the assistant. Use one new directory per batch. The following invented observations illustrate the format.

```json
{"project":"room","takes":[
 {"source":"blue-r2","frames":96,"fps":24,
  "picture":[[10,55],[68,72]],"audio":[[0,24]],"risk":[68,72],
  "notes":[
   {"kind":"pick","track":"picture","src":[10,55],"why":"The pause reads."},
   {"kind":"pick","track":"audio","src":[2,10],"why":"Clean pour."},
   {"kind":"fault","track":"picture","src":[68,72],"check":"joints","why":"Third hand in open view."},
   {"kind":"question","track":"picture","src":[68,72],"check":"axis","why":"Did the turn motivate the crossing?"}]},
 {"source":"grey-r1","frames":96,"fps":24,
  "picture":[[0,1],[10,11]],"audio":[],
  "notes":[{"kind":"pick","track":"picture","src":[0,11],"why":"Possible alternative entrance."}]}
]}
```

- Match the existing project and unique, version-specific sources. All intervals are half-open native source frames. Each picture run means **every frame** in it was seen. One sample at 10 covers [10,11). Audio runs mean actual listening over that source time. Missing sound access gets an empty list. Preserve unassessed sources with empty notes. With no observations, hand off originals only.
- Use `fault` for a verified technical failure and `observed` for direct observations. Both need full coverage of the stated span. Use `question` for uncertainty or director judgment. A `pick` needs some coverage and stays provisional over missing evidence or an overlapping problem. A recommendation never constitutes approval or verified edit handles. Recheck the actual join before transferring to [selects](selects.md).
- For a risky action add its critical window as `risk`. Check `axis`, `face`, `torso`, `joints`, `balance`, `causality`, `liquid`, `surroundings` on picture and `offscreen` on audio where applicable. Missing evidence remains listed by dimension. Distinguish irrelevant checks in discussion. For multiple critical processes use separate windows in the existing [review checks](selects.md#critical-review-windows). No script recognizes anatomy or authorizes generation.

```sh
python3 -B scripts/screening.py seal "$BATCH" < "$PRIVATE/first-input.json"
```

Keep the returned `receipt` independently in the existing private record. The first file cannot be replaced by another seal. A correction or new source version gets a new batch linked from the existing notes.

## Present originals and wait

Use the actual ordered source IDs from the coordinator's current inventory. Do not sort, select or derive this input from the review.

```json
["blue-r2","grey-r1"]
```

```sh
python3 -B scripts/screening.py slate "$BATCH" "$RECEIPT" < "$PRIVATE/originals.json"
```

The command checks the original order and version IDs against the seal. Pair the returned neutral labels T01, T02, … by position with those same untrimmed originals in the existing player or conversation. Keep the viewing token private. Show no editorial notes, stars, color coding, selected thumbnails or highlights. The coordinator needs only the original links in order and neutral labels. Do not serve the private folder. Stop here until viewing is confirmed. If only some have been watched, keep this batch closed.

## Exchange in conversation

After the director confirms viewing, preserve their actual words or a faithful short account. They can explicitly invite your opinion first after viewing. Never supply an invented preference or use playback duration as consent. Insert the actual `viewing` token and watched labels.

```json
{"viewing":"replace-with-viewing-token","watched":["T01","T02"],"director":"I prefer the second entrance."}
```

```sh
python3 -B scripts/screening.py exchange "$BATCH" "$RECEIPT" < "$PRIVATE/response-input.json"
```

Exchange records the director's response separately before revealing the assessment. Keep the returned `exchange_sha256` for later comparison. To read the same result again use `python3 -B scripts/screening.py reopen "$BATCH" "$EXCHANGE_SHA256"`. A missing record, altered receipt or repeated write stops the operation. Recover from the original private record. Do not overwrite a prior opinion.

Discuss agreement and disagreement around the actual moments. Separate confirmed defects, useful fragments and unresolved judgments. A fault and a good interval can coexist. No automatic reshoot follows. Continue to the [actual cut comparison](closeout.md) when the film closes.
