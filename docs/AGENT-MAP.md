# SiftStack AI Agent Org Chart

*Every agent, what triggers it, what it touches, where a human still signs off, and the specific trap each one exists to avoid*

143 agents across 10 divisions. Generated from [`docs/agents.json`](agents.json) by `tools/agent_map.py`. Build 1.1.0, 2026-12-04.

Do not hand-edit this file. Edit `docs/agents.json` and re-run the generator.

## How to read this

Every entry carries the same five things, because the fifth is the one that matters:

- **Trigger**: what starts it.
- **Does**: the steps it actually runs.
- **Human**: where a person still has to sign off. An empty list means it runs unattended.
- **Outputs**: what comes out.
- **The trap**: the specific failure this agent exists to prevent. Most were found in production, not in review, and several of them failed silently for weeks before anyone noticed. That field is the real documentation.

## Rollout phases

- **Phase 1 - Running in production**: Live today. Proven on real deals.
- **Phase 2 - Scaling / gated**: Built and validated, held behind a human go/no-go.
- **Phase 3 - Next build**: Designed, not yet wired end to end.

## Top of the org

### Operator

`CLAUDE.md` &middot; phase 1 &middot; live

Sets the buy box, approves spend, gives the go on anything that touches a homeowner.

**Trigger.** Always on. Every gated action routes here.

**Does.**

- Defines buy box: single family, AVM $1 to $700,000
- Approves outbound sends, offer numbers, and contract gates
- Re-approves the locked material list each project cycle

**Human checkpoint.**

- Every Phase 2 gate
- Any dollar figure that reaches a seller or buyer

**Outputs.** Go / no-go decisions, Buy box parameters

> **The trap this exists to avoid.** The named company is litigation bait. Outbound identity is anchored to the assigned human, never to a business name.

### Claude Orchestrator

`CLAUDE.md` &middot; phase 1 &middot; live

The session that reads the repo, picks the right agent chain, and runs it end to end.

**Trigger.** Operator prompt, scheduled task, or an inbound webhook.

**Does.**

- Reads CLAUDE.md for domain rules and hard-won gotchas
- Selects the skill or module chain for the job
- Runs the chain, degrades gracefully on any missing credential
- Reports what it did and what it could not do

**Human checkpoint.**

- Approves any irreversible or billable action

**Outputs.** Excel workbooks, CSV uploads, PDF research packs, Slack summaries

**Touches.** Claude, Cowork, Claude Code

> **The trap this exists to avoid.** A run that succeeds with no data is worse than one that fails. Every agent must state an explicit reason when it degrades.

## Divisions

### Data Acquisition

*First to market or it is not worth pulling*

15 agents.

#### Intake Orchestrator (division lead)

`src/main.py` &middot; phase 1 &middot; live

Routes every source into one NoticeData shape, dedupes by address, stamps provenance.

**Trigger.** python src/main.py daily | historical, or the Apify daily schedule.

**Does.**

- Filters saved searches by county and notice type
- Fans out to the right importer for each source
- Deduplicates by address, keeping the most recent
- Stamps date_added (our run date) separately from date_published (the legal filing date)

**Human checkpoint.**

- Reviews the run summary before upload

**Outputs.** Sift upload CSV, Run summary stats

**Touches.** main.py, data_formatter.py, Apify

> **The trap this exists to avoid.** Date semantics split two ways. date_added is when WE added it; date_published is the legal filing date. Everything downstream that reasons about timing must anchor on date_published.

#### Scheduled FTM Runner

`src/ftm_runner.py` &middot; phase 1 &middot; live

One unattended first-to-market pull of foreclosure and probate for Knox and Blount, running in the cloud instead of on a workstation.

**Trigger.** The scheduler at 06:30 America/New_York, or python src/ftm_runner.py --commit by hand.

**Does.**

- Preflights credentials, egress, state dir and saved searches
- Rotates to a fresh proxy session id per PROCESS, counter held on the volume
- Scrapes, enriches and uploads, then persists seen_ids ONLY after the upload succeeds
- Reports a 0-notice run as EMPTY and exits non-zero

**Human checkpoint.**

- Approves the first scheduled run before --commit is added to FTM_ARGS

**Outputs.** Upload CSV, ftm_runs.jsonl history, Run summary

**Touches.** Fly.io siftstack-ftm, Playwright, Apify proxy, /data volume

> **The trap this exists to avoid.** Zero notices is a FAILURE, not a quiet day. There is deliberately no inference that a missing challenge means a cleared gate; that exact reasoning reported 13 consecutive dead runs as successful over 19 days. seen_ids is persisted only AFTER a successful upload, because an aborted run that had already written it left 204 notices flagged as handled that were never sent anywhere, and a retry would have skipped every one of them permanently.

#### Egress Proxy Resolver

`src/proxy_resolver.py` &middot; phase 1 &middot; live

Decides which IP the scrape goes out from, because the site gates on egress rather than on code.

**Trigger.** Every scraper run, before the first page load.

**Does.**

- Resolution order: SIFTSTACK_PROXY_URL, then Apify groups via token lookup, then direct
- Rewrites illegal characters in the session id and logs the substitution
- Raises NoticeAccessBlocked on a refusal so the run aborts instead of grinding

**Human checkpoint.** None. Runs unattended.

**Outputs.** A proxy URL, A sanitized sticky session id

**Touches.** Apify proxy, BUYPROXIES94952

> **The trap this exists to avoid.** Apify session ids accept only letters, digits, underscore and dot. A hyphen in the name returns 407 Proxy Authentication Required, which is indistinguishable from a rejected password, and cost a full day of debugging byte-identical credentials. Separately: the site blocks an IP by VOLUME, around 204 notices per session, so the backfill runs one process per saved-search-month rather than one long job.

#### FTM Scheduler

`src/ftm_schedule.py` &middot; phase 1 &middot; live

The long-lived process that decides when the pull fires, business-local.

**Trigger.** Container CMD. Runs continuously.

**Does.**

- Computes the next fire time in the business timezone
- Launches ftm_runner as a fresh PROCESS so the proxy session rotates
- Records each run exit code

**Human checkpoint.** None. Runs unattended.

**Outputs.** Scheduled runs, Exit codes

**Touches.** Fly.io, ftm_runner.py

> **The trap this exists to avoid.** A scheduler process rather than fly machine run --schedule, because Fly schedules are coarse and pick their own minute, while a first-to-market pull wants a specific business-local hour. Being first is the entire product.

#### Notice Scraper

`src/scraper.py` &middot; phase 1 &middot; live

Drives tnpublicnotice.com through 8 saved searches and paginates every result.

**Trigger.** Daily run, or historical backfill over 12 months.

**Does.**

- Reuses saved session cookies, falls back to fresh login
- Selects each saved search from the Smart Search dropdown
- Paginates results at 50 per page
- Opens each notice detail page

**Human checkpoint.** None. Runs unattended.

**Outputs.** Raw notice HTML, Notice IDs

**Touches.** Playwright, tnpublicnotice.com, cookies.json

> **The trap this exists to avoid.** The site is ASP.NET WebForms. All navigation is __doPostBack with ViewState, so plain HTTP requests would have to hand-manage ViewState and EventValidation. Browser automation is not optional here.

#### Turnstile Gate Runner

`src/captcha_solver.py, src/scrapfly_client.py` &middot; phase 1 &middot; live

Clears the Cloudflare Turnstile challenge that sits in front of every notice detail page.

**Trigger.** Every notice detail page open.

**Does.**

- Reads the sitekey off the LIVE page, and logs SITEKEY ROTATED rather than dying quietly
- Selects the solve method and the response field from CAPTCHA_KIND
- Creates the cf-turnstile-response input when the headless widget never renders one
- Runs the blocking 2Captcha call in a thread so the browser event loop keeps servicing the page
- Raises NoticeAccessBlocked on an IP refusal and aborts the whole run

**Human checkpoint.** None. Runs unattended.

**Outputs.** Rendered notice HTML

**Touches.** Cloudflare Turnstile, 2Captcha, Playwright

> **The trap this exists to avoid.** The gate migrated from reCAPTCHA to Cloudflare Turnstile on 2026-07-13. config.py recorded the migration but the solver still called recaptcha() and injected into g-recaptcha-response, a field the page no longer reads, so EVERY solve was billed and discarded. The gate is session-level, so one solve covers the rest of the run. A blocked IP now aborts instead of grinding 50 results times 3 attempts against a wall, and the page shows no challenge at all from a blocked address, which is why this looks like a solver bug when it is an egress problem.

#### Notice Parser

`src/notice_parser.py` &middot; phase 1 &middot; live

Pulls address, owner, and dates out of free-text legal notice bodies.

**Trigger.** Every notice fetched.

**Does.**

- Regex extraction into the NoticeData dataclass
- Owner name taken from the deed-of-trust 'executed by' language
- Probate owner set to the Personal Representative, never the deceased

**Human checkpoint.** None. Runs unattended.

**Outputs.** Structured NoticeData

**Touches.** notice_parser.py

> **The trap this exists to avoid.** There are no structured HTML fields on the site. Address, owner, and dates are all embedded in free-text notice bodies, so the regex layer is load bearing.

#### Foreclosure Filter

`src/foreclosure_filter.py` &middot; phase 1 &middot; live

Keeps only real first-to-market trustee sales out of the foreclosure search results.

**Trigger.** Any record from a Foreclosure saved search.

**Does.**

- Matches full notice text against observed trustee sale title variations
- Applies INCLUDE_PHRASES and EXCLUDE_PHRASES
- Non-foreclosure notice types pass through unfiltered

**Human checkpoint.** None. Runs unattended.

**Outputs.** Filtered foreclosure set

**Touches.** foreclosure_filter.py

> **The trap this exists to avoid.** Not everything in a Foreclosure saved search is a foreclosure. Skipping this filter poisons the whole downstream list.

#### Courthouse Photo Importer

`src/photo_importer.py, src/image_utils.py` &middot; phase 1 &middot; live

Turns phone photos of courthouse terminal screens into structured records.

**Trigger.** photo-import command, or a new file landing in Dropbox.

**Does.**

- EXIF transpose, blur check, bilateral filter, perspective correction, Otsu threshold
- Tesseract OCR at PSM 4
- LLM parse into NoticeData across all 7 notice types

**Human checkpoint.**

- Runner takes the photos at the terminal

**Outputs.** NoticeData records

**Touches.** OpenCV, Tesseract, LLM parser

> **The trap this exists to avoid.** Moire from terminal screens is the number one OCR killer. Bilateral filter plus Otsu beats adaptive threshold and CLAHE, and PSM 4 beats the PSM 6 that every research guide recommends. Do not run Tesseract OSD rotation on phone photos, EXIF already handled it.

#### PDF Importer

`src/pdf_importer.py` &middot; phase 1 &middot; live

Ingests scanned notice PDFs into the same pipeline.

**Trigger.** Manual import of a scanned batch.

**Does.**

- pypdfium2 renders pages to images
- Shared OCR utilities extract text
- Records flow into the standard enrichment pipeline

**Human checkpoint.** None. Runs unattended.

**Outputs.** NoticeData records

**Touches.** pypdfium2, Tesseract

> **The trap this exists to avoid.** PDF and photo imports set date_added explicitly and it is preserved, not re-stamped by the pipeline run.

#### Dropbox Watcher

`src/dropbox_watcher.py` &middot; phase 1 &middot; live

Cursor-based polling so a runner just uploads photos and walks away.

**Trigger.** Continuous loop, default 15 minute interval.

**Does.**

- Polls the Dropbox cursor for new files
- Resolves county and notice type from the folder path
- Processes through the photo importer, then deletes on success

**Human checkpoint.**

- Runner organizes uploads as /County/notice_type/

**Outputs.** Processed records, dropbox_state.json

**Touches.** Dropbox API

> **The trap this exists to avoid.** Folder path IS the metadata. /Knox/eviction/photo.jpg is how county and type get resolved, so a misfiled photo is a mislabeled record.

#### Knox FTM Puller

`src/knox_ftm_pull.py` &middot; phase 1 &middot; live

Sweeps every Knox source that carries a property address and applies the buy box.

**Trigger.** python src/knox_ftm_pull.py

**Does.**

- Pulls liens, state and federal tax liens, and trustee deeds from the Register of Deeds
- Pulls notices from tnpublicnotice, condemnations from city agendas, evictions from the court
- Enriches against SiftMap, applies buy box, writes the upload CSV
- Routes upside-down records to a separate exclusion file

**Human checkpoint.**

- Operator sets the buy box

**Outputs.** knox_ftm_pull.csv, _upside_down.csv

**Touches.** Register of Deeds, Knox Tax API, SiftMap

> **The trap this exists to avoid.** Condemnations are one cycle only and evictions are one week only. The city overwrites its agenda PDFs and the court keeps only the current week, so roughly 86 back-dated URLs all 404. These accumulate forward or not at all.

#### Lien Resolver

`src/knox_lien_resolve.py` &middot; phase 1 &middot; live

Turns lien debtor names into parcels, then drops anyone already satisfied.

**Trigger.** python src/knox_lien_resolve.py --all

**Does.**

- Liens carry no parcel id, so the join is debtor name into the open county tax API
- Computes active liens as recorded minus released
- Drops fully cleared debtors, states '3 of 8 still active' in Notes

**Human checkpoint.** None. Runs unattended.

**Outputs.** Debtor to parcel matches

**Touches.** Knox Tax API, Register of Deeds

> **The trap this exists to avoid.** 27,493 release documents exist against 12 months of liens, and 8% of lead debtors had EVERY lien already satisfied. Release filtering is not optional. Full-run name-join hit rate is 40%, not the 64% a sorted sample suggested.

#### Foreclosure Consolidator

`src/consolidate_foreclosures.py` &middot; phase 1 &middot; live

Builds a master list of still-active foreclosures from the last N months of runs.

**Trigger.** python src/consolidate_foreclosures.py --months 3

**Does.**

- Pulls each Apify run's output.csv from its key-value store
- Merges local output CSVs
- Dedupes by property, keeping the latest sale date
- Drops anything whose auction date has already passed

**Human checkpoint.** None. Runs unattended.

**Outputs.** foreclosure_master_active_<date>.csv

**Touches.** Apify

> **The trap this exists to avoid.** Dedupe by property, not by notice. Republished and postponed notices collapse to one record only if you key on address plus city and keep the latest sale date.

#### Proof-of-Source Capture

`archive/notice_screenshots/notice_screenshot.py` &middot; phase 1 &middot; retired

RETIRED 2026-08-14. Captured a full-page screenshot of each notice as proof of source.

**Trigger.** The moment the CAPTCHA clears and the notice is visible.

**Does.**

- Full-page screenshot of the detail page
- Hosted to Apify key-value store or Google Drive
- URL rides along as a custom field plus a Notes line into DataSift

**Human checkpoint.** None. Runs unattended.

**Outputs.** notice_<ID>.png, Hosted screenshot URL

**Touches.** Scrapfly, Google Drive, Apify

> **The trap this exists to avoid.** Retired because nothing used it, and it was the slowest step in a foreclosure notice, which matters directly on a multi-thousand-notice backfill. The fields, the CSV column and the DataSift custom field are deliberately KEPT so historical records retain their URLs.

### Enrichment & Identity

*Who actually owns it and who can legally sign*

15 agents.

#### Enrichment Pipeline (division lead)

`src/enrichment_pipeline.py` &middot; phase 1 &middot; live

Ten-plus step chain that takes a bare address to a dialable decision maker.

**Trigger.** Every record after intake.

**Does.**

- Address standardization, property data, tax data
- Obituary and heir research where the owner is deceased
- Skip trace waterfall, then phone scoring
- Stamps date_added at run time

**Human checkpoint.**

- Reviews decision-maker confidence before calling

**Outputs.** Enriched NoticeData

**Touches.** enrichment_pipeline.py

> **The trap this exists to avoid.** Every step is optional and states its own failure. One dead API must never take the record with it.

#### Address Standardizer

`src/address_standardizer.py` &middot; phase 1 &middot; live

Normalizes addresses so dedupe and CRM matching actually work.

**Trigger.** Step 1 of enrichment.

**Does.**

- Smarty API standardization
- Normalized form used as the dedupe key

**Human checkpoint.** None. Runs unattended.

**Outputs.** Standardized address

**Touches.** Smarty

> **The trap this exists to avoid.** Address is the upsert key for DataSift. If standardization drifts, re-runs create duplicates instead of updating.

#### Property Enricher

`src/property_enricher.py` &middot; phase 1 &middot; live

Pulls beds, baths, sqft, year built, and valuation for the subject.

**Trigger.** Step 2 of enrichment.

**Does.**

- Zillow property-details-address endpoint
- Merged into NoticeData

**Human checkpoint.**

- County card overrides beat the aggregator

**Outputs.** Property facts

**Touches.** OpenWeb Ninja, Zillow

> **The trap this exists to avoid.** Aggregators get bedroom counts wrong. Explicit CLI county-card values always win over Zillow, and the whole dual-track ARV rests on the bed count being right.

#### Tax Enricher

`src/tax_enricher.py` &middot; phase 1 &middot; live

Pulls per-parcel delinquency, assessed value, and owner of record.

**Trigger.** Step 3 of enrichment.

**Does.**

- Knox County Tax API by parcel
- Delinquent year gated on a positive per-parcel amount

**Human checkpoint.** None. Runs unattended.

**Outputs.** Tax delinquency, Parcel data

**Touches.** Knox County Tax API

> **The trap this exists to avoid.** The county API returns bills per OWNER. Without the per-parcel gate, a multi-parcel owner stamps one property's debt onto another. Only about 12% of parcels owe anything, so a sparse column is correct.

#### Obituary Enricher

`src/obituary_enricher.py` &middot; phase 1 &middot; live

Finds the date of death and the named representative for deceased owners.

**Trigger.** Owner flagged deceased, or a probate record.

**Does.**

- Probate preset sets DM to the court-named PR and skips obituary search entirely
- Otherwise searches obituary sources for the decedent
- Runs the DOD sanity check against the publication date

**Human checkpoint.**

- Must confirm the decedent IS the owner of record

**Outputs.** Date of death, Decision maker, Obituary URL

**Touches.** Obituary sources, Knox Tax API, Scrapfly

> **The trap this exists to avoid.** THE SPOUSE-OBITUARY TRAP. An obituary on the record does not mean the OWNER died. A live Blount case had the husband's obituary on a living widow's record. An unresearched caller would have asked a recent widow for her dead husband. Always match decedent against owner of record first.

#### Deep Prospecting v5

`skills/deep-prospecting-v5` &middot; phase 1 &middot; live

Resolves heirs and required signers via SmartSkip, then confirms against published obituaries.

**Trigger.** Confirmed deceased owner that no cheaper path resolved.

**Does.**

- SmartSkip batch returns relatives AND their phones in one row
- Tracerfy gap-fills the roughly 7% of relatives left phoneless
- Mandatory free obituary and web research supplies DOD and true relationships
- Trestle scores every number into dial tiers

**Human checkpoint.**

- Research pass is mandatory, never skipped

**Outputs.** Heir map, Master dial sheet, Branded PDF pack

**Touches.** SmartSkip, Tracerfy, Trestle IQ, Scrapfly

> **The trap this exists to avoid.** SmartSkip is WRONG about death. It returned Deceased=false for a man who died with a published funeral-home obituary, and it has no DOD column at all. 63% of relationship labels come back generic. The obituary layer is what makes it trustworthy. Cost is $0.24 per record, 4.9x cheaper than the retired Enformion path.

#### Entity Researcher

`src/enformion_business.py, src/entity_researcher.py` &middot; phase 1 &middot; live

Unmasks the human behind an LLC, trust, or corporation.

**Trigger.** Owner is an entity, not a person.

**Does.**

- Enformion BusinessV2 returns officers from corp filings
- Filters out entity self-references and registered-agent fronts
- Reverse-lookups an LLC's residential mailing address to find the principal

**Human checkpoint.** None. Runs unattended.

**Outputs.** Named principals

**Touches.** Enformion BusinessV2, SiftMap

> **The trap this exists to avoid.** Entities cannot be name-traced. 35 of 321 vacant owners were LLCs or trusts, so filter them out of the consumer skip-trace batch up front or you burn the spend. The v1 BusinessSearch type is access-denied; only BusinessV2 works.

#### Tracerfy Skip Trace

`src/tracerfy_skip_tracer.py, src/tracerfy_ftm.py, src/enformion_ftm.py, src/phone_tiers.py` &middot; phase 1 &middot; live

Cheap batch phone and email fill at about two cents a record.

**Trigger.** Any record or relative missing contact data: python src/tracerfy_ftm.py (dry), then --commit.

**Does.**

- Batch submission
- Merge found phones back by address upsert

**Human checkpoint.** None. Runs unattended.

**Outputs.** Phone numbers, Emails

**Touches.** Tracerfy

> **The trap this exists to avoid.** DataSift MERGES phones rather than replacing them, so Tracerfy and Enformion accumulate. Each re-skip reads the account's own list, quotes the most it can cost and buys nothing without --commit; phone_tiers.py (or --score) then scores only the numbers with no tier. One live run went from 109 to 302 phones across 33 records.

#### Phone Validator

`src/phone_validator.py, src/phone_tiers.py` &middot; phase 1 &middot; live

Scores every number and sorts the call list into dial tiers.

**Trigger.** After every skip-trace pass: python src/phone_tiers.py --list <list> (dry), then --commit.

**Does.**

- Trestle phone_intel scores activity and line type
- Tiers: 81-100 dial first, 61-80 second, 41-60 third, 21-40 fourth, 0-20 drop
- Litigator risk check
- Writes phone tags back to DataSift

**Human checkpoint.** None. Runs unattended.

**Outputs.** Tiered dial list, DataSift phone tags

**Touches.** Trestle IQ

> **The trap this exists to avoid.** On a shared household line the owner rule wins: the number carries source and tier only, never a relationship tag, or the dial sheet labels the owner's own landline 'Husband'.

#### Probate Property Finder

`src/property_lookup.py` &middot; phase 1 &middot; live

Finds the property when the court record has names but no address.

**Trigger.** Probate record with a PR and decedent but no property.

**Does.**

- Tier 1: Knox Tax API name search, scored by token overlap, accept at 0.4 or better
- Tier 2: executor family search for transferred family property
- Tier 3: people search for the decedent's last known address

**Human checkpoint.**

- Confidence score reviewed before the record ships

**Outputs.** Property address, Confidence score

**Touches.** Knox Tax API, People search, Scrapfly

> **The trap this exists to avoid.** Courthouse probate records have decedent and executor names but no property address. Without this three-tier lookup the entire probate niche is unusable.

#### Research Agent

`src/agents/research/deep_prospect.py` &middot; phase 2 &middot; gated

Deep prospects one record on its own when its status changes to Deep Prospecting, then writes the decision makers and their numbers back.

**Trigger.** DataSift sequence: status changed to Deep Prospecting, webhook to the siftstack-agents box.

**Does.**

- The webhook queues a task and answers in milliseconds
- Runs the single-record v5 chain with Claude as the researcher, using web search and fetch
- A claim that cites a page Claude never opened in this run moves to unresolved
- Spends only inside a per-run and a daily cap, and skips a paid phase rather than crossing one
- Writes phones, notes and death fields back, then posts the property file to Slack

**Human checkpoint.**

- Dry by default: no vendor spend and no CRM write until live mode is switched on

**Outputs.** Property file, CRM write-back, Slack post

**Touches.** Claude, SmartSkip, Trestle, DataSift API, Fly.io

> **The trap this exists to avoid.** An obituary on the record does not mean the owner died: it is often the spouse's. The owner is marked deceased only when an obituary opened in this run backs it AND the decedent shares two name tokens with the owner of record.

#### Single-Record Deep Prospect

`src/deep_prospect_record.py` &middot; phase 1 &middot; live

Runs deep prospecting v5 on any one record by its street line, including the heir pass an estate needs.

**Trigger.** python src/deep_prospect_record.py --address "<street>" --phase records, then smartskip, heirs, score, verify, build, writeback

**Does.**

- Reuses every Dream 100 deep-prospecting phase
- Heir pass: a second SmartSkip bulk order with each decision maker as the subject, at a street, never name plus city
- Trestle Real Contact says whose number each one really is
- Gap-fills a decision maker with no live number

**Human checkpoint.**

- A researcher writes the research and analysis files (the Research agent automates this)
- --commit to spend or write

**Outputs.** Property pack PDF, CRM write-back

**Touches.** SmartSkip, Tracerfy, Trestle Real Contact, Knox County Tax API, DataSift API

> **The trap this exists to avoid.** Drop obituary middle names on heir traces: three of four children came back empty with them and all three matched without. Query the county tax API by street, never by the CRM parcel id, because the search is fuzzy and a parcel id returned 22 unrelated parcels.

#### Dream 100 Deep Prospect

`src/dream100_dp.py` &middot; phase 1 &middot; live

Researches the top of the Dream 100 until each record names who must sign and which number reaches them.

**Trigger.** python src/dream100_dp.py --phase records | smartskip | merge | gapfill | score | build | writeback | qa

**Does.**

- Pulls the record, its activity log and the county title
- SmartSkip relatives and phones, then gap-fill and Trestle tiers
- A researcher writes sourced facts; the module never invents a relative
- Builds a pack per property and writes the findings back

**Human checkpoint.**

- Every claim in the research layer carries a URL and a verbatim quote

**Outputs.** Pack PDF per property, Workbook plus a redacted demo twin, CRM write-back

**Touches.** SmartSkip, Tracerfy, Trestle, OpenRouter / Gemini, DataSift API

> **The trap this exists to avoid.** Every record changed once researched: three of the top five owners were dead and the team had been calling all three by name. Audio models also invent speech on short call recordings (660 words from 11 seconds), so a transcript counts only at 3 words a second or less of real audio.

#### Curative Title Ranking

`src/curative_title.py` &middot; phase 1 &middot; live

Ranks every house in the account tied to an owner's death on its odds of being a curative title deal: the owner died, the title is still in that name, no probate, taxes or liens behind, and enough equity for every heir's share.

**Trigger.** python src/curative_title.py rank --county "<County, ST>"

**Does.**

- Reads every record on the Obituary, Probate and Foreclosure lists in full, with its SiftMap detail (records in the account only)
- Reads the county's live tax roll, the city's own bill, the obituary index and the probate index where the county has a built-in source
- Checks each owner's death against the obituary index by age, catching the spouse trap and the same-name stranger
- Scores 105 points (death and title, no probate, taxes and liens, money, disconnection, penalties) and sets a tier and a play

**Human checkpoint.**

- Reads the workbook and picks how deep to research
- --commit and an approved count for any paid step

**Outputs.** The ranked workbook (work list, all ranked, taxes behind, probate deals, family trees, ruled out), scored.json for the heir research and the loader

**Touches.** DataSift API, SiftMap, County tax rolls, Obituary index, Probate index, SmartSkip

> **The trap this exists to avoid.** An obituary on the record is not proof the owner died: it can be the co-owner's, and a married couple's house passes to the survivor, so it is stuck only after the second death. A death counts when the age at death fits the owner's age; a name alone never does.

#### Heir Story Research

`src/curative_engine/stories.py` &middot; phase 1 &middot; live

Researches one curative house at a time: every death and its order, whose estate holds the house, every heir tied by a record that names the parent, each share under the state's law, and where each heir lives.

**Trigger.** python src/curative_title.py stories select, then stories run (each house in its own Claude Code session)

**Does.**

- Builds each house's input from the ranking, the family tree, the obituary index and the probate index
- Runs each house in a clean headless Claude Code session following heir_method.md, capped per house and per day
- Writes heirs.json and a one-page story.md per house, then a verdict (work now, research more, will or probate, under $50K a share, not curative)
- Checks each heir's numbers with Trestle Real Contact before any are loaded

**Human checkpoint.**

- A person may correct a house with heirs_verified.json, which wins
- An attorney confirms who inherits before any share is bought

**Outputs.** heirs.json and story.md per house, stories_results.json for the loader, phones_checked.json

**Touches.** Claude Code, Web search, Enformion, Scrapfly, Trestle Real Contact

> **The trap this exists to avoid.** A spouse's children are stepchildren and inherit nothing unless adopted, and children from an earlier marriage inherit the same share as any other child: every heir needs a record that names the decedent as the parent.

### Deal Analysis

*What it is worth, what it costs, what you can pay*

14 agents.

#### Post-Walkthrough Package (division lead)

`src/post_walkthrough.py` &middot; phase 1 &middot; live

The one workbook you build the hour after walking a house. Nine sheets, Sift-linked.

**Trigger.** python src/post_walkthrough.py after a walk.

**Does.**

- Loads the LIVE Sift lead as the anchor, not just the address
- Spins comps, rehab, walk findings, exits, and the dispo stack together
- Renders Overview, Exit Strats, Comps, Active-Pending, Repair Logic, Repair Numbers, Buyer Targets, Outreach, Lender Analysis

**Human checkpoint.**

- Walkthrough JSON is the human layer and overrides the live record

**Outputs.** 9-sheet branded Excel workbook

**Touches.** Sift Deal Room API, SiftMap, Zillow, openpyxl

> **The trap this exists to avoid.** Exact numbers, not ranges, in the cells. A wide band is not an answer you can take to a seller or a buyer. The lo/hi still drives the math and surfaces as one 'If it moves' sensitivity line.

#### Comp Package Engine

`src/comp_package.py, src/zillow_market_api.py` &middot; phase 1 &middot; live

Boundary-filtered comps and dual-track ARV for a subject property.

**Trigger.** python src/comp_package.py with a subject address.

**Does.**

- Band-partitioned Zillow /search pull to beat the 41-row cap
- Boundary clip by bbox AND street regex, both applied
- Condition bucketing by sold price over Zestimate ratio
- Dual-track ARV, then MAO math and buyer matching

**Human checkpoint.**

- County card overrides for beds, baths, sqft, year built

**Outputs.** Branded comp workbook

**Touches.** OpenWeb Ninja /search, Zillow

> **The trap this exists to avoid.** The API contract moved. similar-sale-homes is retired and 404s. Every /search caps at 41 rows with totalPages=1, so you partition by price band and recursively split saturated bands, 50 to 80 calls to recover 2 to 3 years. price_min and price_max are SILENTLY ignored, so always check the echoed parameters object.

#### Dual-Track ARV Engine

`src/post_walkthrough.py, src/comp_package.py` &middot; phase 1 &middot; live

Prices the subject inside its own bedroom band and labels reconfig upside separately.

**Trigger.** Called by the comp package and post-walkthrough.

**Does.**

- Base ARV from same-bed renovated comps only, clamped to that band's median
- Reconfig-to-more-beds rides as a labeled UPSIDE track capped at band p75
- tight_arv applies recency, size window, and same-bed rules for underwriting
- refine_bucket demotes investor buys that Zillow re-anchored to look renovated

**Human checkpoint.**

- Reconfig upside credited only after a walkthrough verifies the layout converts

**Outputs.** Base ARV, Upside ARV, Basis string

**Touches.** comp_package.py

> **The trap this exists to avoid.** A subject below the comp set's bed count lives in a LOWER value band than per-bedroom adjustments imply. In 37914, renovated 2-beds capped at $215-280K while same-size 3/2s ran $285-385K. Extra square footage cannot escape the band.

#### Rehab Estimator

`src/rehab_estimator.py, src/sku_pricing.py` &middot; phase 1 &middot; live

Room-by-room, four-tier scope priced off the locked Knox material list.

**Trigger.** Deal analysis or post-walkthrough.

**Does.**

- SKU baskets per category from the locked master material list
- Engine labor per category, regional multiplier on LABOR ONLY
- Any missing SKU drops the whole category back to the legacy table with a loud log
- Self-perform estimate alongside the GC grand total

**Human checkpoint.**

- Signed bids replace estimates and collapse the range

**Outputs.** Itemized scope, 4-scenario matrix, Self-perform estimate

**Touches.** Locked material list, Home Depot SKU pricing

> **The trap this exists to avoid.** THE DOUBLE-DISCOUNT TRAP. Locked prices are already Knox-local, so applying the 0.88 regional multiplier to materials under-prices by about 12%. The multiplier is labor only in SKU mode, and a test asserts the exact basket math to catch a leak.

#### Master Material List

`src/material_list.py` &middot; phase 1 &middot; live

The frozen, git-tracked price source every Knox estimate reads from.

**Trigger.** Re-locked only when the PM re-approves the list.

**Does.**

- Pulls fresh Knox pricing by zip
- --lock writes the git-tracked JSON and CSV twins
- An ordinary re-pull refreshes cache but can never drift prices into estimates

**Human checkpoint.**

- PM re-approval required to re-lock

**Outputs.** master_materials_locked_37914.json, CSV twin

**Touches.** Home Depot, SERP pull

> **The trap this exists to avoid.** Only --lock writes to data/. That single rule is what stops a casual re-pull from silently changing every estimate in flight. Current lock: 94 of 94 search keys priced, 88 SKU rows plus 12 allowances.

#### Vendor Directory Builder

`skills/vendor-directory-builder/SKILL.md` &middot; phase 1 &middot; live

Community-sourced, record-verified contractor and vendor directory for a market. Answers who does the work after the repair number is set.

**Trigger.** New market, a crew gap, a specialty trade to fill, or a found list to vet. The vendor-directory-builder skill.

**Does.**

- Mine the local investor community by in-group search per trade, harvest self-promoters and recommendation-thread comments
- Verify every name against public records: phone provenance, service area, rating with review count, license board, BBB
- Geography sweep, gap analysis against the trade taxonomy, then the niche gatekeeper layer (utility districts, permit offices)
- Render the filterable Excel directory with build_directory.py: Directory, Top Picks, Methodology, reference tabs

**Human checkpoint.**

- Logged-in browser for private Facebook groups
- Vetting calls and the small-test-job filter before trusting a low-confidence row

**Outputs.** Filterable Excel directory with top picks and a serves-market flag on every row

**Touches.** Facebook group search, State license boards, BBB, openpyxl

> **The trap this exists to avoid.** Service area is the most common silent failure: 5 of the first Knox list served other counties entirely. And AI-found lists carry wrong phone numbers, so every unverifiable row ships as UNVERIFIED rather than deleted or invented. Never fabricate a field; someone will dial it.

#### Contractor Call Sheet

`skills/contractor-call-sheet/SKILL.md` &middot; phase 1 &middot; live

Turn a finished vendor directory into same-day outreach: a printable call sheet plus personalized first-contact drafts.

**Trigger.** A finished directory and the words who do I call first. The contractor-call-sheet skill.

**Does.**

- Build the one-page call sheet from the directory Excel with build_call_sheet.py, top picks grouped by trade
- Flag cross-validated call-first providers in a banner
- Draft a personalized text and voicemail per top pick from that provider's own row, varied so no two read alike
- Attach the six vetting-call questions for whoever dials

**Human checkpoint.**

- A person sends every message. The skill drafts, it never sends.

**Outputs.** Printable HTML call sheet, Per-provider outreach drafts and the vetting-call script

**Touches.** openpyxl

> **The trap this exists to avoid.** The sheet is mechanical so a script builds it; the outreach is judgment so the model drafts it. Merging them into one mail-merge produces the exact spammy sameness the split exists to avoid. They talk to each other.

#### Exit Strategy Engine

`src/post_walkthrough.py` &middot; phase 1 &middot; live

Scores each lane off the conservative ARV and says why each is in or out.

**Trigger.** Post-walkthrough render.

**Does.**

- Scores wholesale assignment, wholetail, flip same-config, flip reconfig, BRRRR
- Only lanes that clear their gate get a suggestion block
- Everything ruled out is named in the headline and explained
- Names the BUYER's exit on the outreach sheet, never our hold

**Human checkpoint.**

- Reconfig lane gated on walkthrough verification

**Outputs.** Ranked exit lanes with rationale

**Touches.** post_walkthrough.py

> **The trap this exists to avoid.** The template's six exit slots were placeholders, not a quota. If nothing clears its gate, the two closest misses render under an explicit banner rather than fabricating a recommendation. Novation is not modelled at all, it was removed rather than hidden.

#### MLS Offer Engine

`src/mls_offers.py, src/mls_offers_api.py, src/mortgage_model.py` &middot; phase 1 &middot; live

Every active listing in a market gets a cash offer priced off what investors paid nearby and, where the seller's loan allows, a subject-to or seller-finance offer, with the listing agent to call.

**Trigger.** python src/mls_offers.py --county "Knox, TN" --phase all, or ask Roma in Slack (mls_offers)

**Does.**

- SiftMap search screens every active single-family listing: days on market, distress flags, equity
- Investor purchases nearby, split into price bands by search, set what our buyers pay
- Shortlists the best, then reads full details only for listings already in the account, or added on the operator's yes
- Models each seller's loan from public data (HMDA, Freddie Mac) for the subject-to math
- Writes the offer workbook and a draft first text to each listing agent

**Human checkpoint.**

- A person sends every offer; the workflow drafts and never sends
- Adding listings to the account uses the record allowance and needs the operator's yes

**Outputs.** Offer workbook (Offers, Subject-to, Agents, Price watch), Agent outreach CSV

**Touches.** SiftMap, HMDA, Freddie Mac, Census geocoder, Zillow (optional), openpyxl

> **The trap this exists to avoid.** DataSift's acceptable use allows SiftMap detail reads in volume only for records in your own account, so the screen runs on search alone and only the shortlist is read in full. A listing's Active status also lags: check the listing before an offer goes out.

#### Deal Analyzer

`src/deal_analyzer.py` &middot; phase 1 &middot; live

MAO, ROI, and financing scenarios across multiple loan structures.

**Trigger.** analyze-deal command or the deal-analyzer plugin.

**Does.**

- 75% and 70% MAO rules
- Hard money at 12%, conventional at 7%, 2 points, 2.5% closing
- Exit strategy comparison

**Human checkpoint.**

- Operator sets target margin

**Outputs.** MAO, ROI, Financing comparison

**Touches.** deal_analyzer.py

> **The trap this exists to avoid.** Transfer tax defaults are Tennessee-specific. The skill ships a state reference table because shipping one state's number as universal is how community users get burned.

#### Lender Analysis

`src/post_walkthrough.py` &middot; phase 1 &middot; live

Bakes private money into every resale lane and renders the lender's own view.

**Trigger.** A financing block present in the walkthrough JSON.

**Does.**

- Profit goes net of debt: points plus interest over the lane's hold
- Sources and uses, draw schedule, loan-to-ARV, equity cushion
- Band-floor stress case and payoff waterfall at the point ARV
- Lender's annualized yield

**Human checkpoint.**

- Assumed terms paint a red placeholder banner until real terms land

**Outputs.** Lender Analysis sheet

**Touches.** post_walkthrough.py

> **The trap this exists to avoid.** ROI reads as cash-on-cash when financed, and a financed flip must ALSO clear the $10K wholesale floor to stay suggested. No financing block means the old cash-basis math, byte identical.

#### Lot Split Underwriter

`src/lot_split_underwrite.py` &middot; phase 2 &middot; live

Underwrites splitting a parcel as its own exit lane.

**Trigger.** python src/lot_split_underwrite.py

**Does.**

- Parcel and zoning review
- Split scenario economics
- Comparison against the standard lanes

**Human checkpoint.**

- Zoning confirmation before relying on it

**Outputs.** Lot split underwrite workbook

**Touches.** Knox Tax API, SiftMap

> **The trap this exists to avoid.** Run on two live deals. Treat the split as an exit lane that competes with the others, not as free upside stacked on top.

#### Lender Package Builder

`src/lender_package.py` &middot; phase 1 &middot; live

The 8-piece set handed to a private money lender to fund one named property.

**Trigger.** python src/lender_package.py --spec deals/<deal>.json

**Does.**

- Mirrors The Repair Estimator block for block, inputs inline beside the answers
- Writes 240+ live Excel formulas off workbook defined names, including the prose
- Rolls the 65-line repair grid up into the front page
- Sizes every column from what a cell will DISPLAY, not what it holds

**Human checkpoint.**

- Reviews and edits the blue input cells directly in Excel
- Negotiates the loan amount, the one input that sets the deal

**Outputs.** The Private Lender Package.xlsx, 8 tabs

**Touches.** openpyxl, deal spec JSON

> **The trap this exists to avoid.** Read the workbook back before regenerating over it. Ty reviews in Excel and edits inputs directly; on one review he made three changes and mentioned one. Also: DayOne = Loan minus RehabTotal is derived, never typed, because typing the closing advance let financed closing costs land in the draw tranche and the holdback disagreed with the repair budget by $1,608.

#### Lender Document Set

`src/lender_docs.py` &middot; phase 1 &middot; live

Cover letter, promissory note, personal guarantee, closing instructions, insurance request, investor sheet, satisfaction and release.

**Trigger.** python src/lender_docs.py --spec deals/<deal>.json

**Does.**

- Picks exactly one side of every either/or branch from the spec
- Renders one signature block per company member on the guarantee
- Re-reads every rendered document and raises if the internal notes block survived

**Human checkpoint.**

- Signs. A closing attorney draws the deed of trust on their own form.

**Outputs.** 7 .docx documents, numbered 1 and 3 through 8

**Touches.** python-docx, CMO Stack voice guide

> **The trap this exists to avoid.** The templates carry a NOTES FOR CLAUDE block that must never reach a lender, so build_all re-reads each rendered file and raises rather than trusting the code path. main exits 1 if fewer than 7 documents write, and stale files from a previous numbering are deleted, so a folder cannot grow a second copy of everything.

### Dispo & Buyers

*Deed-verified buyers before you need them*

10 agents.

#### Deal Package Generator (division lead)

`src/deal_package.py` &middot; phase 1 &middot; live

Six-sheet workbook that turns analysis into a dial sheet somebody can work today.

**Trigger.** python src/deal_package.py --spec

**Does.**

- Deal Summary, Dial Sheet, Deal Math, Comps, Pitch and Sequence, Sources and Audit
- Per-buyer open and target prices, tuned to each buyer's model
- 30-second script, objection answers, day-by-day plan

**Human checkpoint.**

- Operator approves the ask prices

**Outputs.** 6-sheet branded workbook

**Touches.** openpyxl, buyer_sweep output

> **The trap this exists to avoid.** Per-buyer ask prices are tuned to each buyer's model, self-performer above landlord above out-of-state. One blast number leaves money on the table and burns credibility.

#### Buyer Sweep

`src/buyer_sweep.py` &middot; phase 1 &middot; live

Deed-level sweep of who actually buys in a zip, ranked by fit.

**Trigger.** python src/buyer_sweep.py --zip

**Does.**

- Pulls the sold universe, filters to the investor band
- Per sale runs SiftMap autocomplete then get_detail for the DEED sale history
- Aggregates buyer name, cash flag, portfolio size, equity, mailing
- Ranks by purchase count, band fit, and portfolio

**Human checkpoint.** None. Runs unattended.

**Outputs.** Ranked buyer list JSON and CSV

**Touches.** SiftMap, Zillow /search, Enformion BusinessV2

> **The trap this exists to avoid.** THE REVERSE-ADDRESS MOVE. When an LLC's mailing address is a residence, reverse-look up that address and take the human owner as the principal. Live run resolved 175 of 193 sales and unmasked two LLCs to the people living at their mailing addresses, one of them a family-named LLC.

#### Dispo Skiptrace

`src/dispo_skiptrace.py` &middot; phase 1 &middot; live

Three-source waterfall with a built-in audit matrix showing which source missed.

**Trigger.** After the buyer sweep ranks a list.

**Does.**

- Source 1 Enformion person search, address-anchored
- Source 2 Tracerfy batch at two cents a record
- Source 3 web people-search cross-check, merged in manually
- Dedupes the union, Trestle-scores every unique number

**Human checkpoint.**

- Web source is manual because aggregators bot-block

**Outputs.** Cross-confirmed contact list, Per-contact source audit

**Touches.** Enformion, Tracerfy, Trestle IQ

> **The trap this exists to avoid.** The audit matrix answers the question everyone forgets to ask: did we skip-trace this landline at BOTH Tracerfy and Enformion? Single-source numbers get flagged so you know what you are actually dialing.

#### Buyer Prospector

`skills/buyer-prospector` &middot; phase 1 &middot; live

Builds a county buyers list from a nationwide database of active buyers.

**Trigger.** Any new market.

**Does.**

- Pulls buyers for the county from 84K-plus records
- Categorizes LLCs, trusts, and corporations
- Researches decision makers for skip tracing across 50-state SOS lookups

**Human checkpoint.**

- Reviews entity research before spending on skip trace

**Outputs.** County buyers workbook

**Touches.** Nationwide buyer database, State SOS sites

> **The trap this exists to avoid.** This is the cold-start answer for a new market. The buyer sweep needs deed history you do not have yet; the prospector gives you a list on day one.

#### Dispo Buyer Registry

`src/dispo_buyers.py` &middot; phase 1 &middot; live

Turns a county's investor transactions into a deduped registry of PEOPLE with scored phones, so a deal blast has somebody real to text.

**Trigger.** python src/dispo_buyers.py --phase sweep|recent|hydrate|aggregate|unmask|principals|skipinput|phones|crm-phones|profiles|score

**Does.**

- Sweeps SiftMap by investor transaction type, collapsed by owner for the hold types
- Hydrates each property for the deed owner, since search rows carry no name
- Dedupes by mailing address with a suite guard, logging every merge AND every refusal
- Unmasks LLC principals free by reverse-address, then pays Enformion only for what that missed
- Harvests phones the CRM already holds, then Trestle-scores and writes dial tiers

**Human checkpoint.**

- Approves the paid Enformion and SmartSkip passes before they bill
- Reads the agent-titled principals, which are often the company's lawyer

**Outputs.** registry.json, buyer_profiles.json, phones.json, phone_scores.json, 5-sheet buyer workbook

**Touches.** SiftMap, Enformion BusinessV2, SmartSkip, Tracerfy, TrestleIQ, reisift

> **The trap this exists to avoid.** THE RENTAL LABEL LAGS OVER A YEAR. SiftMap cannot call a purchase a rental until it observes the property being rented, so a recent buy-and-hold sits under 'pending'. Requiring txn_types == {'rental'} took 111 landlords to ZERO the moment recency was applied. The rule is 'any rental history AND holds at least as many as it exits'.

#### Dispo Deal Blast

`src/sms_agent/dispo_campaign.py` &middot; phase 1 &middot; live

Texts one named deal to the buyers whose own deed history says they buy at that price, then hands every reply to a human.

**Trigger.** python src/sms_agent/dispo_campaign.py --deal deals/<id>.json --queue, then cli.py release --touch 1

**Does.**

- Builds the cohort from verified registry data, not the search's one representative phone
- Matches each buyer's real price band against the ask, asymmetrically
- Renders copy per cohort and AUDITS every message, never a sample
- Stages as HELD and writes the deal onto each thread so the responder can answer
- Release is a separate, deliberate step

**Human checkpoint.**

- Owns release: staging sends nothing
- Sends the address, photos and lockbox code; the agent only offers them

**Outputs.** Held outbox rows, A Slack launch notice naming what was staged

**Touches.** reisift, smrtPhone, Slack

> **The trap this exists to avoid.** THE PRICE BAND IS ASYMMETRIC. Above a buyer's band is affordability; below it is only interest. A symmetric 0.35 tolerance kept 68 of 199 buyers at a $75,000 ask and dropped people for being too BIG, which is the wrong reason to skip anyone. The floor is divided by a multiple while the ceiling keeps the tolerance.

#### Dispo Buyer Phonebook

`src/sms_agent/dispo_phonebook.py` &middot; phase 1 &middot; live

Converts a finished blast into a durable asset: verified buyers grouped and summarised, and the people who asked out suppressed forever.

**Trigger.** python -m sms_agent.dispo_phonebook --commit

**Does.**

- Classifies every recipient from what they actually typed, never a hand-kept list
- Suppresses opt-outs, wrong numbers and hard nos, and marks wrong numbers WRONG in the CRM
- Writes a pinned per-buyer summary a caller can read before dialling
- Leaves non-responders alone so the next blast can reach them

**Human checkpoint.**

- Reads the VERIFY flag where a principal came back with an agent title

**Outputs.** Suppression rows, Pinned CRM notes, Verified-buyer tags

**Touches.** reisift

> **The trap this exists to avoid.** SCOPE IT TO THE SENDING POOL. Both programs share one database, so an unscoped pass classified 947 recipients including the acquisitions traffic, and committing it would have suppressed SELLER numbers as a side effect of a dispo cleanup. The pools are disjoint, so the sending number is the program.

#### Dispo Sequential Flow

`src/dispo_flow.py` &middot; phase 1 &middot; live

The CRM lanes a buyer moves through, mirroring the acquisitions preset system so nobody is texted twice.

**Trigger.** python src/dispo_flow.py --phase infra|clean --commit

**Does.**

- Creates the buyer list, tags and filter presets
- Gates progression on the dialer's OWN counters, not on flow tags
- Rebuilds the folder from scratch and reads every preset back

**Human checkpoint.**

- Approves deleting and rebuilding a preset folder

**Outputs.** A DataSift list, tags and the sequential presets

**Touches.** reisift

> **The trap this exists to avoid.** COUNTER-DRIVEN, NOT TAG-DRIVEN. A preset that gates calling behind a 'texted' tag shows zero forever and reads as broken. Progression rides sms_attempts and predictivecall_attempts, which the dialer increments itself.

#### Deal Buyer Match

`src/deal_buyer_match.py, src/deal_buyer_dp.py` &middot; phase 1 &middot; live

Finds the top ten buyers for one contracted house and the number that reaches each one's decision maker.

**Trigger.** python src/deal_buyer_match.py --slug <deal> --phase all, then python src/deal_buyer_dp.py --phase crm | dossier | trace | verify | export

**Does.**

- Polygon sweep of comps and investor buys around the subject
- Recovers unlabeled flips from the deed chain
- One slot per operator, and three or more lifetime purchases
- Trestle Real Contact tests each number against a named decision maker

**Human checkpoint.**

- Decision makers come from a researched file, never the module

**Outputs.** Buyers workbook, Dial sheet CSV

**Touches.** SiftMap, SmartSkip, Trestle Real Contact

> **The trap this exists to avoid.** The buyer registry prices an exited flipper at the EXIT, the sale to the retail homebuyer, so its price band is a resale band. One operator read a $307,500 median on a book of $100,000 to $200,000 buys. The match recovers the buy from the deed before the exit.

#### Builder Land Desk

`src/builder_land.py` &middot; phase 2 &middot; gated

Reads each builder's buy box off their own deeds, then matches the lots on the ground to the builders who would buy them.

**Trigger.** python src/builder_land.py --market <name> --fips <codes> --phase all

**Does.**

- Counts purchases by deed date, so a 13-lot takedown is one purchase
- Buy box: where they buy, lot size, price paid, what they build and sell
- A lot fits a builder when one of their own lots sits nearby at a size inside their range
- Offer is what the fitting builders paid nearby, minus the fee

**Human checkpoint.**

- Decides which market to work and calls the builders

**Outputs.** Builder Land Desk workbook, Lot mail list

**Touches.** opensearch MCP, SiftMap

> **The trap this exists to avoid.** Staff only: the buy boxes are read off the read-only properties index (the opensearch MCP), which a user's key cannot reach; on a user's install buildable_lots works the lots instead. A lot wholesaled at 1.5 times before the build reads as the builder's purchase plus the new-home sale unless the exit is priced like a finished house, which misattributes the builder and hides the middleman.

### Outreach & Marketing

*The seller should feel found, not targeted*

14 agents.

#### Two-Way SMS Agent (division lead)

`src/sms_agent/` &middot; phase 1 &middot; live

Sends outreach, reads replies live on smrtPhone and Smarter Contact, classifies them, writes back to the CRM, hands positives to a prospector.

**Trigger.** smrtPhone smsIncoming webhook, the Smarter Contact reply webhook, or a seeded outreach touch.

**Does.**

- Receiver ingests the webhook into a SQLite event log
- Classifier decides intent, opt-outs decided by regex and never by a model
- Responder drafts inside a hard output validator
- CRM writes phone status, opt-outs, and lead status; Slack gets the handoff

**Human checkpoint.**

- Runs live at autonomy phase 2: classifies, writes back and hands off. The seller auto-campaign stays switched off.

**Outputs.** Classified replies, CRM writes, Slack handoffs

**Touches.** smrtPhone API, Smarter Contact, DataSift API, Slack, Fly.io, SQLite

> **The trap this exists to avoid.** DataSift webhooks CANNOT see an inbound text. Webhooks shipped as a sequence ACTION, so all ten triggers are CRM state changes. smrtPhone's smsIncoming is the only inbound leg. That single constraint shapes the entire architecture.

#### Reply Classifier

`src/sms_agent/respond.py` &middot; phase 2 &middot; gated

Reads an inbound text and decides what it means, with a confidence floor.

**Trigger.** Every inbound SMS.

**Does.**

- Regex rules handle opt-outs and obvious cases
- Model handles the rest at a 0.80 confidence floor
- Below the floor it drafts for a human instead of paging a prospector

**Human checkpoint.**

- Anything under the confidence floor

**Outputs.** Intent label, Confidence, Soft vs hard no

**Touches.** Claude, smrtPhone

> **The trap this exists to avoid.** THE REPLY PATH COULD NOT TELL A BUYER THREAD FROM A SELLER THREAD. The buyer profile, the dispo playbook and the deal facts block all existed and were tested, but nothing in the live path passed program, so a buyer asking 'how much?' got the SELLER playbook and a validator that blocks every dollar figure. The signal is the number the reply arrived ON: the pools are disjoint, so sender_pool.program_for() decides it with nothing to keep in sync.

#### Reply Drafter

`src/sms_agent/respond.py` &middot; phase 3 &middot; planned

Writes the reply in a human voice, inside a validator that hard-blocks anything risky.

**Trigger.** A classified reply that warrants a response.

**Does.**

- Given almost nothing on purpose: first name, street line, city, county
- Signs as the record's assigned human, resolved from the assignee uuid
- Validator blocks dollar amounts, list names, links, zips, two questions, or self-identifying as automated

**Human checkpoint.**

- Phase 3 holds every draft in Slack for approval

**Outputs.** Draft reply

**Touches.** Claude, playbook.md

> **The trap this exists to avoid.** A DISPO AGENT MAY QUOTE EXACTLY ONE FIGURE: the approved asking price on the deal sheet. An invented number is blocked, and the contract price is blocked without the audit ever being told what it is, because every money token must equal the approved price. On an address-forward deal the address is whitelisted the same way; the lockbox code is never in the facts at all, so the agent can offer it but cannot give it.

#### Text Touch Builder

`skills/text-touch-builder` &middot; phase 1 &middot; live

Four pre-call SMS touches per hot record, varied like cold email so nothing looks blasted.

**Trigger.** A ready-to-call list export.

**Does.**

- Renders identity check, drip, soft ask, and breakup touches
- Rotates copy variants across the pools
- Writes back into Text Touch 1-4 custom fields via CSV re-import

**Human checkpoint.**

- Caller copies the next touch into the dialer before calling

**Outputs.** Four touches per record in DataSift

**Touches.** DataSift Add-Data, text-touch-builder skill

> **The trap this exists to avoid.** clean_first('E A Whitfield') took the first token of length 2 or more, walked past the initials, and greeted people by their SURNAME. The fix is positional: only tokens BEFORE the surname can supply a first name. This bug shipped in two places and was fixed in both.

#### MMS Screenshot Sender

`src/mms_sender.py` &middot; phase 2 &middot; gated

Texts each foreclosure homeowner the actual auction notice image.

**Trigger.** Operator go, per campaign.

**Does.**

- Text goes via the Compose Message modal
- Image goes via the conversation reply box inside main-iframe
- File set on a hidden input, send arrow clicked by bounding box position

**Human checkpoint.**

- PAUSED pre-send. Requires explicit operator GO.

**Outputs.** Sent MMS with proof-of-source image

**Touches.** smrtPhone web app, Playwright, Dropbox

> **The trap this exists to avoid.** smrtPhone has an API for TEXT but not for MMS, which is what forced the browser route. Replies carry no image, so the API is the right transport for conversation and the browser is only for the original screenshot send.

#### Obituary Mail Campaign

`src/agents/autopilot/obituary.py` &middot; phase 2 &middot; live

Works the Obituary list on a clock: holds each record a month, sends one soft letter before month three, then a letter a month to The <Surname> Family until research settles the heirs.

**Trigger.** The obituary_lane stage (agents brain), 09:40 Mon-Fri.

**Does.**

- Holds a new obituary record for a month
- One soft letter before month three, research at three months
- A letter a month to The <Surname> Family until the heirs are known
- Matches each death against the county's probate filings
- Tags a record Obituary 30+ Days, which puts it in the estate call presets

**Human checkpoint.**

- Releases each staged batch of letters

**Outputs.** Validated mail export

**Touches.** DataSift Open API key

> **The trap this exists to avoid.** Never name the list. Foreclosure, probate, inherited, tax, lien: none of those words appear in outreach copy, because the seller should feel found, not targeted.

#### Caller Reputation Monitor

`skills/caller-reputation-monitor` &middot; phase 1 &middot; live

Keeps outbound numbers out of Spam Likely by watching your own call outcomes.

**Trigger.** Daily.

**Does.**

- Monitors every caller ID by answer rate, call length, and short calls
- Runs a warm-up, active, watch, rest, retire lifecycle with dial caps
- Writes an HTML health dashboard and a recommended dial pool

**Human checkpoint.**

- Walks the operator through free carrier registration

**Outputs.** Number health dashboard, Recommended dial pool

**Touches.** smrtPhone, Carrier registries

> **The trap this exists to avoid.** The phone number is the asset. Every autonomy decision in the SMS agent exists to protect it.

#### Sender Pool Manager

`src/sms_agent/sender_pool.py` &middot; phase 2 &middot; gated

Owner-bound number pool so a callback reaches the person who claimed to text.

**Trigger.** Every outbound send.

**Does.**

- 18 numbers at 25 a day, 450 a day total
- Prefers the assigned caller's own numbers
- Sticky number per conversation wins over owner preference
- Quiet hours 8am-9pm recipient-local with up to 30 minutes of wake jitter
- Pins a program to ONE pool; a pinned pool that is missing returns nothing rather than falling back
- Applies per-pool daily caps and per-pool send gaps, so one program's pacing never moves another's

**Human checkpoint.** None. Runs unattended.

**Outputs.** Assigned sender number

**Touches.** smrtPhone, sms_numbers.json

> **The trap this exists to avoid.** THE POOL FELL BACK TO THE SELLER NUMBERS. pool() returned every number in the account when the owner had no pool of their own, so a dispo blast spread across all 24 numbers including the 19 acquisitions lines. Three things break at once: the 10DLC cap is counted per database so the other program's budget is spent invisibly, one number carries two programs, and a callback rings the wrong flow. No numbers is a loud failure; the seller pool is a silent one.

#### Obituary Mail Export

`src/agents/autopilot/obituary.py, src/agents/release.py` &middot; phase 2 &middot; gated

Prints the obituary lane's letters as a file for an outside printer, never through DataSift's own mail, which would print the owner of record's name, and that may be the person who died.

**Trigger.** A staged obituary_mail batch, released by a person (confirm N uploaded once the file has gone to the printer).

**Does.**

- Pulls the ranked records
- Validates deliverable mailing addresses
- Writes the mail-house export

**Human checkpoint.**

- Approves the drop and the spend, and confirms the upload

**Outputs.** Mail export CSV

**Touches.** DataSift Open API key

> **The trap this exists to avoid.** Every row ships a must-verify note. Whether the person who died is the owner of record is NOT verifiable from CRM data, and the spouse-obituary trap is live on every single row: an obituary on the record does not mean the OWNER died.

#### Smarter Contact Reply Agent

`src/sms_agent/sc_inbound.py` &middot; phase 1 &middot; live

Reads every Smarter Contact reply the moment it lands, files the disposition in DataSift and answers the who-is-this questions, so a human only takes the interested owners.

**Trigger.** Smarter Contact reply webhook to /hooks/smartercontact on the Fly box.

**Does.**

- Checks the bearer token, stores the reply in the event log, then claims it once so a retry is never processed twice
- Opt-outs, insults and a bare no are decided by rules before any model reads the text
- Writes phone status, the DNC list, Do Not Market and lead status on every record carrying the number
- Answers who and how questions from fixed pools, once per thread, then hands off
- An interested owner gets NO reply: Slack tags the prospector with a link that opens the thread

**Human checkpoint.**

- Prospector takes every interested owner by phone
- Auto reply and auto label each sit behind their own switch

**Outputs.** DataSift dispositions, Smarter Contact labels and DNC, Slack handoffs

**Touches.** Smarter Contact, DataSift API, Zillow, Slack, Fly.io

> **The trap this exists to avoid.** SMARTER CONTACT LABELS NEVER REACH DATASIFT ON THEIR OWN. Its integration only sends on a manual Export to CRM, so 14 of 17 not-interested records read blank until the agent set the status itself. The record comes from the contact's own APN field, not the phone map, which pointed somewhere else on 9 of 74 threads.

#### Smarter Contact Campaign Builder

`src/smarter_contact_launch.py` &middot; phase 1 &middot; live

Builds the templates and groups and schedules each touch in Smarter Contact, split by time zone and held to the account's approved throughput.

**Trigger.** python src/smarter_contact_launch.py --phase campaign | touch (dry by default; --commit --schedule sends)

**Does.**

- Templates, labels, quick replies and workflows are created and read back by smarter_contact_setup.py
- Groups split by the phone's area code, because the send window runs on the account's Eastern clock
- Follow-ups go out as standard campaigns on audited groups, never as Smarter Contact follow-up drafts
- Refuses more than 6 texts a minute per campaign

**Human checkpoint.**

- Owns the go on every scheduled campaign

**Outputs.** Scheduled Smarter Contact campaigns

**Touches.** Smarter Contact

> **The trap this exists to avoid.** A follow-up draft snapshots its recipients into a hidden group nobody can edit, and Smarter Contact has no call to add a contact to a campaign, so a removal from a sending campaign cannot be undone. Touch 2 and 3 are built as plain campaigns on groups the audit has already cleaned.

#### Pre-Send Audit

`src/smarter_contact_audit.py` &middot; phase 1 &middot; live

Rebuilds who a touch would text from first principles and drops anyone a do-not source says to leave alone.

**Trigger.** python src/smarter_contact_audit.py before every follow-up; smarter_contact_remaining.py before a first touch.

**Does.**

- The previous touch's group minus everyone who replied by text or call
- Checks Smarter Contact suppressions, the agent's suppression table, Sift status, the DNC list, the Do Not Market tag and the registry do-not-call flag
- Checks Zillow agent listings, because Sift's MLS field lags
- Writes the cleaned group the touch phase reads

**Human checkpoint.**

- Reviews the flagged counts before the touch is scheduled

**Outputs.** Audited groups, Flag counts by reason

**Touches.** Smarter Contact, DataSift API, Zillow

> **The trap this exists to avoid.** The first Priority 1 push never filtered Sift status or DNC. The Touch 2 audit flagged 478 of 1,054 recipients (146 sold, 157 not interested, 102 on the do-not-call registry) and every one of them had already received Touch 1.

#### Deliverability Readout

`src/sms_agent/deliverability.py` &middot; phase 1 &middot; live

Answers whether the texts actually reached a handset, per pool and per number, from the raw event log.

**Trigger.** python src/sms_agent/cli.py deliverability [--days 30 --full]

**Does.**

- Reads the receiver's delivery callbacks, never the send path
- Share of sends that got a final carrier verdict
- What the carrier said when it refused
- Whether replies per send are trending down

**Human checkpoint.**

- Decides whether to rest or replace a number

**Outputs.** Verdict by pool and by number

**Touches.** SQLite event log, smrtPhone

> **The trap this exists to avoid.** Sent means handed to the carrier, not delivered. Only delivered and undelivered are verdicts, and until the receiver dedupe fix shipped it kept only the first callback per message, so every rate it reports for that period is a floor.

#### Curative Title Board

`src/agents/autopilot/curative.py` &middot; phase 1 &middot; live

Works every curative house through a five-day call round to the whole heir tree on its own SiftLine board, with the heir story filed on the record. Never texts.

**Trigger.** Autopilot stage curative_pipeline, 02:50, 08:35 and 17:00 on weekdays; houses loaded by curative_setup.py load

**Does.**

- Loads each work-now house: the heirs' confirmed numbers, the story as a PDF, one pinned note, the Curative tag last
- Moves a house to Ready for Marketing once a living heir has a usable number and the PDF is on the record
- Starts at most ten houses a business day and writes one call task per heir each day of the round
- Moves an answered conversation to Heir Engaged; after Day 5 with nobody reached, Exhausted with a call back in 30 days

**Human checkpoint.**

- A caller works the heirs: call 1 is discovery with no price, the offer comes on call 2
- --commit and CURATIVE_ALLOW=1 for every load

**Outputs.** Cards on the Curative Title board, Daily call tasks per heir, One alert when an heir engages

**Touches.** DataSift API, SiftLine, Census geocoder

> **The trap this exists to avoid.** The published API has no route for a board's columns: on an account with only the Open API key they are made by hand once, and their ids are read back from a card's timeline.

### CRM Operations

*Get it into DataSift without silently losing half of it*

9 agents.

#### Upload Orchestrator (division lead)

`src/datasift_api_upload.py` &middot; phase 1 &middot; live

Owns the path from finished CSV to live, tagged, enriched CRM records.

**Trigger.** --upload-datasift on any run.

**Does.**

- Mints a JWT and re-mints every 30 minutes so long runs cannot die on expiry
- Upserts by address so re-runs never duplicate
- Fires enrich and skip trace after upload
- Verifies one record read-back before releasing the file

**Human checkpoint.**

- Always upload one record and read it back first

**Outputs.** Live CRM records

**Touches.** DataSift API, Playwright

> **The trap this exists to avoid.** Four traps that each fail silently. Tags must be an ARRAY or you create one tag literally named the whole comma string. A select field needs the OPTION'S UUID, not its label. Entity owners cannot have a blank first_name, and omitting a key is not the same as sending empty. notes on the property payload returns 200 and is discarded.

#### API Uploader

`src/datasift_api_upload.py` &middot; phase 1 &middot; live

Pushes records entirely over the API, no browser.

**Trigger.** python src/datasift_api_upload.py --commit

**Does.**

- POST /property/ upserts by address
- Custom fields PATCH separately by field uuid
- Notes posted separately from the property payload
- Lists accumulate rather than overwrite

**Human checkpoint.**

- --limit 1 verification run is mandatory

**Outputs.** Created and updated records

**Touches.** DataSift internal API

> **The trap this exists to avoid.** The Open API key CANNOT do this job. Custom fields do not exist anywhere in its 93-route surface and every write 401s. Only the minted user JWT reaches /api/internal/ where they do.

#### Schema Setup

`src/datasift_schema_setup.py` &middot; phase 1 &middot; live

Creates custom fields, select options, and lists. Idempotent, dry-run by default.

**Trigger.** python src/datasift_schema_setup.py --commit

**Does.**

- Creates the field structure
- Select fields require options in the same POST
- Safe to re-run

**Human checkpoint.** None. Runs unattended.

**Outputs.** CRM schema

**Touches.** DataSift Open API key

> **The trap this exists to avoid.** Dry run by default is the right posture for anything that mutates an account's schema. Creating a select custom field REQUIRES its options in the same POST.

#### Upload Wizard Driver

`src/datasift_uploader.py` &middot; phase 1 &middot; live

Drives the 5-step browser upload wizard when the API path will not do.

**Trigger.** Legacy or wizard-only flows.

**Does.**

- Setup, tags, upload file, map columns, review and finish
- Core address fields auto-map; tags, lists, and custom fields need manual mapping

**Human checkpoint.**

- Watches the column mapping step

**Outputs.** Uploaded list

**Touches.** Playwright, DataSift web app

> **The trap this exists to avoid.** Only core address fields reliably auto-map. Tags, Lists, and every enrichment column routinely stay unmapped in step 4, which is exactly how you upload 2,500 records that attach to nothing.

#### Preset Manager

`src/datasift_uploader.py, src/niche_sequential.py` &middot; phase 1 &middot; live

Discovers and updates the filter presets that drive sequential marketing through the web app. For building the whole preset system in a new account, Account Blueprint Apply does it over the API with a read-back per preset.

**Trigger.** manage-presets --all

**Does.**

- Opens the filter panel, scrolls to the bottom, expands Filter Presets
- Applies the Sold exclusion across all presets
- Saves with overwrite confirmation

**Human checkpoint.** None. Runs unattended.

**Outputs.** Updated presets

**Touches.** Playwright, DataSift web app

> **The trap this exists to avoid.** The filter panel is a scrollable div, not the viewport, so Playwright's scroll_into_view_if_needed does nothing. You need JS scrollIntoView. And the Beamer NPS iframe blocks ALL pointer events globally until you remove it from the DOM.

#### Sequence Builder

`src/sequence_templates.py` &middot; phase 1 &middot; live

Builds the 26 TCA sequence templates via drag and drop. For cloning the live sequences into a new account, Account Blueprint Apply creates them over the API with board columns and task presets re-linked.

**Trigger.** create-sold-sequence, or sequence template deployment.

**Does.**

- Trigger, condition, then actions
- Slow mouse drag in 20 incremental steps because cards are draggable=false
- Duplicate name detection retries with a V2 suffix

**Human checkpoint.** None. Runs unattended.

**Outputs.** Live sequences

**Touches.** Playwright, React DnD

> **The trap this exists to avoid.** Cards carry draggable=false so Playwright's native drag will not work. Mouse down, 20 incremental moves at 50ms, mouse up, with 500ms pauses between phases.

#### SiftMap Sold Tagger

`src/datasift_uploader.py` &middot; phase 1 &middot; live

Tags sold properties so they drop out of active marketing.

**Trigger.** manage-sold --months-back 12

**Does.**

- Searches by city, not county
- Adds records with tags
- Sold Property Cleanup sequence fires on the tag

**Human checkpoint.** None. Runs unattended.

**Outputs.** Tagged sold records

**Touches.** Playwright, SiftMap

> **The trap this exists to avoid.** Known limitation, stated out loud: SiftMap filters set values visually but do not trigger a React re-query, so only the 3 to 5 sidebar-visible properties get added per run.

#### Account Blueprint Export

`src/account_blueprint/export.py` &middot; phase 1 &middot; live

Reads the reference account live and writes its whole operating structure to one portable, uuid-free JSON: preset folders and presets, statuses, lists, tags, custom fields, task presets, boards, sequences, SiftMap presets.

**Trigger.** python src/clone_account.py --phase export

**Does.**

- Reads every family through the Open API key, falling back per family to a staff JWT
- Translates every uuid to a title reference by meaning first, then sniffs whatever is left so no unknown field can smuggle a uuid out
- Replaces send-sms and send-email actions with a manual marker, drops stale timestamps, prunes 236 tags to the 21 the system uses
- Refuses its own output on any uuid, phone number or email left in the file

**Human checkpoint.** None. Runs unattended.

**Outputs.** output/blueprints/<label>_<date>.json, the blueprint shipped inside the account-blueprint skill

**Touches.** DataSift internal API, Open API key, map.reisift.io

> **The trap this exists to avoid.** The user listing returns a FLAT ARRAY, not {results}. The previous mirror did r.get('results') on it, swallowed the AttributeError, and shipped an empty user index, so every caller-queue preset in the staging account pointed at the wrong human for a month and nobody saw it. Also: a saved preset stores relative date windows the records search rejects, so a count off the saved filter is an upper bound and is labelled that way.

#### Account Blueprint Apply

`src/account_blueprint/apply.py` &middot; phase 1 &middot; live

Builds any DataSift account in the reference account's structure from the blueprint, in dependency order, with a read-back on every object and a report naming every gap. Stdlib only, so a community member runs it on their own account with their own login.

**Trigger.** python src/clone_account.py --phase plan | apply --commit | verify

**Does.**

- Gate: token email must match the target, its account must differ from the blueprint's source, a live read must agree, or exit 3 before the first write
- Statuses, lists, tags, custom fields, task presets, boards, presets, sequences, SiftMap, each read back and compared before the next family resolves against it
- A preset with any unresolvable reference is refused, never narrowed; a sequence whose trigger points at a missing column is skipped
- First object on a never-used create route is probed and read back before the batch; SiftMap presets land with auto-add OFF
- verify re-lists every family and counts records per preset, naming the empty tag when a preset matches nothing

**Human checkpoint.**

- Runs plan and reads the configure-by-hand list before --commit
- Re-adds SMS and email actions with their own integration
- Sets the assignees the source named by first name

**Outputs.** Live account structure, apply_<target>_<time>.md and .json report, resumable state file

**Touches.** DataSift internal API, target JWT or email + password, map.reisift.io

> **The trap this exists to avoid.** Ready to Call minus its Priority 1 gate is every record with a phone: a different population wearing the same name. So a dropped reference refuses the preset rather than creating a narrower one. The live staging-account run then taught four server rules in a row: a task preset takes exactly one assignee key with the other two absent, create-task-by-preset requires a fresh end_of_day, and list and column titles are unique ignoring case and whitespace ('Arrests ' with a trailing space collided with 'Arrests'). Every one failed loudly only because each create is read back.

### Market Intelligence

*Where to spend the next marketing dollar*

10 agents.

#### Market Analyzer (division lead)

`src/market_analyzer.py` &middot; phase 1 &middot; live

Six-factor weighted zip scoring with letter grades and budget allocation.

**Trigger.** After a market finder extraction.

**Does.**

- Distress 30, Value 20, Equity 15, Tax Delinquency 15, Competition 10, DOM 10
- Grades A through D
- Allocates budget across the top zips

**Human checkpoint.**

- Operator sets the budget

**Outputs.** Scored zip list, Budget allocation

**Touches.** market_analyzer.py

> **The trap this exists to avoid.** Weights are set from measured distribution, not intuition. Weighting a near-constant variable produces a ranking with no spread, which looks rigorous and tells you nothing.

#### Market Finder Extractor

`src/extract_market_finder.py` &middot; phase 1 &middot; live

Pulls every zip and neighborhood row out of DataSift Market Finder.

**Trigger.** python src/extract_market_finder.py

**Does.**

- Selects state and county via InputMultiSearch
- Paginates all pages at 20 rows each
- Extracts the county summary panel via regex

**Human checkpoint.** None. Runs unattended.

**Outputs.** Market finder JSON

**Touches.** Playwright, DataSift Market Finder

> **The trap this exists to avoid.** There is no HTML table element. The data table is entirely div-based styled-components, so searching for tr or td finds nothing. It is pagination, not infinite scroll, and pagination controls sit below the viewport until you scroll the body container.

#### County Market Report Generator

`src/county_market_report.py` &middot; phase 1 &middot; live

Merges a Market Finder extraction with a public-data bundle into a 7-sheet county research workbook. County-agnostic.

**Trigger.** After extraction and scoring.

**Does.**

- Blends Sift data with BLS, Census, Zillow, Redfin, FBI crime data
- Renders 7 branded sheets

**Human checkpoint.** None. Runs unattended.

**Outputs.** 7-sheet market report

**Touches.** openpyxl, Public data sources

> **The trap this exists to avoid.** Sheets 4, 5 and 6 (Economic, Crime, Recommendations) are FULLY populated rather than placeholders, which is the difference between a report someone acts on and a template someone files. Lived in a gitignored output/ directory until 2026-08-17, where it was one cleanup away from being lost.

#### Obituary Opportunity Ranker

`src/obituary_opportunity.py` &middot; phase 1 &middot; live

Turns the obituary list into a lean-budget call order.

**Trigger.** python src/obituary_opportunity.py

**Does.**

- Pulls detail and custom fields, applies gates, scores six weighted components
- Gates: under 3 months since death, already sold, dead statuses, upside down, over buy box
- Renders a branded 6-sheet Excel

**Human checkpoint.**

- Every row ships a Must Verify note

**Outputs.** Ranked call order workbook

**Touches.** DataSift API, openpyxl

> **The trap this exists to avoid.** Total Delinquency is liens PLUS taxes. Reading it as the tax figure double counts the lien and inflates exactly the records the model exists to surface. It put a lien-only record at rank 1 before the fix. Also: gate on lead status, not just on sold, or a not_interested record tops your ranking.

#### Dream 100 Ranker

`src/dream100.py` &middot; phase 1 &middot; live

Ranks the driving-for-dollars top 3,000 by opportunity size and puts the hundred biggest on a CRM list.

**Trigger.** python src/dream100.py --phase pull | build | attach

**Does.**

- Joins the visual distress rank, the full CRM record and the lists the account attached
- Scores deal size 35, condition 20, investor 20, evidence 15, reach 10
- Gates dead statuses, buyers, MLS listings, upside down and anything outside the buy box
- Attaches the Dream 100 list and tag with a read-back

**Human checkpoint.**

- Works the list owner by owner

**Outputs.** Workbook with a Portfolio owners sheet, Dream 100 list and tag

**Touches.** DataSift API

> **The trap this exists to avoid.** The biggest finding is the Portfolio owners sheet, not the ranking. 194 owners hold two or more of the 3,000 and the top one holds 22. One conversation there is worth more than a dozen single rows, and a per-property score cannot see it.

#### D4D Call List

`src/d4d_call_list.py` &middot; phase 1 &middot; live

Turns the visual distress ranking into a dialer-ready list: every row a record, skip traced, every number scored and written back.

**Trigger.** python src/d4d_call_list.py --phase cohort | pull | skiptrace | harvest | score | writeback | export | qa

**Does.**

- The top N of the visual distress ranking becomes the cohort
- Pulls missing records in by id, which skip traces them on the unlimited plan
- Trestle scores every unscored number
- Writes tiers onto the CRM phones and exports a callable file and a no-phone file

**Human checkpoint.**

- --commit to spend; one record is read back before the rest

**Outputs.** Callable CSV, No-phone CSV, Tiered CRM phones

**Touches.** DataSift API, SiftMap, Trestle, Visual distress model

> **The trap this exists to avoid.** Pulling a record in by id skip traces it on its own, so the browser skip trace wizard was never needed. It was also broken: its list filter no longer matched, so it would have skip traced the whole account. That run was stopped at the Send To menu before it submitted.

#### Visual Distress Scorer

`src/visual_distress_api.py` &middot; phase 1 &middot; live

Scores how run down each house looks from the street with DataSift's own Visual Distress model, on the account's Open API key: driving for dollars without the driving.

**Trigger.** python src/visual_distress_api.py status | quote | run --commit --approve N | watch | collect | report | record; the visual_distress stage weekly; ask Atlas in Slack

**Does.**

- Picks the records by list, tag or saved preset, single family only, and leaves out anything analysed in the last year, scored or not
- Quotes the run for free, then starts it only on the exact approved count; every job carries expected_count
- Watches the visual_distress activity: scored, no Street View, not a house
- Reads the scores back from search rows and the full result (nine parts, photo checks, photo date, Street View link) for the top ones
- Writes a ranked workbook; presets filter the score directly, and the D4D call list builds its cohort from it (--source api)

**Human checkpoint.**

- --commit and --approve with the count the quote showed; --max-usd when the quote is above $0

**Outputs.** visual_distress_score on every scored record, Ranked CSV and workbook with photo dates and Street View links

**Touches.** DataSift API, DataSift Visual Distress model

> **The trap this exists to avoid.** Every record a run takes is charged, including the ones with no Street View and the ones that are not a house, so the default is single family and nothing analysed in the last year is sent again. The analysis date is a filter only (it is on neither the record nor the search row), and the full result route answers only for runs made after it shipped: a 404 means no full result, never a clean house.

#### Doors Per Deal Ladder Pull

`src/knox_blount_top15k.py, src/franklin_top30k.py` &middot; phase 1 &middot; retired

RETIRED 2026-11-24. Walked a county's market share ladder rung by rung and pulled the top N records into one account: the October Knox and Blount and September Franklin one-off pulls.

**Trigger.** python src/knox_blount_top15k.py or python src/franklin_top30k.py

**Does.**

- Reads the County List Playbook ladder in its own work order
- Each rung counts only the records the rungs above did not already reach
- Re-sizes every rung under the buy box and dedupes
- Stops at the target count and pulls by id

**Human checkpoint.**

- Picks the account and the target count

**Outputs.** Records in the account, Calling agency export

**Touches.** County List Playbook, SiftMap, DataSift API

> **The trap this exists to avoid.** Retired because it ran on the team's own accounts and the properties index only. Agency Test Pools (ai_pools.py --rank ladder) walks the same ladder on any account's own key. Kept for its lesson: the read-back probe must be a record NEW to the account, since an existing one reads as saved before the async job attaches the list.

#### Agency Test Pools

`src/ai_pools.py, src/pull_by_ids.py, src/agency_call_list.py, src/agency_rules.py` &middot; phase 1 &middot; live

Builds ranked, buy-boxed, non-overlapping record pools from SiftMap's search on the account's own key and hands a calling agency one row per owner.

**Trigger.** python src/ai_pools.py --county "<County, ST>" --pool investor:<count> [--pool realtor:<count>], then pull_by_ids.py and agency_call_list.py

**Does.**

- Ranks by the investor or realtor AI score one point at a time, or by the county's Doors per Deal ladder
- Buy box: single family, the value band, not listed, no sale since a date, no company owner
- Two pools never share a house: each goes where it ranks higher
- pull_by_ids.py prices the pull on DataSift's published quote, then pulls it in by id
- agency_call_list.py builds one row per owner with only the numbers the CRM has not ruled out

**Human checkpoint.**

- Picks the market, the pool size and the account

**Outputs.** Pools in the account, Calling agency call list

**Touches.** SiftMap search, DataSift Open API key

> **The trap this exists to avoid.** Search rows carry no AI score, so each score point is its own filter, proven by count; and the scores are a per-county add-on, so a county the account cannot see is said so at the start instead of reading as an empty market. No Trestle and no do-not-call scrub on purpose: the agency scrubs the registry and litigators itself.

#### Buildable Lot Finder

`src/vacant_land.py, src/agents/workflows/buildable_lots.py` &middot; phase 2 &middot; live

Finds every vacant lot of 0.20 to 2.00 acres in a county, screens out what cannot carry a house, prices an offer band and writes the mail plan.

**Trigger.** Ask Atlas in Slack (buildable_lots), or python src/vacant_land.py --phase all

**Does.**

- County GIS is the truth for the parcel, SiftMap for the land rows and distress
- Screens built-on, landlocked, floodplain, slivers, steep and non-residential lots
- Reads slope and low spots from USGS 3DEP lidar
- Owners come from the account's own records, never a SiftMap detail pull
- Prices off real lot sales in the same township and size band
- Runs in the background on the box and posts the files to the thread

**Human checkpoint.**

- The pull into the account goes through list_pull: quoted first, pulled only on an approved count on a live box

**Outputs.** Buildable lots workbook, Mail list CSV, Pull list CSV

**Touches.** County GIS, SiftMap, USGS 3DEP, DataSift API

> **The trap this exists to avoid.** The county's vacant class lags construction. 2,185 vacant-class sales over 36 months had a median of $590,000 at 7.5 times land value: they were new houses. Built-on is read from the dwelling year, the sale price against land value, and recent permits.

### Coaching & Performance

*Grade the humans and the agents on the same rubric*

8 agents.

#### Call Coaching Engine (division lead)

`src/call_coaching/` &middot; phase 1 &middot; live

Pulls real recordings, transcribes with tonality, routes to three grading rubrics.

**Trigger.** Weekly, or on demand per caller.

**Does.**

- Pull calls over the minimum duration that have a recording
- Transcribe with delivery notes, then triage into a pipeline
- Route to cold call, lead manager, or closer rubric
- Write per-call reports and per-caller scorecards

**Human checkpoint.**

- Coach reviews scorecards with the caller

**Outputs.** Coaching reports, Scorecards, Excel workbook

**Touches.** smrtPhone, OpenRouter Gemini, Claude

> **The trap this exists to avoid.** Voicemails and wrong numbers are never scored. Short calls get their own scale, because grading a 40-second wrong number against a full discovery rubric produces a meaningless zero.

#### Call Puller

`src/call_coaching/pull_calls.py` &middot; phase 1 &middot; live

Fetches the call log and downloads recordings.

**Trigger.** Start of a coaching run.

**Does.**

- POST /logs/calls/filtered as a DataTables form with a cookie session
- Filters by minimum seconds and presence of a recording
- Downloads MP3s from the direct recording URL

**Human checkpoint.**

- Session expiry means re-running the login script

**Outputs.** Call metadata, MP3 recordings

**Touches.** smrtPhone web session

> **The trap this exists to avoid.** Recording URLs on rec.smrtphone.io are public once known, no auth. The call log itself needs the cookie session, and an expired session exits 2 rather than returning an empty list.

#### Transcription & Triage

`src/call_coaching/transcribe.py` &middot; phase 1 &middot; live

Two passes: diarized transcript with delivery notes, then strict-JSON triage.

**Trigger.** Each downloaded recording.

**Does.**

- Pass 1: audio to diarized transcript with bracketed delivery notes and a pace, tone, talk-balance summary
- Pass 2: text to strict JSON, call type, pipeline, worth_grading
- Groups the review queue by pipeline

**Human checkpoint.** None. Runs unattended.

**Outputs.** Transcripts, review_queue.json

**Touches.** OpenRouter, Gemini 2.5 Flash

> **The trap this exists to avoid.** AGENT and SELLER labels are decided by CONTENT with the caller name as anchor. On a callback the labels otherwise swap, and every downstream grade is then assigned to the wrong person.

#### Cold Call Coach

`skills/cold-call-coach` &middot; phase 1 &middot; live

Grades opener, motivation probing, objection handling, tonality, close.

**Trigger.** Transcripts triaged to the cold_call pipeline.

**Does.**

- Scores against the cold-calling rubric
- Calibration examples keep reliability inside 3 points
- JSON score footer per call

**Human checkpoint.**

- Coach delivers the feedback

**Outputs.** Per-call report, Caller scorecard

**Touches.** Claude, DataSift Call Playbook

> **The trap this exists to avoid.** Measured reliability is stated as plus or minus 3 points. A grading rubric that will not state its own error bar is not a measurement, it is an opinion.

#### Lead Manager Coach

`skills/lead-manager-coach` &middot; phase 1 &middot; live

Grades the four pillars, roadblocks, no-ladder, and next-action discipline.

**Trigger.** Transcripts triaged to lead_management.

**Does.**

- Scores qualification: condition, timeline, motivation, price
- Call quality only, no CRM hygiene scoring

**Human checkpoint.**

- Coach delivers the feedback

**Outputs.** Per-call report, Scorecard

**Touches.** Claude, LEAD-M_1.MD

> **The trap this exists to avoid.** Deliberately excludes CRM hygiene. Mixing 'did you update the record' into a call-quality score hides whether the person can actually run a conversation.

#### Closer Coach

`skills/closer-coach` &middot; phase 1 &middot; live

Grades the money conversation, the three-option offer stack, and commitment locking.

**Trigger.** Transcripts triaged to closing.

**Does.**

- Discovery deepening
- Offer presentation
- Objection frameworks
- Negotiation timeline reports

**Human checkpoint.**

- Coach delivers the feedback

**Outputs.** Per-call report, Scorecard

**Touches.** Claude, DataSift Call Playbook

> **The trap this exists to avoid.** The flywheel worth building next: point these same three rubrics at the SMS agent's own threads, so the texter is graded exactly like the humans.

#### KPI Engine

`skills/kpi-engine` &middot; phase 1 &middot; live

Activity-log pull and funnel pacing straight from the account.

**Trigger.** Daily or weekly.

**Does.**

- Pulls the activity log with its own JWT
- Three distinct rates, lead counting including new_lead statuses
- Funnel pacing from dials to correct to leads to appointments to contracts
- Credits every new lead to a source: a caller, texts, a call-in, the autopilot or DataSift automation
- Writes the KPI Google Sheet three times a weekday: scoreboard, texts, goals with pace
- Outputs markdown, CSV, Excel, or Slack

**Human checkpoint.**

- Benchmarks are baselines to tune per operation, not targets

**Outputs.** KPI report, KPI Google Sheet, Slack digest

**Touches.** DataSift API, Google Sheets, Slack

> **The trap this exists to avoid.** Benchmarks ship as tune-per-operation baselines. Publishing someone else's conversion rate as a target is how you get a team optimizing for a number that never applied to them.

#### Playbook Creator

`skills/playbook-creator` &middot; phase 1 &middot; live

Turns a narrated screen recording or transcript into an SOP, a playbook, or a Scribe-style step guide, with real screenshots and an agent-executable .sop.md twin.

**Trigger.** Any repeatable process worth documenting. Best input: a narrated screen recording.

**Does.**

- Video to transcript + actions + judgment (transcribe_video.py, OpenRouter Gemini)
- Frames extracted at action timestamps become the real screenshots
- Mermaid flowcharts, decision trees, Scribe-style step format
- Agent twin: RFC 2119 constraints, validated .sop.md, served from sops/ as a slash prompt
- Seven-node chart limit, 5th grade reading level

**Human checkpoint.**

- Operator records the walkthrough and narrates the decisions
- Verify frames and blur customer data before sharing

**Outputs.** Word doc SOP with embedded screenshots, Agent-executable .sop.md, Process maps

**Touches.** ffmpeg, OpenRouter (optional), Mermaid, docx, validate_sop.py

> **The trap this exists to avoid.** Seven nodes per chart and a 5th grade reading level are hard limits, not style preferences. An SOP nobody can follow at 7am is not an SOP.

### Sphere of Influence

*Reverse-search a realtor's own contact export into a scored homeowner call list.*

6 agents.

#### SOI Pipeline (division lead)

`src/soi_intake.py` &middot; phase 2 &middot; retired

Turns name-and-email-only contact exports into confirmed metro homeowners ranked by Realtor AI score.

**Trigger.** A realtor hands over a Facebook or LinkedIn contact export.

**Does.**

- Normalize and dedupe the roster
- Join against free county owner rolls
- Pay to resolve only the misses
- Score the confirmed homeowners

**Human checkpoint.**

- Decides the call order and makes the calls

**Outputs.** soi_priority_list.csv

**Touches.** SQLite, Enformion, SiftMap

> **The trap this exists to avoid.** First live run: 848 raw rows to 728 unique people to 222 confirmed metro homeowners to 191 scored. The distribution is steep, one at 95+, six in the 80s, so the 95+ bar isolates a real call list rather than a third of the sphere.

#### Contact Intake

`src/soi_intake.py` &middot; phase 2 &middot; retired

Normalizes and dedupes the raw social exports.

**Trigger.** python src/soi_intake.py

**Does.**

- Normalizes names and emails
- Dedupes across sources
- Flags real-estate-industry domains as referral partners, not sphere

**Human checkpoint.** None. Runs unattended.

**Outputs.** soi_contacts_normalized.csv

**Touches.** stdlib

> **The trap this exists to avoid.** 27 contacts on the live run were kw.com, mortgage or title domains. Those are referral partners, not homeowner sphere, and scoring them as leads pollutes the call list.

#### County Owner Pull

`src/soi_county_pull.py, src/soi_owner_db.py` &middot; phase 2 &middot; retired

Pulls the owner rolls for the whole metro, free.

**Trigger.** python src/soi_county_pull.py then soi_owner_db.py

**Does.**

- Franklin from the open file server
- Fairfield from the nightly CAMA dump
- Four more counties from open ArcGIS layers
- Loads 811,146 rows into SQLite

**Human checkpoint.** None. Runs unattended.

**Outputs.** output/soi/owners.db

**Touches.** ArcGIS, SQLite

> **The trap this exists to avoid.** The whole Columbus metro is free data and costs $0. Two traps: Franklin's newer-looking tab-delimited appraisal extract has NO owner fields at all, and the Parcel_CSV folder path is stale on purpose, so check the Last-Modified header rather than the path. The vendor search UIs are bot-walled and never needed.

#### Owner Name Join

`src/soi_owner_match.py` &middot; phase 2 &middot; retired

Matches roster people to deeds.

**Trigger.** python src/soi_owner_match.py

**Does.**

- Handles LAST FIRST M deed order and co-owner ampersands
- Strips credentials from LinkedIn surnames
- Searches the Facebook middle token as a maiden name
- Boosts a household pair when two contacts hit the same deed

**Human checkpoint.**

- Reviews ambiguous same-name groups

**Outputs.** soi_owner_matches.csv

**Touches.** owners.db

> **The trap this exists to avoid.** owner_occupied compares mailing address key to situs address key. Do NOT fall back to Franklin's OWNER_ADD1: it sometimes echoes the situs and false-flagged a Texas absentee as owner-occupied.

#### Enformion Resolver

`src/soi_enformion.py` &middot; phase 2 &middot; retired

Pays to resolve only the roster misses.

**Trigger.** python src/soi_enformion.py, about $0.10 per match

**Does.**

- Anchors Person Search on name plus the metro city and state
- Matches the response emails against the contact's exported email
- Cross-checks each resolved address back against owners.db

**Human checkpoint.**

- Approves the spend

**Outputs.** soi_enformion_resolved.json

**Touches.** Enformion Person Search

> **The trap this exists to avoid.** EMAIL is the verifier. An exact email hit grounds identity with no address needed; name-only matches are kept but flagged. emailAddresses is a list of DICTS with .emailAddress inside, not a list of strings. Misses are free.

#### Realtor Score Enrichment

`src/soi_enrich.py` &middot; phase 2 &middot; retired

Attaches the Realtor AI score to each confirmed homeowner.

**Trigger.** python src/soi_enrich.py

**Does.**

- Autocomplete then get_detail per matched address
- Requires a token overlap between the deed owner and SiftMap owner_info before trusting the row
- Carries equity, mortgage, portfolio count and both investor scores

**Human checkpoint.**

- Calls the 95+ list

**Outputs.** soi_priority_list.csv

**Touches.** SiftMap

> **The trap this exists to avoid.** realtor_score off SiftMap get_detail IS the Realtor AI score, and 95+ is a priority call. 8 rows were flagged rather than trusted because the deed owner and SiftMap owner did not overlap. Renters are kept on their own track as future first-time buyers.

### Inbound and Local Search

*Sellers find you: local search, paid ads, content, and every lead answered in minutes*

42 agents.

#### Inbound Director (Nova) (division lead)

`team/inbound/CLAUDE.md, src/inbound/roi.py` &middot; phase 2 &middot; gated

Runs inbound as one system: every lead from a form, an ad, a map listing or a call credited to its channel and called in minutes, and every channel judged on cost per contract.

**Trigger.** A seller raises a hand anywhere, or the owner asks Nova in Slack.

**Does.**

- Credits each lead to its channel by its strongest evidence
- Watches speed to lead
- Reports cost per lead, contract and deal by channel
- Plans the budget from the break-even cost per lead

**Human checkpoint.**

- Approves any channel, budget or tracking change

**Outputs.** Inbound scoreboard, Budget plan

**Touches.** Slack, DataSift, inbound history

> **The trap this exists to avoid.** Judge channels on contracts and closed deals in the CRM, never on the ad platform's own conversion counts.

#### Inbound Lead Desk

`src/agents/workflows/inbound_lead.py, src/inbound/intake.py, src/inbound/leadform.py` &middot; phase 2 &middot; gated

Turns any inbound lead (website form, Meta lead ad, Google lead form, tracked call) into one standard lead, matched to the record and credited to its channel with the evidence kept.

**Trigger.** A delivery at the brain's inbound hook, or Nova asked to test one.

**Does.**

- Normalizes the payload
- Dedupes the person
- Credits the channel (click id, tracking number, UTM, referrer, what they said)
- On a live box writes the record, the Inbound list, tags, New Lead and the lead manager
- Tells the sales channel to call now

**Human checkpoint.**

- Calls the seller within 5 minutes

**Outputs.** DataSift record, Lead in the inbound log, Sales alert

**Touches.** FastAPI hook, DataSift Open API, Meta lead retrieval

> **The trap this exists to avoid.** A ticked box without the consent words is not consent to text: the lead is called by hand until the words are kept.

#### Inbound Speed-to-Lead Watch

`src/agents/autopilot/inbound_nova.py` &middot; phase 2 &middot; gated

Alerts the sales channel when an inbound lead has waited past the target with no call.

**Trigger.** Every 15 minutes in business hours.

**Does.**

- Reads inbound leads received today
- Checks the call log copy for a call after each
- Raises one alert per waiting lead

**Human checkpoint.**

- Calls the seller

**Outputs.** Sales alert

**Touches.** Activity log copy

> **The trap this exists to avoid.** The alert names the first name, street and channel, never the phone number.

#### Weekly Inbound Scoreboard

`src/agents/workflows/inbound_report.py, src/agents/autopilot/inbound_nova.py` &middot; phase 2 &middot; gated

Leads by channel, spend, cost per lead, appointments, contracts and deals, speed to lead, and the map, review and site trends, every Monday.

**Trigger.** Mondays, or Nova asked in Slack.

**Does.**

- Reads the inbound log and the ad spend snapshots
- Rolls up cost per stage by channel
- Adds the trends from the rank grids, reviews and site checks

**Human checkpoint.**

- Reads it

**Outputs.** Scoreboard post

**Touches.** inbound history

> **The trap this exists to avoid.** A channel with too few leads or contracts is reported, never judged.

#### Channel ROI and Budget

`src/agents/workflows/channel_roi.py, src/agents/workflows/budget_plan.py, src/inbound/roi.py` &middot; phase 2 &middot; gated

Cost per lead, appointment, contract and deal by channel, and a monthly budget split from the break-even cost per lead.

**Trigger.** Nova asked in Slack.

**Does.**

- Joins credited leads with spend
- Works the break-even cost per lead (fee x lead-to-contract x contract-to-close)
- Recommends where the next dollar goes

**Human checkpoint.**

- Decides the budget

**Outputs.** ROI table, Budget plan

**Touches.** inbound history

> **The trap this exists to avoid.** Needs 20 leads or 2 contracts on a channel before it judges it.

#### Inbound Setup Doctor

`src/agents/workflows/inbound_doctor.py, src/inbound/profile.py` &middot; phase 2 &middot; gated

Says what the inbound team can and cannot do on this install: the profile, every connection, the switches, and what each missing piece blocks.

**Trigger.** Nova asked in Slack.

**Does.**

- Reads the business profile
- Checks each key and sign-in
- Lists the fixes in order

**Human checkpoint.**

- Supplies the keys

**Outputs.** Setup checklist

**Touches.** Profile, Settings

> **The trap this exists to avoid.** The invented example profile never reaches a real account.

#### Landing Page Brief and Audit

`src/agents/workflows/landing_brief.py, src/inbound/landing.py` &middot; phase 2 &middot; gated

Checks or plans a seller landing page on the seller page rubric: message match, the form, consent, proof, the Equal Housing Opportunity line, speed and structured data.

**Trigger.** Nova asked with a URL or a topic.

**Does.**

- Crawls the page
- Scores it on the rubric
- Lists the fixes in order
- Drafts a brief for a new page

**Human checkpoint.**

- Builds or edits the page

**Outputs.** Rubric score, Page brief

**Touches.** Site crawler, PageSpeed

> **The trap this exists to avoid.** A form with no consent words beside the phone field fails, however good the page.

#### Site Brief

`src/agents/workflows/site_brief.py, src/inbound/brief.py, src/inbound/drafts.py` &middot; phase 2 &middot; gated

Keeps one record of what the business is: what it does, where it works, its offer and what it never promises, its proof with a source for every fact, its voice and what it never says, and the seller situations it serves; every model draft gets the part that fits its job.

**Trigger.** Nova asked in Slack (site_brief), with any Fact: or Story: lines.

**Does.**

- Reads the profile and up to 12 pages of the business's own site
- Keeps plain statements and the owner's own lines, each with its source
- Leaves out marketing claims, dollar figures and contact details, and names them
- Turns what is missing into questions for the owner

**Human checkpoint.**

- Answers the owner's questions with Fact: lines
- Gives a real closing story with the seller's written permission

**Outputs.** Business brief (markdown and JSON), The brief block in every draft

**Touches.** Profile, Site crawler, inbound history

> **The trap this exists to avoid.** A number comes only from the owner or the profile: a founded year read on the site waits for the owner to confirm it.

#### Google Ads Builder

`src/agents/workflows/ppc_plan.py, src/agents/workflows/keyword_plan.py, src/inbound/keywords.py, src/inbound/adsexport.py` &middot; phase 2 &middot; gated

A Google search campaign for the service area: keyword groups by seller intent, the negative list, a checked responsive search ad per group, as a Google Ads Editor file with everything paused.

**Trigger.** Penn asked in Slack.

**Does.**

- Builds the keyword universe by place and intent
- Adds the negative list
- Writes and checks every headline and description
- Writes the Editor CSV, paused

**Human checkpoint.**

- Imports and reviews in Google Ads Editor
- Turns it on

**Outputs.** Editor CSV, Campaign summary

**Touches.** Google Ads Editor, Keyword Planner (optional)

> **The trap this exists to avoid.** Phrase negatives, never a bare 'realtor', or 'sell my house without a realtor' is blocked.

#### Meta Ads Builder

`src/agents/workflows/meta_plan.py, src/inbound/metaspec.py, src/inbound/avatars.py` &middot; phase 2 &middot; gated

A Meta campaign for seller leads in the Housing special ad category, built from micro setups: one ad set at $50 a day per seller avatar, its callout in the first line and the first five seconds, the lead form with the address first, the ladder a winner climbs and what to film.

**Trigger.** Penn asked in Slack.

**Does.**

- Declares the Housing category
- Fills the micro setups in avatar launch order, a control at three or more
- Designs the lead form with the address first
- Sets the ladder and the judging rules

**Human checkpoint.**

- Films each version
- Builds it paused in Ads Manager
- Turns it on

**Outputs.** Campaign spec, Copy, What to film

**Touches.** Meta Marketing API (optional)

> **The trap this exists to avoid.** Copy never asserts the reader's situation ('Behind on payments?'): the first line names the house, and a version changes only the callout and one visual.

#### Seller Avatars

`src/agents/workflows/seller_avatars.py, src/inbound/avatars.py` &middot; phase 2 &middot; gated

The seven seller avatars ranked for the market (anything about a death is the inherited one; expired listings and FSBO are left out), each with its Meta callout and visual, its Google ad group and keywords, its page and its call opener.

**Trigger.** Penn asked in Slack.

**Does.**

- Ranks the avatars from the seller seed or the default order
- Gives each avatar's words for Meta, Google, the page and the call
- Writes every card as a page and a CSV

**Human checkpoint.**

- Picks which avatars to film first

**Outputs.** Avatar cards, Launch order

**Touches.** inbound history

> **The trap this exists to avoid.** An avatar is named by the house and what the owner is doing with it, never by money, health, age, marriage or a death: that is why 11 seller types run as 8.

#### Seller Seed

`src/agents/workflows/seller_seed.py, src/inbound/sellerseed.py` &middot; phase 2 &middot; gated

Who sold houses to investors in this market, read from the deeds: each avatar's share and the launch order, plus an opt-in paid list of past sellers for a Meta audience.

**Trigger.** Penn asked in Slack.

**Does.**

- Counts investor purchases by type
- Reads a capped sample of deeds
- Types each seller and signs the avatars
- Quotes, then traces only on a live box with a cap

**Human checkpoint.**

- Asks for the trace with a cap
- Releases the Meta upload

**Outputs.** Avatar shares, Hashed seed file

**Touches.** SiftMap, SmartSkip, Trestle Real Contact

> **The trap this exists to avoid.** Never a lookalike and never Google: Housing allows no lookalike, and Customer Match takes first-party data only.

#### Meta Audiences

`src/agents/autopilot/inbound_audience.py, src/inbound/metaaudience.py` &middot; phase 2 &middot; gated

The install's own Top 1,000 prospects as a hashed Meta customer list each month, with every sensitive list left out, staged for a person to upload.

**Trigger.** Monthly, the 4th.

**Does.**

- Reads the Top 1000 records
- Leaves out holds, companies and sensitive lists or tags
- Hashes and stages one batch
- Checks every record again at release

**Human checkpoint.**

- Releases the upload

**Outputs.** Meta custom audience

**Touches.** Meta Marketing API

> **The trap this exists to avoid.** An owner with any house on a foreclosure, probate, tax, lien or court list is left out whole: Meta's terms bar data that reveals money trouble or a death.

#### Compliant Ad Copy

`src/agents/workflows/ad_copy.py, src/inbound/compliance.py, src/inbound/drafts.py` &middot; phase 2 &middot; gated

Ad copy for one channel and angle, every line checked against the platform's rules and the seller copy rules before anyone sees it.

**Trigger.** Penn asked in Slack.

**Does.**

- Drafts with the model
- Runs every line through the compliance rules
- Redrafts once, then falls back to a template

**Human checkpoint.**

- Picks the lines

**Outputs.** Ad copy

**Touches.** Claude

> **The trap this exists to avoid.** The rules decide what ships, not the model.

#### Ads Watch

`src/agents/workflows/ads_review.py, src/agents/autopilot/inbound_ads.py, src/inbound/bidding.py` &middot; phase 2 &middot; gated

Each morning: spend pacing, cost per lead against target, spend with no conversions, disapproved ads, campaigns not eligible, token health and conversion drought, plus the Google bidding step the account has earned, the Meta goal its volume supports, the share of leads carrying each match key, and each Meta micro setup's verdict.

**Trigger.** Daily, or Penn asked for an ads review.

**Does.**

- Reads Google Ads and Meta
- Compares pace and cost to target
- Flags policy and tracking problems
- Judges each micro setup on its cost per qualified lead
- Saves the day's spend for the scoreboard

**Human checkpoint.**

- Fixes what it flags
- Releases a budget step

**Outputs.** Morning findings, Spend snapshot, Budget steps for release

**Touches.** Google Ads API, Meta Marketing API

> **The trap this exists to avoid.** An expired conversions token killed eight weeks of tracking with no alarm; this watch is that alarm.

#### Search Term Miner

`src/agents/autopilot/inbound_ads.py, src/inbound/keywords.py` &middot; phase 2 &middot; gated

Weekly: the search terms that spent, read against the negative list, with negatives staged for a person to release.

**Trigger.** Mondays.

**Does.**

- Reads the search terms report
- Matches buyer, renter, job and learner searches
- Stages the negatives

**Human checkpoint.**

- Releases the negatives

**Outputs.** Negative keyword batch

**Touches.** Google Ads API

> **The trap this exists to avoid.** Never adds a negative on its own.

#### Offline Conversion Uploader

`src/agents/autopilot/inbound_ads.py, src/agents/workflows/ad_conversion_now.py, src/inbound/datamanager.py, src/inbound/bidding.py, src/inbound/gads.py, src/inbound/meta.py` &middot; phase 2 &middot; gated

Sends each stage an inbound seller reaches (qualified, appointment, offer, contract, closed) to Google through the Data Manager API and to Meta as CRM events, plus Meta's server-side Lead for a clean lead, so the ads learn what a real seller looks like.

**Trigger.** Every 15 minutes from the account log, at once from an optional DataSift sequence, daily as the safety net.

**Does.**

- Finds inbound leads whose record reached a stage
- Values each stage at the fee times its close rate
- Builds Data Manager events and Meta CRM events
- Stages them for release, or sends at once with auto release on
- Checks Google's answer 30 minutes later

**Human checkpoint.**

- Releases the batch, or switches auto release on

**Outputs.** Conversion batch, Google's request results

**Touches.** Google Data Manager API, Meta Conversions API

> **The trap this exists to avoid.** Sends the person's real consent, never a hardcoded grant; sold is never a closing.

#### Competitor Ad Watch

`src/agents/workflows/competitor_ads.py` &middot; phase 2 &middot; gated

The ads competing home buyers run, from the Google Ads Transparency Center and the Meta Ad Library, with how long each has run.

**Trigger.** Penn asked in Slack.

**Does.**

- Searches the transparency tools
- Groups ads by angle
- Ranks by how long they ran

**Human checkpoint.**

- Reads it

**Outputs.** Competitor ad report

**Touches.** SerpApi, Apify (optional)

> **The trap this exists to avoid.** How long an ad has run is the honest signal; spend is hidden.

#### Local Rank Grid

`src/agents/workflows/rank_grid.py, src/agents/workflows/local_competitors.py, src/inbound/rankgrid.py, src/inbound/geo.py` &middot; phase 2 &middot; gated

Where the business ranks in Google Maps for a keyword across a grid over the service area, with average rank, share of the map pack, the competitors who own each area, and a heatmap.

**Trigger.** Weekly, or Scout asked in Slack.

**Does.**

- Lays a grid in true miles
- Searches the map at each point
- Finds the business by place id, phone, site or name
- Scores ARP, ATRP and share of voice
- Compares with last time

**Human checkpoint.**

- Reads it

**Outputs.** Heatmap, Rank report

**Touches.** SerpApi

> **The trap this exists to avoid.** A niche search often shows fewer than 20 places: 20+ on the map means not shown.

#### Map Gap

`src/agents/workflows/map_gap.py, src/agents/autopilot/inbound_mapgap.py, src/inbound/mapgap.py` &middot; phase 2 &middot; gated

The three businesses above us on Google Maps for the money searches, compared with us on about thirty checks, with an action plan that copies only what all three do and what moved since last month.

**Trigger.** Monthly, or Scout asked in Slack.

**Does.**

- Searches the map for the money searches
- Picks the three ahead of us most often
- Reads each listing, website and review set
- Marks what all three have that we don't
- Builds the plan and the dashboard
- Compares with last month

**Human checkpoint.**

- Works the steps

**Outputs.** Dashboard, Checks CSV, Action plan CSV

**Touches.** SerpApi, DataForSEO (optional), OpenRouter (optional), PageSpeed Insights

> **The trap this exists to avoid.** Differences, not causes: it copies only what all three do, never promises a position, and lists anything against Google's rules under Don't copy.

#### Site Audit

`src/agents/workflows/seo_audit.py, src/inbound/siteaudit.py, src/inbound/pagecheck.py` &middot; phase 2 &middot; gated

The website crawled and checked for local search: titles, structured data, the phone on every page, click-to-call, consent on forms, sitemap, broken links, doorway pages and mobile speed.

**Trigger.** Weekly, or Scout asked.

**Does.**

- Crawls the site within robots.txt
- Checks every page
- Runs the doorway check on location pages
- Reads mobile speed
- Lists each money page's first fix and the orphans

**Human checkpoint.**

- Fixes the site

**Outputs.** Site findings

**Touches.** Site crawler, PageSpeed Insights

> **The trap this exists to avoid.** City pages that are one page with the place swapped get the whole set demoted.

#### Page Tune-Up

`src/agents/workflows/page_tuneup.py, src/inbound/onpage.py` &middot; phase 2 &middot; gated

One page checked against the rules for its type and its main keyword, with the fixes in order, the exact current text and a suggested change.

**Trigger.** Scout asked, with a page address or a mapped keyword.

**Does.**

- Works out the page's type and says why
- Picks the main keyword and says where it came from
- Reads Google's index status when Search Console is connected
- Checks the rules for that type and orders the fixes

**Human checkpoint.**

- Makes the changes on the website

**Outputs.** Tune-up report, Fixes CSV

**Touches.** Site crawler, Search Console API, URL Inspection API

> **The trap this exists to avoid.** A suggested title or description is built only from the page's own words; nothing is invented.

#### Internal Links

`src/agents/workflows/internal_links.py, src/inbound/linkgraph.py` &middot; phase 2 &middot; gated

The site's link graph from each page's own copy: the orphan pages and the links worth adding, each with the real sentence and the exact words.

**Trigger.** Scout asked, or the weekly site check.

**Does.**

- Crawls the site within robots.txt
- Leaves out menu, footer and sitewide links
- Finds the orphans
- Plans new links under the caps

**Human checkpoint.**

- Places each link in the site's editor

**Outputs.** internal_links.csv, orphans.csv

**Touches.** Site crawler

> **The trap this exists to avoid.** A link in the menu does not count: a page every menu links to can still be an orphan.

#### Page Checks

`src/agents/autopilot/inbound_pagechecks.py, src/inbound/onpage.py` &middot; phase 2 &middot; gated

Every money page and post checked again once every six months, four a week, oldest first, with Google's own index status.

**Trigger.** Weekly (Wednesday).

**Does.**

- Takes the site's newest crawl
- Picks the pages whose last check is six months old
- Runs the tune-up's checks and URL Inspection
- Keeps each result with its date

**Human checkpoint.**

- Fixes what it finds

**Outputs.** Page check findings

**Touches.** Site crawler, Search Console API, URL Inspection API

> **The trap this exists to avoid.** Plan-mode checks do not count once it goes live, so the first live run checks every page again.

#### Business Profile Manager

`src/agents/workflows/gbp_audit.py, src/inbound/gbp.py` &middot; phase 2 &middot; gated

Checks the Google Business Profile against the map pack and drafts weekly posts for a person to release.

**Trigger.** Weekly, or Scout asked.

**Does.**

- Reads the profile and the leaders' categories
- Takes a published article's own post first
- Drafts posts with a button and a tracked link
- Stages them

**Human checkpoint.**

- Approves every post and profile change

**Outputs.** Profile audit, Post batch

**Touches.** Business Profile API, SerpApi

> **The trap this exists to avoid.** There is no 'Real estate investor' category; never add keywords to the name.

#### Review Desk

`src/agents/workflows/review_desk.py, src/inbound/reviews.py` &middot; phase 2 &middot; gated

Reads every review, drafts a reply for each one waiting, and flags a low rating for a reply today.

**Trigger.** Daily, or Scout asked.

**Does.**

- Reads new reviews
- Drafts replies within the review rules
- Stages them

**Human checkpoint.**

- Releases the replies

**Outputs.** Reply batch

**Touches.** Business Profile API, SerpApi

> **The trap this exists to avoid.** A reply never mentions the house, the street, the price or why they sold.

#### Review Requests

`src/inbound/reviews.py, src/inbound/compliance.py` &middot; phase 2 &middot; gated

Asks every seller who closed for a review, once, after funding, with no incentive and no screening.

**Trigger.** Weekdays.

**Does.**

- Finds deals that funded
- Drafts the ask with the review link
- Stages it

**Human checkpoint.**

- Sends or releases the asks

**Outputs.** Review request batch

**Touches.** DataSift

> **The trap this exists to avoid.** Ask everyone, never only the happy ones; never for stars or keywords.

#### Citation Audit

`src/agents/workflows/citation_audit.py, src/inbound/citations.py, src/inbound/nap.py` &middot; phase 2 &middot; gated

The business's listings across the directories that matter, checked for the same name, phone and website, plus every page printing its phone under another name.

**Trigger.** Monthly, or Scout asked.

**Does.**

- Searches each directory
- Compares the listing's NAP
- Finds stray listings by phone

**Human checkpoint.**

- Claims and fixes listings

**Outputs.** Citation report

**Touches.** SerpApi

> **The trap this exists to avoid.** Not found by search is not proof of missing: some directories hide from Google.

#### Structured Data

`src/agents/workflows/schema_markup.py, src/inbound/schema_ld.py` &middot; phase 2 &middot; gated

JSON-LD for the site as a service area business, its services and FAQ, plus the problems in what the site carries now.

**Trigger.** Scout asked.

**Does.**

- Builds the business, service and FAQ nodes
- Checks the site's current markup

**Human checkpoint.**

- Pastes it into the site

**Outputs.** JSON-LD

**Touches.** Profile

> **The trap this exists to avoid.** No self-serving review stars on the business markup.

#### Search Console Analyst

`src/agents/workflows/gsc_report.py, src/inbound/gsc.py` &middot; phase 2 &middot; gated

Clicks, impressions and positions, the queries one push from page one, local searches, split pages and the biggest movers.

**Trigger.** Weekly, or Scout asked.

**Does.**

- Reads Search Console
- Finds striking-distance and local queries
- Compares periods
- Turns each split search into a decision: do this, or a person decides

**Human checkpoint.**

- Acts on it

**Outputs.** Search report

**Touches.** Search Console API

> **The trap this exists to avoid.** Data settles about three days late; the window ends three days ago.

#### AI Answer Visibility

`src/agents/workflows/ai_visibility.py, src/agents/autopilot/inbound_aivis.py, src/inbound/aivis.py` &middot; phase 2 &middot; gated

Whether AI assistants name the business when a homeowner asks a seller question, whether they link its site, what they say about it, who is named instead and which pages they cite.

**Trigger.** Weekly on Mondays, or Scout asked.

**Does.**

- Builds 10 seller questions (up to 25) from the seller avatars, the service area and the keyword map
- Asks Google's AI Mode and a web-searching model each question once
- Counts answers that link the site apart from answers that only name it
- Checks the phone, place and line of work an answer states about the business
- Saves each question no answer names us in as a content gap for Remy
- Keeps the pages the answers cite for the link prospect sweep

**Human checkpoint.**

- Corrects a wrong fact where the answers read it (the Business Profile, the site, the listings)
- Chooses which content gaps get a page first

**Outputs.** Visibility report, Content gaps, Cited pages list

**Touches.** SerpApi, OpenRouter

> **The trap this exists to avoid.** The business name never goes into a question; a wrong fact is quoted for a person to fix, never corrected automatically.

#### SEO Plan

`src/agents/workflows/seo_plan.py, src/inbound/seoplan.py` &middot; phase 2 &middot; gated

One content cluster per seller avatar with its pillar page, its questions as videos and posts marked have, draft or missing, the next 90 days, the internal links each cluster needs and the posts due a refresh.

**Trigger.** Scout asked.

**Does.**

- Ranks the avatars by the seller seed
- Takes each cluster's spokes from the keyword map's missing and weak pages, in priority order
- Adds the questions AI answers leave us out of, labelled
- Marks what exists and what is missing
- Plans 13 weeks and the links

**Human checkpoint.**

- Films the gaps in order

**Outputs.** SEO content plan

**Touches.** Search Console API

> **The trap this exists to avoid.** A pillar is a stand-in until the avatar has its own page: set content.pillars once it is built.

#### Keyword Map

`src/agents/workflows/keyword_map.py, src/inbound/fanout.py` &middot; phase 2 &middot; gated

Lists every seller search worth having in the service area with its local volume or no data, intent, page type, seller situation, one main keyword per page, the page that already targets it or missing, and a priority; a missing page is recommended only when it passes four tests, and every action says when it is done and the number to watch.

**Trigger.** Scout asked in Slack (keyword_map).

**Does.**

- Gathers seed, Search Console, autocomplete, People Also Ask and keyword idea searches
- Reads local volume at the county, then the city; no data when nothing measured it
- Groups searches into pages and picks one main keyword each on intent
- Maps each page to the site and runs the four tests on the missing ones

**Human checkpoint.**

- Decides which recommended pages to build
- Resolves conflicts in Search Console

**Outputs.** keyword_map.csv, keyword_map.md

**Touches.** DataForSEO (optional), SerpApi, Search Console API, Keyword Planner (optional), Site crawler

> **The trap this exists to avoid.** A near me search is never a page's main keyword, and an unmeasured volume is no data, never 0.

#### Link Prospector

`src/agents/workflows/link_prospects.py, src/agents/autopilot/inbound_links.py, src/inbound/links.py` &middot; phase 2 &middot; gated

Finds the local pages worth a link for a home buyer from three sources (Google searches by kind, the sites that link to two of the three rivals but not to us, and the pages AI answers cite), each read, screened, typed and scored with real authority, with the address printed on the site and the one live page to offer.

**Trigger.** Monthly on the 1st, or Scout asked in Slack; the Tuesday link check reads each page we wrote to.

**Does.**

- Searches each kind of prospect around the service area, local sponsor pages and contributor sites among them
- Finds the sites that link to two of the three rivals but not to us
- Takes the pages AI answers cite from the AI visibility check
- Reads each page with robots.txt obeyed and screens out spam, link sellers, paid posts, rivals and social sites
- Takes only addresses printed on the site
- Scores local, topic, kind and real authority, one prospect a site
- Matches one real, live page to offer, or names the page that would unlock it
- Checks each page we wrote to for the link, weekly

**Human checkpoint.**

- Prices associations and local sponsor pages (they cost money and are never emailed)
- Publishes the pages that would unlock waiting prospects

**Outputs.** Link prospect list, To-do list, Won and lost links

**Touches.** SerpApi, DataForSEO

> **The trap this exists to avoid.** A page that already links to the business is the best news, not a prospect; a sponsorship is never bought for a link, and a paid link must carry rel="sponsored".

#### Link Outreach

`src/agents/workflows/link_outreach.py, src/agents/autopilot/inbound_links.py, src/inbound/linkoutreach.py, src/cold_email/linkreplies.py` &middot; phase 2 &middot; gated

A short personal email for each chosen prospect that opens on a line about their page and offers one real, live page (a page AI answers cite gets the seller question it answers; a contributor site gets one article idea and no link asked for), signed by a real person with the business, its phone, a postal address and an opt-out, staged for a named person to release to Instantly on inboxes kept apart from the homeowner campaign; replies come back to Scout's board.

**Trigger.** Scout asked in Slack with the prospects to write to; replies read every 30 minutes on weekdays.

**Does.**

- Drafts each email and checks it against the copy rules
- Keeps emails to pages AI answers cite and contributor sites under 120 words, inside 2 new contributor sites a month
- Checks every number in the first line against their page
- Stages one batch for a named person
- On release, verifies each address and loads the campaign, read back before it runs
- Reads the replies, sorts them, and honors an unsubscribe

**Human checkpoint.**

- Releases the batch on a live box
- Answers interested replies, writes any contributor article accepted, and answers any ask for money, a post or a swap

**Outputs.** Link email drafts, Instantly link campaign, Link replies on the marketing board

**Touches.** Claude, Instantly, ZeroBounce

> **The trap this exists to avoid.** Never money, a product, a service or a swap for a link, never "dofollow" or chosen anchor words, never a guest post for a link; a link reply never reaches the text leads channel or DataSift.

#### Content Calendar

`src/agents/workflows/content_calendar.py, src/inbound/content.py` &middot; phase 2 &middot; gated

The next four weeks: a local YouTube video a week, its Shorts, one Business Profile post a week and a page update, from what people already search.

**Trigger.** Weekly, or Remy asked.

**Does.**

- Reads the keyword map, Search Console, the AI answer gaps and the topic bank
- Plans four weeks
- Hands post topics to the Business Profile stage (a week whose video becomes a post hands over that post)

**Human checkpoint.**

- Films and approves

**Outputs.** Content calendar

**Touches.** Search Console API

> **The trap this exists to avoid.** Starts from real searches, never a guess.

#### Video Planner

`src/agents/workflows/video_plan.py, src/agents/workflows/youtube_metadata.py, src/inbound/ytmeta.py` &middot; phase 2 &middot; gated

One video on paper: a grounded outline, run of show, shot list, place-led titles, a description led by a tracked link, chapters, tags and a thumbnail brief.

**Trigger.** Remy asked with a topic or a finished video.

**Does.**

- Outlines with a source for every figure
- Writes the run of show
- Packages the upload

**Human checkpoint.**

- Films, edits, publishes

**Outputs.** Video plan, Upload package

**Touches.** Claude

> **The trap this exists to avoid.** Real faces and real houses only; never a generated face or a cloned voice.

#### Shorts Cut Planner

`src/agents/workflows/cut_plan.py, src/inbound/cutplan.py` &middot; phase 2 &middot; gated

A long video or recorded call cut into Shorts on paper: self-contained windows with a hook and a payoff, hook cards, captions and filler cuts.

**Trigger.** Remy asked with a caption file.

**Does.**

- Parses the captions
- Scores windows for hook and payoff
- Writes re-timed captions

**Human checkpoint.**

- Cuts in the editor

**Outputs.** Cut plan, SRT files

**Touches.** Caption files

> **The trap this exists to avoid.** A window that starts on 'and' or 'but' leans on what came before.

#### Case Study Writer

`src/agents/workflows/case_study.py, src/inbound/content.py` &middot; phase 2 &middot; gated

A past seller's story from the closed deal, only with written permission: first name and town, never the street, the price or why they sold.

**Trigger.** Remy asked with an address.

**Does.**

- Reads the closed deal
- Refuses without consent
- Writes the story inside the rules

**Human checkpoint.**

- Gets the seller's written permission

**Outputs.** Case study

**Touches.** DataSift

> **The trap this exists to avoid.** No surname, ever.

#### Local Page Writer

`src/agents/workflows/page_draft.py, src/inbound/pagecheck.py` &middot; phase 2 &middot; gated

A local page (a situation or an area) with real local facts, structured data and the seller page rules, refused when it reads as another page with the place swapped.

**Trigger.** Remy asked with a topic.

**Does.**

- Drafts the sections with local fact slots
- Writes each heading as a seller question with a two-sentence answer
- Leaves a visible placeholder for the owner's story, never an invented one
- Adds the structured data
- Runs the doorway check

**Human checkpoint.**

- Supplies the local facts
- Publishes

**Outputs.** Page draft

**Touches.** Claude

> **The trap this exists to avoid.** Five sourced local facts or it does not ship.

#### Video to Blog

`src/agents/workflows/video_blog.py, src/agents/autopilot/inbound_blog.py, src/inbound/videoblog.py` &middot; phase 2 &middot; gated

Every YouTube video becomes a blog post the same week: the answer in the first 100 words, question headings, the video embedded with its structured data and the author box, every number and place checked against the transcript, plus a Business Profile post, three social captions, a newsletter paragraph and the Shorts.

**Trigger.** Remy asked with a video, its captions or its link; the Monday watch names videos with no post yet.

**Does.**

- Reads the captions, or transcribes a posted video
- Grounds the post in the transcript, the owner's notes and the business brief's facts
- Writes the post and checks every fact against the transcript
- Builds the pack and links from the site's own pages to its cluster
- Stages a WordPress draft when WordPress is connected
- When the post is published, hands its Business Profile post to the post stage

**Human checkpoint.**

- Reads it, adds a featured image and publishes
- Releases the WordPress draft and tells Remy the live link

**Outputs.** Blog post with structured data, Content pack, WordPress draft

**Touches.** Claude, OpenRouter, SerpApi, WordPress REST API, YouTube RSS feed

> **The trap this exists to avoid.** Never a guessed transcript or an invented fact: a line naming a number, law or place the video, the profile or a given fact never says goes back to the model once, then is dropped.

#### Article Writer

`src/agents/workflows/article_writer.py, src/agents/autopilot/inbound_articles.py, src/inbound/articles.py, src/cold_email/linkreplies.py` &middot; phase 2 &middot; gated

Full articles written by a model and held to the rules in code: a blog post for the business's own site on the next topic nobody has covered (a question AI answers leave the business out of, a missing or weak post on the keyword map, the SEO plan's next spoke, an avatar topic), or a contributor article for a site that said yes to a pitch, written for that site's readers with no link, no pitch and no price.

**Trigger.** Remy asked in Slack with a topic, or for the contributor article for a site; the Wednesday stage writes one a week, a contributor yes first.

**Does.**

- Picks the topic and refuses one a post already covers, naming the post to improve
- Reads the results page, People Also Ask, the top pages' headings, and government pages as sources
- Writes the whole article: title, meta, slug, question sections, one table, an FAQ and one call to action
- Checks every number, place, law and claim against the sources and the brief, the reading grade, the length and the links
- Sends a failing draft back once with the problems named, then marks it for a person
- Stages the post or the contributor pack as an article batch for a named person

**Human checkpoint.**

- Fills any [Story] or [Fact needed] slot and adds the hero image
- Releases the batch, then commits and publishes the post, or sends the contributor article and the reply

**Outputs.** Blog post (Astro, Markdown, HTML or a WordPress draft), Contributor article pack, Article pack with the checks and internal links

**Touches.** Claude, DataForSEO, SerpApi

> **The trap this exists to avoid.** Never a number, law, court or business claim no source page or the brief gives, never a guarantee, and a contributor article never carries a link, a pitch or a price (Google's link spam policy).

## What the system depends on

**County & Public Record**

- tnpublicnotice.com
- Knox County Tax API
- Register of Deeds
- City condemnation agendas
- Eviction court docket

**Property & Market Data**

- SiftMap
- Zillow /search (OpenWeb Ninja)
- Smarty
- Redfin
- BLS / Census / FBI
- opensearch properties index (MCP, read-only)
- USGS 3DEP lidar

**Identity & Contact**

- SmartSkip
- Tracerfy
- Enformion BusinessV2
- Trestle IQ
- Obituary sources

**CRM & Comms**

- DataSift (apiv2.reisift.io)
- smrtPhone
- Slack
- Dropbox
- Google Drive
- Smarter Contact

**Runtime & Access**

- Apify Actor
- Fly.io
- Scrapfly
- 2Captcha
- Playwright
- SQLite event log

**Models & Knowledge**

- Claude
- OpenRouter / Gemini
- Locked material list
- DataSift Call Playbook
- playbook.md

---

Install the skills that drive these agents: see the [README](../README.md#install-the-skill-library).
