# Visual Distress: driving for dollars without the driving

DataSift scores how run down a house looks from the street. Its Visual Distress
model reads the property's Google Street View photo and returns a score from 0
to 100 (higher looks more run down), nine parts (looks rough overall, looks
abandoned, roof, siding and paint, windows, overgrown, cluttered yard, driveway
and walks, dated), two photo checks and the photo date. The score lands on the
record, where the records list and saved presets filter on it like any other
range.

SiftStack runs the whole process on your own DataSift Open API key: choose the
records, quote the run for free, score them, read the scores back, and put the
worst-looking houses to work. It never logs in, and it charges nothing without
`--commit` and the exact count you approve.

## Before you start

- `REISIFT_API_KEY` in `.env` (DataSift: Settings, Integrations, Open API).
- Python 3.9 or newer. `openpyxl` (in `requirements.txt`) adds the workbook.
- Scoring is charged per record on most accounts. The quote says the price first.
  Reading scores, quoting and reports are free.

## The recipe

```bash
python src/visual_distress_api.py status                                  # free: scored so far, bands, runs, price now
python src/visual_distress_api.py quote  --list "Vacant"                   # free: records, cost, time
python src/visual_distress_api.py run    --list "Vacant" --commit --approve 412
python src/visual_distress_api.py collect --list "Vacant" --full 200       # free: scores, full results for the top 200
python src/visual_distress_api.py report  --list "Vacant"                  # free: ranked CSV and workbook
python src/visual_distress_api.py record  --address "123 Example St"       # free: one house
```

1. **Choose what to score.** `--list` and `--tag` (each can repeat), `--preset`,
   `--uuids`, `--file` (a CSV of record ids or record links), or `--all`. Single
   family only unless you add `--any-type`. Anything DataSift analysed in the last
   365 days is left out (`--fresh-days`), scored or not, so nothing is paid for
   twice. The playbook in `skills/visual-distress/references/playbook.md` says
   which lists to score first and which never to score.
2. **Quote it.** The quote sends `estimate` and `dry_run` together: nothing is
   charged and no job starts.
3. **Run it.** `--approve` must be the exact count the quote showed, and
   `--max-usd` is required whenever the quote is above $0.00. Runs go in even jobs
   of up to 1,000 records, each carrying `expected_count`, so DataSift itself
   refuses a job whose selection changed. The run waits for each job and says how
   many were scored, had no Street View photo, or were not a house.
   `--add-tag "<title>"` tags what it scored; `--no-wait` queues the jobs and
   `watch` follows them later.
4. **Read it back.** `collect` reads every score highest first (search rows, no
   per-record reads) and the full result for the top N. `report` writes the ranked
   CSV and workbook: score, band, photo checks, photo date and age, the parts that
   drove the score, the model's explanation, the DataSift record link and the exact
   Street View photo. The report prints your own records' score at the middle, the
   top quarter and the top tenth.
5. **Put it to work.** Build presets on the score (it is a native filter):
   copy your lane presets and add Visual Distress 80 to 100 for calling first, 60
   to 79 for mail and text.

Output goes to `output/visual_distress_api/` (`VISUAL_DISTRESS_OUT` moves it):
`ledger.json` (every job, written before the charge is asked for),
`results.json` (full results, cached 30 days unless the score moves),
`scores.json`, `last_quote.json` and the reports.

## Four ways to run it

| Where | How | Spends |
|---|---|---|
| Command line | `src/visual_distress_api.py` (above) | Only `run --commit --approve N` |
| Claude Code or Cowork | The `visual-distress` skill: `/plugin install visual-distress@siftstack` | Same engine, same gates |
| Slack | Ask Atlas: "score the Vacant list with visual distress", or "what's the visual distress on 123 Example St" | Quotes first; runs only on an approved count, on a box that is live for it |
| Autopilot | Stage `visual_distress_refresh` (kind `visualdistress`, weekly) on the Top 1,000 and first-to-market lanes | Checks each quote against the stage, autopilot and brain day caps; ships in plan mode |

The D4D call list builds its cohort from your own scores too:

```bash
python src/d4d_call_list.py --phase cohort --source api --min-score 60 --top 3000
```

Every row is already a record, so its pull phase has nothing to fetch; skip
trace, phone scoring, write-back and the dialer exports run as before.

## Reading a score

| Band | Score | What to do |
|---|---|---|
| Visibly distressed | 80 and up | Call and text first; check the photo before the first touch |
| Worn | 60 to 79 | Mail and text; call when there is another reason to sell |
| Some wear | 40 to 59 | Keep the order your other signals give |
| Kept up | under 40 | Lower in the order unless a strong reason says otherwise |

- **"poor photo" or "house hard to see"** (photo quality or house visible under
  50): the photo could not judge the house. Open the Street View link.
- **An old photo** (five years or more) shows the house as it was then.
- **No full result** (404): DataSift holds none for that record on this account,
  usually because it was scored before DataSift began keeping full results in late
  November 2026. Never read it as a clean house.

## Rules

1. Quote first, approve the exact count, cap the spend.
2. Every record a run takes is charged, including houses with no Street View photo
   and records that are not a house. Hence single family by default and the
   365-day window.
3. A score is condition, not motivation. Work it beside the reasons to sell.
4. Never mention a house's condition in a text, call or letter. The score decides
   the order, never the words.
5. Batch: DataSift asks for 20 or more records a job and about 1,000 at most.

## The contract, as verified live (2026-11-30)

- `POST /api/internal/property/visual-distress/` quotes (`estimate`) or charges
  and queues a run; `GET /api/internal/property/{uuid}/visual-distress-results/`
  returns the full result; each run is a `visual_distress` activity in
  `GET /api/internal/activity/` with scored, no-results and wrong-type counts.
- The records search filters `visual_distress_score` and
  `last_visual_distress_date`, proven by count against a control. The analysis
  date is on neither the record nor the search row; it is a filter only.
- `ordering` goes in the request body; in the query string it drops the filter.
- A one-record proof run quoted 420 seconds and finished in under a minute; its
  full result came back with every part flat in `result` (the guide's example
  shows a `characteristics` object).
- The same model family scored 37,284 houses through a vendor gateway two months
  earlier. On the 63 houses scored both ways the scores correlate at 0.93, half
  moved 5 points or less, and the biggest move was 35. Re-score before trusting a
  cutoff set on an older version.

The full contract is in `skills/visual-distress/references/api-contract.md` and
[docs/api/datasift.md](api/datasift.md).
