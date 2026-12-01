# The County List Playbook in SiftStack

The County List Playbook (learn.datasift.ai/county-list-playbook) answers two questions for every U.S. county:

1. **Which lists to market, in what order.** The Doors per Deal ladder: each list's homes against the investor deals it produced, rung by rung, so each pull reaches deals the earlier ones missed.
2. **Where the county's own records publish first.** The first-to-market sources: the offices, links, phones and records-request addresses for foreclosures, probate, tax sales, tax delinquency, evictions, code violations, condemnations and liens, 30 to 90 days before any of it shows up in paid data.

SiftStack carries a full copy of that data, so it works the day you clone the folder, with no key and no internet.

## What ships in the folder

`data/county_playbook/` holds the page's whole data set, gzipped (about 8 MB):

| File | What it holds |
| --- | --- |
| `index.json.gz` | every county's name and state; each state's foreclosure process, tax sale type, records law and statewide notice site; the record types and their marketing windows |
| `county/<st>.json.gz` | each list scored on its own, top ZIPs, price bands, homes flagged by an obituary, and which record types provider data carries in each county |
| `capture/<st>.json.gz` | the Doors per Deal ladder (the Work Order the page shows) |
| `ftm/<st>.json.gz` | the first-to-market sources, each marked verified (a live page confirmed it) or verify locally (researched, not confirmed) |
| `manifest.json` | when the copy was taken, a hash for every file, the coverage counts and the known caveats |

The copy taken 2026-12-01 covers all 3,144 counties in 51 states (the 50 states and DC): 2,478 counties with a ladder (the thinnest have too few investor deals to rank) and 32,766 first-to-market sources (16,932 verified, 15,834 verify locally).

`python src/county_playbook.py verify` proves the copy is whole: every file matches its hash, and every county is in all three families.

## Where a number comes from

Every reader in SiftStack (the county save, the live Doors per Deal ladder, the ladder check, the agency and Top 1,000 pools) reads through `src/county_playbook.py`, in this order:

1. The local cache, when it was checked in the last 24 hours (`COUNTY_PLAYBOOK_MAX_AGE_HOURS`).
2. The live page. An unchanged file costs no download. A file that lost counties compared with the saved copy is refused and never cached, so a broken publish cannot wipe a county out.
3. The local cache at any age, then the copy in `data/county_playbook/`.

Every saved file says which one it used: "learn.datasift.ai, checked 2026-12-01" or "the copy saved in SiftStack on 2026-12-01". `COUNTY_PLAYBOOK_OFFLINE=1` skips the live read.

## The onboarding save

When someone starts (the onboarding handoff lists their counties), save each county before any chain runs. It is the account setup chain's step 2.

```
python src/county_playbook.py save --county "Knox, TN"
python src/county_playbook.py check --county "Knox, TN"
```

A county can be named as `Knox, TN`, `Knox County, Tennessee`, `knox tn` or its FIPS code `47093`. A name several states share (Washington, Jefferson) needs the state.

The save writes four files to `output/county_playbook/<fips>-<County>-<ST>/`:

| File | What it holds |
| --- | --- |
| `playbook.md` | the page's cards in words: investor deals and doors, the work order, obituary supply, the first-to-market sources, top ZIPs, price bands |
| `ftm_sources.csv` | the source sheet the first-to-market chain works from: record type, priority, office, link, phone, records request, access, cadence, cost, intake path, verified, link check, research status and notes |
| `ftm_research.md` | the research list for the county |
| `playbook.json` | everything the playbook holds for the county, raw, with where each part came from |

The check opens each source link once (a single page request to each county site; nothing is sent or changed) and writes what answered into the sheet: answers, behind a login, refused (open it in a browser), not found, or did not answer.

Saving again refreshes the numbers and keeps whatever research is already in the sheet.

## The first-to-market research

About half the playbook's sources were researched but never confirmed on a live page, often because the county portal needs a login or runs in an app. The save turns that into a research list, in this order:

1. **How records reach the public here:** judicial or nonjudicial foreclosure, the tax sale type, the records law and its response time, the statewide notice site.
2. **What no provider sells in the county:** the record types where pulling from the county is the only way in.
3. **Confirm first:** the Priority A and B sources marked verify locally that have a link.
4. **Find a way in:** the Priority A and B sources with no link (search the office's site and the state portal, or send the records request).
5. **Spot-check** the confirmed Priority A sources (links move).
6. **Record types with no source yet** in this county.
7. **Priority C**, once the first sources are coming in.

The first-to-market chain's step 1 works this list with the `first-market-county-data` skill and writes each answer into the sheet: `research_status` (confirmed, dead, records request sent), `intake_path` (notice_site, photos, pdf, csv, records_request), `cost` and `research_notes`. A link that opens is not a confirmed source. A source is confirmed when someone has read a recent record from it, because a portal can keep serving an old file.

Across the country the work this leaves is concrete: 6,688 of the 19,473 Priority A sources are still verify locally, 2,404 Priority A sources have no link yet, and 2,851 of the 3,144 counties have at least one Priority A source to confirm. Most of the unconfirmed Priority A rows are city tax-delinquency offices (3,919), then tax sales (813), probate (688), foreclosure (643) and liens (624). Each person's onboarding research closes the gaps in their own counties.

## Keeping the copy current

- **Users:** nothing to do. Reads prefer the live page, so a new publish shows up within a day. Pulling the latest SiftStack (`git pull`) brings a newer saved copy when one ships.
- **Maintainers:** after the playbook page publishes new data, rewrite the copy and commit it:

  ```
  python src/county_playbook.py refresh --baseline
  python src/county_playbook.py verify
  ```

  The rewrite refuses a state file that lost counties (exit code 2, the old file kept). The gzip is deterministic, so an unchanged file rewrites to the same bytes and only real changes show in the diff.
- `python src/county_playbook.py refresh` fills the local cache from the live page without touching the saved copy. `python src/county_playbook.py status` shows the copy's date and what is cached.

## Settings

| Setting | Default | What it does |
| --- | --- | --- |
| `COUNTY_PLAYBOOK_OFFLINE` | off | `1` never reads the live page |
| `COUNTY_PLAYBOOK_MAX_AGE_HOURS` | 24 | how long a cached file is used before the live page is asked again |
| `COUNTY_PLAYBOOK_CACHE` | `output/cache/county_playbook` (on the team's Fly app, `/data/county_playbook/cache`) | the local cache |
| `COUNTY_PLAYBOOK_OUT` | `output/county_playbook` (on Fly, `/data/county_playbook`) | where the county save writes |
| `COUNTY_PLAYBOOK_BASELINE` | `data/county_playbook` | the saved copy (tests point it elsewhere) |

## Known caveats

- The county list file (`county/`) reads its newest month as zero in every county that carries a monthly trend, because deeds reach the data four to eight weeks after a closing. `src/shard_guard.py` drops that month at read time, and the county save says which window it used for ZIPs and price bands. The ladder (`capture/`) was built later and does not have the gap.
- The page's Last-Modified header is its deploy time, not the data's build date. The ladder carries its own build date per county, and each file its measured window.
- A ladder count is published, not live. `python src/dpd_live.py --fips <fips> --table` keeps the ladder current from your own Open API key (live doors and market speed; deals measured forward from monthly member saves).
