# Visual Distress: the DataSift API contract

Published by DataSift on November 17 and 20, 2026 (developers.datasift.ai,
guides/properties, section "Visual Distress score", and the changelog). Every
line below was checked against a live production account on November 30, 2026.
All calls send `Authorization: Api-Key <REISIFT_API_KEY>` to
`https://apiv2.reisift.io`.

## The routes

| Method | Path | What it does |
|---|---|---|
| POST | `/api/internal/property/visual-distress/` | Quote a run (free) or start one (charged) |
| GET | `/api/internal/property/{uuid}/visual-distress-results/` | The full model result for one record this account scored |
| POST | `/api/internal/property/` with header `x-http-method-override: GET` | The records search: filter and sort on the score |
| GET | `/api/internal/activity/?type=visual_distress` | Each run as an activity, with how it came out |

## Quote and run

The body is the bulk selection shape every bulk action uses:

```json
{"query": {"must": {"properties": ["<record uuid>", "..."]}},
 "expected_count": 978,
 "tags": ["Visual Distress Nov 2026"]}
```

- `estimate: true` returns `{cost, number_of_records, cost_per_record, balance,
  estimated_seconds}`. Nothing is charged and no activity is created. The skill
  sends `estimate` and `dry_run` together on every quote, so a quote stays free
  even if one of the two were ever ignored.
- `dry_run: true` alone returns `{count, dry_run}`.
- Without either, the run is charged and queued. `expected_count` makes DataSift
  refuse the run (409 `expected_count_mismatch`, nothing charged) if the selection
  is not exactly that size.
- `tags` are added to each record the model scored. A record it did not score is
  not tagged.
- An empty `query` is the whole account and needs `select_all: true`. The skill
  never sends one: it always sends the record ids it quoted.

Refusals: 409 `duplicate_task` (the same run is already going), 409
`no_records_found`, 400 `too_many_items` (more than one job takes), 400
`select_all_required`, 400 `unknown_body_keys` or `unknown_selector_keys`.

## The activity

```json
{"uuid": "...", "type": "visual_distress", "status": "complete", "total": 113,
 "processed": 113, "created": "2026-11-24T15:43:37Z",
 "meta": {"total_properties": 113, "properties_scored": 104, "no_results": 8,
          "wrong_property_type": 1, "final_cost": 0.0},
 "attrs": {"tags": ["..."], "unit_price": "0.00", "charged_count": 113}}
```

The run response carries no activity id, so the skill finds its own job by start
time and size. The feed is not sorted by date.

## The score on the record

`visual_distress_score` is on the full record and on every records search row.
The search filters on it and on the analysis date:

```json
{"limit": 250, "offset": 0, "ordering": "-visual_distress_score",
 "query": {"must": {"visual_distress_score": [70, 100],
                    "last_visual_distress_date": ["2025-11-30", "2026-12-01"]}}}
```

Both filters were proven by count against a control. A filter key the search
does not know is dropped without a word (and with nothing else in `must` the
search then refuses "Filter can't be empty"), so always check a new filter by
count.

## The full result

```json
{"score": 100, "score_version": "20260921", "pano_id": "...",
 "photo_date": "2024-05-01", "analysed_at": "2026-11-30T16:28:17Z",
 "result": {"visual_distress_score": 100, "status": "scored",
            "photo_quality_score": 100, "house_visible_score": 100,
            "overall_bad_score": 99, "abandoned_score": 96, "bad_roof_score": 22,
            "bad_exterior_score": 93, "damaged_windows_score": 63,
            "overgrown_score": 77, "cluttered_yard_score": 90,
            "bad_driveways_walkways_score": 96, "aged_outdated_score": 99,
            "distress_explanation": "...", "pano_date": "2024-05",
            "year_built": 1947, "property_type_group": "single_family_residence"}}
```

The guide's example shows the parts inside a `characteristics` object. The live
payload carries them flat in `result`. A month-only photo date comes back as the
first of the month. The exact photo opens at
`https://www.google.com/maps/@?api=1&map_action=pano&pano=<pano_id>`.

## Traps, each one measured

1. **Every record a run takes is charged.** Two runs of 24 and 113 records each
   reported `charged_count` equal to the whole run, including the records with no
   Street View photo (`no_results`) and the ones that were not a house
   (`wrong_property_type`). Filter to single family before you pay
   (`any_structure_type: ["Single Family Residential"]`).
2. **The analysis date is a filter only.** `last_visual_distress_date` is on
   neither the record nor the search row. You learn when a record was analysed by
   filtering on a date window, which is also how a re-run skips what was done.
3. **Full results exist only for runs after DataSift began keeping them.** Forty
   of forty records scored on November 18 and 24, 2026 answered 404 ("No Visual
   Distress result for this record"); a record scored on November 30 answered 200.
4. **`any_lists` and `any_tags` take ids, not titles** ("Must be a valid UUID").
   Look titles up first. Tag titles are case sensitive.
5. **`ordering` belongs in the body.** In the query string it sorts, but the
   body's filter is then dropped without a word.
6. **The quoted time is a ceiling.** A one-record run quoted 420 seconds and
   finished in under one minute.
7. **The scale moves with the model.** The same model family scored houses through
   another gateway two months earlier; on 63 houses scored both ways the scores
   correlated at 0.93, but single houses moved by as much as 35 points. Re-score
   when `score_version` changes before trusting an old cutoff.
