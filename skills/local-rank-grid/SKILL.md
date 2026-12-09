---
name: local-rank-grid
description: >
  Track where a home buying company ranks in Google Maps across its whole service area, the way a phone in each neighborhood sees it. Lays a grid of points around the business, runs one Maps search per point through SerpApi, and reports the rank at every point, ARP, ATRP and share of local voice for the business and for every competitor on the map, a color heatmap, and what moved since the last scan. Prints the cost before any search, never spends past it, caches answers so re-runs are free, and saves each scan so the next one compares. Its rivals command compares the business with the three above it on about thirty checks. Trigger for: map pack rank tracking, geogrid, local rank heatmap, who ranks for we buy houses in my city, share of local voice, did my Google Maps ranking move, compare map rankings with competitors, who is above me on the map.
---

# Local rank grid

One search from your own phone tells you almost nothing about the map pack:
Google ranks local results by distance from the searcher, so a business can sit
first next to its office and nowhere five miles away. A rank grid searches from
every point of a grid laid over the service area and shows the rank at each
one, the way a homeowner in each neighborhood would see it.

It reads Google Maps results through SerpApi's API (never by scraping Google)
and touches nothing else. A scan costs one search per point per keyword, prints
that cost first, and runs only with `--commit`.

Use it when someone says "where do I rank in the map pack", "run a geogrid",
"who owns the map for we buy houses in my city", "did my map ranking move", or
"show me a rank heatmap".

The fixes it points to (categories, reviews, the profile, the site) live in the
sibling skill `local-seo-engine`.

## What you need

- Python 3.10 or newer with `requests` (`pip install requests`). Pillow is
  optional (`pip install pillow`) and only adds a PNG heatmap; an SVG heatmap
  is always written.
- `SERPAPI_KEY` for scans: about $0.01 a search (set `SERPAPI_USD` to your
  plan's price). A 7 by 7 grid is 49 searches, about $0.49 a keyword.
  serpapi.com.
- A business profile: copy `data/example_profile.json` to your own file. The
  grid reads `business` (name, phone, site, place_id or cid, lat and lng) and
  `service_area.center`. `--example` runs on the invented "Example Home Buyers".

The business is matched in the results by the strongest key the profile gives:
the Google place id (best), then the phone, then the website. With only a name
the match is weak, and the CLI says so.

Keys come from environment variables, or from a `.env` in the folder you run
from (values are never printed).

Replace `SKILL_DIR` below with this skill's folder (for example
`~/.claude/skills/local-rank-grid`). Scans are saved under
`~/SiftStack/inbound/rank_grid/<keyword>/` unless you pass `--out` (or set
`INBOUND_OUT`), and SerpApi answers are cached in `~/SiftStack/cache/serpapi`
(`INBOUND_CACHE`). Keep the same `--out` from scan to scan, because each scan is
compared with the last one saved there.

## Run it

```bash
# What the profile allows, and whether Pillow is installed. Free.
python SKILL_DIR/scripts/rank_grid.py doctor --profile me.json

# The grid and its cost, without searching. Free.
python SKILL_DIR/scripts/rank_grid.py plan --profile me.json --keyword "we buy houses"

# Run it: one keyword or several, 7 by 7 points a mile apart (the default).
python SKILL_DIR/scripts/rank_grid.py scan --profile me.json \
    --keyword "we buy houses" --keyword "sell my house fast" --commit

# A circle of points within 5 miles, half a mile apart, at a tighter zoom.
python SKILL_DIR/scripts/rank_grid.py scan --profile me.json --keyword "cash home buyers" \
    --shape circle --radius 5 --spacing 0.5 --commit

# Read a saved scan again, compare scans, or list a keyword's history. Free.
python SKILL_DIR/scripts/rank_grid.py report --file ~/SiftStack/inbound/rank_grid/we-buy-houses/scan_20261204-150000.json
python SKILL_DIR/scripts/rank_grid.py compare --keyword "we buy houses"
python SKILL_DIR/scripts/rank_grid.py history --keyword "we buy houses"
```

Grid settings: `--size` (points a side, made odd so the center is the business),
`--spacing` (miles between points), `--shape square|circle`, `--radius` (miles,
for a circle), `--zoom` (default picked from the spacing: 13 for a one-mile
grid), `--depth` (results read a point; past 20 a full first page costs a
second search). `--max-searches` caps a run below its quote.

## What a scan gives you

- **The rank at every point**, as a heatmap: green 1 to 3 (the map pack),
  amber 4 to 10, red 11 to 20, gray "20+" where the business does not show,
  pale where a point was not scanned.
- **ARP**, the average rank where the business shows up at all. It flatters a
  business that ranks well only near its office.
- **ATRP**, the average over every point, a miss counted as 21. The honest
  number.
- **SoLV**, share of local voice: the share of points where the business is in
  the top three.
- **Competitors:** every place seen on the grid with its own SoLV, ATRP and
  review count, best first. That is who owns the map, and where.
- **What moved** since the last saved scan of the same keyword: SoLV up or
  down, ATRP improved or slipped by half a rank or more, points where the
  business appears.

A scan that hits its cap stops cleanly and reports the points it never reached;
it never guesses them.

How to read and act on it: `references/metrics.md`. Choosing the grid, the
keywords and the cadence: `references/grid-design.md`.

## Who is above you on the map (rivals)

`rivals` is the map gap: the three businesses ranked above you for your money
searches, compared with you on about thirty checks (the listing, reviews, the
website, links and directories, AI answers), and an action plan that copies only
what all three do.

```bash
# What a run would search and cost. Free.
python SKILL_DIR/scripts/rank_grid.py rivals --profile me.json --keyword "we buy houses"

# Run it, or compare with up to three businesses you name instead.
python SKILL_DIR/scripts/rank_grid.py rivals --profile me.json --keyword "we buy houses" --commit
python SKILL_DIR/scripts/rank_grid.py rivals --profile me.json --rivals "A Buyer, b-buyer.example" --commit
```

- **Keys.** `SERPAPI_KEY`: about 13 searches a run (the map, the listings, one
  review read each, the plain results and Google's AI Mode). `DATAFORSEO_LOGIN`
  and `DATAFORSEO_PASSWORD` are optional: with them the map and the listings
  move to DataForSEO (about $0.27 a run, capped by `--max-usd`, default 0.50)
  and links, name searches and directories are measured; without them those
  checks read "no data". `OPENROUTER_API_KEY` adds a model's answers beside
  Google's AI Mode (two answers, about $0.04; `--ai-model` or
  `INBOUND_AIVIS_MODEL` picks the model, the same setting the local SEO engine
  reads).
- **Settings.** `--keyword` (repeat, up to five; default the profile's
  `keywords.core`), `--max-searches` (SerpApi cap, default 16), `--refresh`
  (search again on a day that already has a run), `--no-ai`,
  `--no-directories`, `--no-nearby`. Nearby places come from
  `service_area.places` in the profile (each a `name`, `lat` and `lng`); with
  none, four points around your pin are searched when they fit under the cap.
- **Files.** Each run lands in `<out>/map_gap/<date>/`: `map_gap.html` (four
  tabs, Overview, Compare, Action plan and Map, that work offline),
  `checks.csv`, `actions.csv` and `map_gap.json`. The next run compares with the
  last one there: who joined or left the top three, your place, and which steps
  are done.
- **The rules.** A gap only when all three have something you don't (a number
  more than 5% behind their lowest); two of three is "worth a look"; a rival's
  rule-breaking (words added to its name, a category Google does not have) is
  listed under "Don't copy". A difference is not a cause: nobody outside
  Google knows how Maps ranks, and nothing here promises a position. When your
  listing is not in the first 20 places for any search, the three are the top
  three and every check reads "what you need".
- **Websites** are read politely (robots obeyed, up to 12 pages each, a pause
  between pages), plus a free mobile speed test.

## Guardrails

- **It spends only with `--commit`,** never past the quote, and a repeated
  search inside the cache window is free.
- **SerpApi's API only.** Never scrape Google Maps or drive a browser at it;
  Google's terms bar automated access.
- **Compare like with like.** Keep the keyword, grid, spacing and zoom the same
  across a series, or the changes mean nothing.
- **The center is the verified address.** A hidden-address business still
  ranks from where it verified, so center the grid there (the profile's
  business lat and lng).

## When something looks wrong

- **The business shows nowhere, but you see it on your phone.** Your phone is
  near the office and signed in. Check the match key: add `business.place_id`
  (from the Google Maps share link or SerpApi's place lookup) so the grid knows
  which result is you.
- **"the profile needs business.lat and business.lng".** Set the map point of
  the verified address (or `service_area.center`).
- **Every point reads 20+.** The keyword may have little local intent, or the
  profile is not in Maps for that search at all. Try the core phrase people
  use, with and without the city.
- **No PNG.** Pillow is not installed; the SVG beside the scan is the same
  picture.
- **401 or "invalid key".** `SERPAPI_KEY` is wrong or not exported in this
  shell.

## More

The same engine runs SiftStack's inbound team in Slack:
https://github.com/DataSift-Ty-Personal/SiftStack/blob/main/docs/inbound-team.md
and the local SEO playbook,
https://github.com/DataSift-Ty-Personal/SiftStack/blob/main/docs/inbound/local-seo-playbook.md
