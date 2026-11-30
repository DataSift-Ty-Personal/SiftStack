---
name: visual-distress
description: >
  Driving for dollars without the driving, on your own DataSift Open API key. Scores how run down each house looks from the street with DataSift's Visual Distress model: it reads the Google Street View photo and returns 0 to 100, plus nine parts (roof, siding, windows, overgrown, cluttered yard, looks abandoned and more), two photo checks and the photo date. Works on the records you pick by list, tag or saved preset, quotes every run for free, never pays twice for a house, and starts a run only on the exact count you approve. Then ranks the results in a workbook with Street View links and routes the worst-looking houses into your call, text and mail lanes. Trigger for: visual distress, driving for dollars, D4D, score my list by condition, which houses look rough, distressed-looking houses, Street View condition, or rank my list by how bad the house looks.
---

# Visual Distress

Driving for dollars means driving the streets and writing down the houses that
look rough: the sagging roof, the overgrown yard, the boarded window. DataSift
now does that from the Google Street View photo. Its Visual Distress model gives
every house a score from 0 to 100. Higher means the house looks more run down.

This skill runs the whole process on your own DataSift Open API key: pick the
records, get a free quote, score them, read the scores back, and put the
worst-looking houses to work.

Use it when someone says "score my list by condition", "which of these houses
look rough", "run visual distress on my foreclosures", or "build me a driving
for dollars list".

Do not use it to judge a house you will make an offer on. It reads one photo
from the street. A walkthrough decides the repair number.

## Before you start

- Put your DataSift Open API key in `.env` as `REISIFT_API_KEY`. An account
  admin makes the key in DataSift under Settings, Integrations, Open API.
- Python 3.9 or newer. Nothing to install. With `openpyxl` installed you also get
  an Excel workbook; without it you get the same table as a CSV.
- The script is `scripts/visual_distress_api.py`. Every command below runs it.
  Output lands in `~/SiftStack/visual_distress_api/` (set `VISUAL_DISTRESS_OUT`
  to move it).

Scoring costs money on most accounts. DataSift charges each record a run takes.
The quote tells you the price before anything is charged. Reading scores,
quoting and reporting are always free.

## The recipe

### 1. See where you stand (free)

```
python scripts/visual_distress_api.py status
```

It shows how many records already have a score, how they split into bands, the
last few runs, and the price per record right now.

### 2. Pick what to score

This is the step that decides whether the money is well spent. Read
`references/playbook.md` before your first run. In short:

- Score the records you already work first: your hottest lists, foreclosures,
  probates, vacant and absentee owners, tired landlords.
- Building a list from scratch? Pull older single-family houses with long
  ownership into your account first (a quoted SiftMap pull), then score them.
- Skip what you would never market: condos, apartments, new builds, houses
  listed for sale, houses that just sold.

Pick records with `--list`, `--tag` (both can repeat), `--preset`, `--uuids`,
`--file` (a CSV of record ids or record links) or `--all`. It takes single-family
houses only unless you add `--any-type`, and it never sends a record DataSift
analysed in the last year (`--fresh-days 365`).

### 3. Get the quote (free)

```
python scripts/visual_distress_api.py quote --list "Vacant"
```

It says how many records it would score, how many are already scored, the cost,
and how long it may take. Nothing is charged and no job is started.

### 4. Run it

```
python scripts/visual_distress_api.py run --list "Vacant" --commit --approve 412
```

`--approve` must be the exact count the quote showed. If the quote is above
$0.00, add `--max-usd` with the most you will spend. Each job carries the count,
so DataSift itself refuses a run if the list changed. The run waits for its jobs
and says how many were scored, how many had no Street View photo, and how many
were not a house. Add `--add-tag "Visual Distress Nov 2026"` to tag what it
scored. The quote's time is a ceiling: a one-record run quoted seven minutes and
finished in under one.

### 5. Read the scores back (free)

```
python scripts/visual_distress_api.py collect --list "Vacant" --full 200
python scripts/visual_distress_api.py report --list "Vacant"
```

`collect` reads every score in the list, highest first, and the full result for
the top 200: the parts that drove the score, the photo checks, the photo date
and the exact Street View photo. `report` writes the ranked CSV and workbook.
For one house: `record --address "123 Example St"`.

### 6. Put it to work

The score sits on the record, so DataSift presets can filter on it like any
other range. The playbook has the presets to build and what to do with each
band. The short version:

- 80 and up (looks visibly distressed): call and text first.
- 60 to 79 (worn): mail and text, and call when there is another reason to sell.
- Under 60: leave the order your other signals give.

### 7. Keep it fresh

Score new arrivals weekly or monthly, in batches of 20 or more. Score a list
again after a year, or when DataSift changes the model (`score_version` in the
full result). The tool never pays twice for a house inside `--fresh-days`.

## Reading a score

- **Bands** are a starting point: Visibly distressed 80 and up, Worn 60 to 79,
  Some wear 40 to 59, Kept up under 40. Every report prints where your own records
  fall (the score at the middle, the top quarter and the top tenth), so you can
  set your own line.
- **The parts** say why: roof, siding and paint, windows, overgrown, cluttered
  yard, looks abandoned, dated, driveway and walks, and looks rough overall. The
  report lists the parts at 70 or more.
- **Check by eye** when the report says "poor photo" or "house hard to see": the
  photo could not judge the house. Open the Street View link.
- **Photo date** is when Google took the photo. A photo from 2016 shows the house
  as it was in 2016.
- **No full result** (a 404) means DataSift holds no full result for that record
  on your account, usually because it was scored before DataSift began keeping
  full results in late November 2026. It never means the house is in good shape.

## Rules

1. Quote first. Approve the exact count. Set `--max-usd` whenever the quote is
   above $0.00.
2. Every record a run takes is charged, including houses with no Street View photo
   and records that are not a house. That is why the default is single family and
   why a record analysed in the last year is never sent again.
3. A score is a condition signal, not a reason to sell. Work it beside the
   reasons: vacancy, long ownership, an estate, taxes owed, a landlord who is done.
4. Never mention the condition of a house in a text, call or letter. The seller
   should feel found, not judged. The score decides the order you work, never the
   words you say.
5. Batch your runs. DataSift asks for 20 or more records a job, about 1,000 at
   most. The tool splits big runs into even jobs.

## Troubleshooting

- **"refused: the quote counts N records and --approve says M"**: the list
  changed since the quote. Quote again and approve the new count.
- **409 duplicate_task**: another run is still going. The tool waits and tries
  again.
- **The run started but `watch` cannot find the job**: DataSift's activity feed
  lists the job a few seconds after it starts. Run `watch` again.
- **A list or tag "not found"**: tag titles match exactly (an account can hold
  both "Foreclosure" and "foreclosure"); list titles ignore case.
- **Lots of "no Street View"**: rural roads and new streets often have no photo.
  Those records are charged too; leave rural lists out or score them last.

## Files

- `scripts/visual_distress_api.py`: the whole workflow, standard library only.
- `references/playbook.md`: who to score, the presets to build, what to do with
  each band, and how to measure it.
- `references/api-contract.md`: the DataSift routes, request bodies, errors and
  traps, verified live on November 30, 2026.
