# The inbound team

Four AI employees who bring sellers to you instead of you chasing them: local SEO, paid ads on Google and
Meta, video and content, and the intake that turns every form, call and lead ad into a DataSift record
your lead manager calls within minutes. They join the existing team (Atlas, Diggs, Roma, Quinn) in Slack
and run on the same brain.

| Employee | Role | What they do |
|---|---|---|
| Nova | Inbound director | Every inbound lead matched, credited to its channel, given its seller avatar, checked for junk and written to DataSift; speed to lead; the weekly scoreboard beside what's normal; cost per lead and per deal by channel, avatar and lead month; the budget split; landing page reviews with a capture script |
| Penn | Paid ads | Seven seller avatars that shape every ad; Google search campaigns as a paused Editor file; Meta micro setups ($50 a day each) in the Housing category, planned for a person to build; ad copy that passes every rule; the daily ads watch and the ladder each ad set climbs; search terms to negatives; every stage a seller reaches sent back to Google and Meta; the seller seed and Meta audiences |
| Scout | Local SEO | The map rank grid; reviews (watch, reply drafts, asks after a closing); weekly Business Profile posts; site health; listings; Search Console; whether AI answers name you; the SEO content plan by seller avatar; links earned from local pages, by email through Instantly |
| Remy | Content and video | The weekly content plan; video plans and packaging; Shorts cut plans from a transcript; each finished video made into a blog post the same week, with its pack; full articles written by a model and checked in code (blog posts and contributor articles); case studies with the seller's permission; local pages that are not doorways |

The playbooks behind the work: [local SEO](inbound/local-seo-playbook.md), [paid ads](inbound/paid-ads-playbook.md),
[content](inbound/content-playbook.md), [SEO content](inbound/seo-content-playbook.md) (one video a week becomes a post that
ranks, clusters per avatar, internal links, refresh, measurement and the hard lines), [link building](inbound/link-building.md)
(local links earned by email through Instantly, on inboxes kept apart from the homeowner campaign).

## What it will and will not do on its own

Nothing the team does posts, spends, sends or writes to an ad account until you say so, in three layers:

1. **Every scheduled stage ships in plan mode.** It reads, works out what it would do and what it would
   cost, and writes nothing. You see the plan on the marketing board each morning.
2. **Anything public or paid is a batch a named person releases.** A review reply, a Business Profile
   post, a review ask, new negatives on a campaign, a Meta budget step, a Meta audience upload, link
   outreach emails, a blog post as a WordPress draft and conversions sent to Google or Meta are staged as
   batches (link emails and WordPress drafts are released on a live box only). (Conversions alone can go up on their own,
   and only after you switch `auto_release` on for a live conversions stage.) In Slack: `release batch N` shows what it holds, `confirm N` (the same person, within 15
   minutes) releases it. Only Slack ids in `AGENTS_RELEASERS` may release.
3. **Ads are built paused.** The Google campaign is an Editor import file with every campaign, ad group,
   keyword and ad paused; the Meta campaign is a written plan a person builds in Ads Manager. No code
   creates or turns on a campaign.

On a box running `AGENTS_MODE=free` (the usual production setting), a stage acts on its own only when its
playbook mode is `live` and, for a stage that spends or reaches people, its id is in `AGENTS_LIVE_STAGES`.
An inbound lead is posted to the sales channel to call now either way; it is written to DataSift on a free
box only when `inbound_lead` is in `AGENTS_LIVE_STAGES`.

## Setup

Run the doctor first and after each step. It names every missing piece and what it blocks:

```bash
python src/inbound_team.py doctor            # on a workstation
```

In Slack: "Nova, run the inbound doctor".

### 1. The business profile

The team reads one JSON profile: your name, site, phone, service area, keywords, ad accounts and targets.

- Workstation: copy `team/inbound_profile.example.json` to `config/inbound_profile.json` (gitignored) and
  fill it in.
- The brain on Fly: `deploy/agents_up.py` (and `deploy/sync_agents_secrets.py --commit`) sends
  `config/inbound_profile.json` as the secret `INBOUND_PROFILE_JSON` for you. By hand, put the same JSON in
  `/data/inbound/profile.json` on the volume, or in that secret.

The example is an invented business (`"example": true`); the team refuses to run anything live on it.
Keys that matter most:

| Key | Why |
|---|---|
| `business.name`, `site`, `phone`, `lat`, `lng` | NAP checks, schema, the rank grid's center |
| `business.place_id` | a sure match on the map (name matching alone is weak) |
| `business.gbp_location`, `gbp_account` | Business Profile reviews, replies, posts and insights by API |
| `business.review_link` | review asks after a closing |
| `service_area.cities`, `counties`, `state` | keywords, pages, the AI answers prompts |
| `keywords.core`, `keywords.situations` | the rank grid and the Google keyword universe |
| `ads.monthly_budget`, `target_cpl`, `target_cost_per_contract`, `average_fee` | the budget split and the watch's targets |
| `ads.market_size`, `google_min`, `meta_min_total`, `stage_close_rates` | which normal ranges apply (small, mid or metro), the budget's floor for Google search, when Meta gets its first micro setup, and the share of each stage that closes |
| `ads.meta_micro_daily`, `meta_ad_set_max_daily` | one Meta micro setup's daily budget ($50) and the most one ad set may climb to ($250) |
| `ads.google_tag_id` | your Google tag (AW-...), so the capture script hands the email and phone to Google at submit (enhanced conversions) |
| `ads.google_customer_id`, `meta_ad_account`, `meta_page_id`, `meta_pixel_id` | reading the ad accounts and sending conversions back |
| `tracking_numbers` | `{"+18655550123": "gbp_call"}`: which channel a called number belongs to |
| `ads.meta_instant_form` | true when your Meta leads come from the instant form: the watch reads your volume against the 200 a month Meta's Conversion leads goal needs |
| `business.production` | true on your live install: a 555-01 test number then reads as a test lead and never goes to the ads |

### 2. Keys

| Setting | Needed for | Notes |
|---|---|---|
| `SERPAPI_KEY` | rank grid, review watch without the API, citations, competitor ads, Google's AI Mode | one search each; `SERPAPI_USD` sets your plan's price (default $0.01) |
| `DATAFORSEO_LOGIN`, `DATAFORSEO_PASSWORD` | the map gap's off-site checks (websites linking to each rival, searches for their name), the keyword map's local volumes and difficulty, the links the rivals share, a prospect's authority | optional: every workflow runs a free path without it and says what it could not measure; pay as you go, a few cents to about 25 cents a run; `INBOUND_DATAFORSEO_DAILY_USD` caps it a day (default $5, inside `INBOUND_DAILY_USD`) |
| `OPENROUTER_API_KEY` | the AI answers check's web-searching model | about two cents an answer |
| `ANTHROPIC_API_KEY` | drafts (ad copy, posts, replies, video scripts) | optional: every draft has a template fallback; `INBOUND_DRAFTS=off` turns drafting off |
| `PAGESPEED_API_KEY` | mobile speed in site health and landing reviews | optional; keyless works at a low rate |
| `APIFY_TOKEN` | competitor ads from the Meta Ad Library | optional |
| `INSTANTLY_API_KEY` | link outreach | the same Instantly workspace as the homeowner cold email, on its own inboxes (`INBOUND_LINK_ACCOUNTS` or `links.sending_accounts`); nothing stages without them and a postal address (`business.postal_address` or `COLD_EMAIL_ADDRESS`), which the law requires in a commercial email |
| `ZEROBOUNCE_API_KEY` | link outreach | optional: each address checked at release, an invalid one dropped |
| `INBOUND_WP_URL`, `INBOUND_WP_USER`, `INBOUND_WP_APP_PASSWORD` | blog posts | optional: a post becomes a WordPress draft a person releases and publishes; without them the post is files to paste |

The team's own caps sit on top of the brain's: `INBOUND_SERPAPI_DAILY` (400 searches a day) and
`INBOUND_DAILY_USD` ($10 a day). The seller seed's paid trace keeps its own cap, `INBOUND_SEED_DAILY_USD`
($50 a day), and `SMARTSKIP_EMAIL`/`SMARTSKIP_PASSWORD` plus a Trestle key when you use it.

### 3. Google (Business Profile, Search Console, Google Ads)

```bash
python deploy/inbound_google_connect.py      # browser consent, then it checks each API and saves the sign-in
```

It needs an OAuth client (a Google Cloud project you own) and saves `INBOUND_GOOGLE_CLIENT_ID`,
`INBOUND_GOOGLE_CLIENT_SECRET` and `INBOUND_GOOGLE_REFRESH_TOKEN`. Three things only Google can give you:

- **Business Profile API**: the project needs Basic API Access approved by Google (a form in the Cloud
  console). Until then every call answers 403 or a quota of 0, and the team reads reviews from the public
  listing through SerpApi instead and hands replies and posts to a person to paste.
- **Search Console**: set `INBOUND_GSC_SITE` (or `business.gsc_site`) to the property the connect script
  lists.
- **Google Ads reads** (spend, search terms, the watch): a developer token (`GOOGLE_ADS_DEVELOPER_TOKEN`),
  plus `GOOGLE_ADS_LOGIN_CUSTOMER_ID` when you sign in through a manager account. The API version is pinned
  in one place (`GOOGLE_ADS_API_VERSION`, default v24).
- **Conversions to Google** go through the **Data Manager API**, which Google requires for new offline
  conversion setups (as of 2026; the old Google Ads API upload path fails unless your account is on Google's
  allowlist). It needs no developer token: enable "Data Manager API" in the same Cloud project, then re-run
  the connect script so the sign-in carries its scope (a sign-in made before 2026-12-07 lacks it). `INBOUND_GOOGLE_UPLOAD=ads_api` switches back to the
  old path only for an allowlisted account.
- **Five conversion actions**, made once by a person in Google Ads (Goals, Conversions, New conversion
  action, Import, from clicks, count One): `Qualified Lead`, `Appointment Set`, `Offer Made`, `Contract
  Signed`, `Deal Closed`. Their ids go in the `google_actions` setting of the `inbound_ad_conversions`
  stage. Keep Qualified Lead secondary until the bidding ladder says to make it primary (the [paid ads
  playbook](inbound/paid-ads-playbook.md) has the steps).

### 4. Meta

A system user token from your Business Manager with `ads_read`, `leads_retrieval` and `ads_management`
(`META_ACCESS_TOKEN`), and your app's `META_APP_ID` and `META_APP_SECRET` (the token's expiry check, the
appsecret proof, and the lead webhook's signature). Subscribe the app's leadgen webhook to
`https://<your brain>/hooks/inbound/<INBOUND_HOOK_SECRET>/meta` with the verify token `META_VERIFY_TOKEN`
(or, left unset, the hook secret itself). `META_LEAD_EVENT_SOURCE` is the name Meta's CRM events give your
CRM (default SiftStack). For Meta audiences, set `ads.meta_ad_account` in the profile.

### 5. Lead intake

`INBOUND_HOOK_SECRET` is the hook's secret path: the secret sync makes one and adds it to `.env` the first
time it runs with a business profile (or set your own long random string). Every lead source posts to
`https://<your brain>/hooks/inbound/<secret>/<source>`, where `<source>` names the sender: `website`,
`meta`, `google`, `call_tracking`, `zapier`. Unset or wrong, the route answers 404 to everything.

- **Your site's form**: post JSON or a form with the seller's name, phone, email, address, the consent
  checkbox and its exact words, and the hidden fields. The landing page review (`landing_brief`) writes the
  form spec and a capture script for the page: it keeps the click ids (`gclid`, `gbraid`, `wbraid`,
  `fbclid`, `msclkid`), the `utm_*` tags, the avatar parameter `a`, the landing page and the referrer for 90
  days, adds Meta's browser ids (`fbp`, `fbc`), Google's `gcl_aw` and one `event_id` per submit, and fills
  every hidden field. A lead without them can still be called; it just cannot teach the ads.
- **Google Ads lead forms**: the webhook URL above with source `google`, and `INBOUND_GOOGLE_FORM_KEY` set
  to the key you give Google.
- **A call tracker**: post each call with the called number; `tracking_numbers` in the profile says which
  channel it belongs to.

What the intake does with a lead: drops a repeat within 72 hours, credits it to one channel (click id,
then tracking number, then UTM, then referrer, then what the seller said), finds or creates the record,
puts on the list `Inbound`, the tag `Inbound` and a channel tag `Inbound - <channel>`, fills the lead
fields that exist, posts one evidence note, sets New Lead and assigns your lead manager. It never patches
an owner, never overwrites a field a person filled, and never resets a lead already being worked. Nova's
speed-to-lead clock posts the lead to sales if 10 minutes of business time pass with no first call.

**DataSift setup, once:** one command makes all of it on your own Open API key, and changes nothing that is
already there (a field of another type is reported, never converted):

```bash
python src/inbound_team.py setup            # what is there and what is missing (reads only)
python src/inbound_team.py setup --commit   # make what is missing, then read it all back
```

`deploy/agents_up.py --commit` runs it for you once a business profile is set up. What it makes: the list
`Inbound`; the tag `Inbound` and channel tags (`Inbound - Google Ads`,
`Inbound - Meta Ads`, `Inbound - GBP Call`, `Inbound - GBP Web`, `Inbound - Organic`, `Inbound - AI
Referral`, `Inbound - Directory`, `Inbound - YouTube`, `Inbound - Referral`, `Inbound - Website`,
`Inbound - Other`, `Inbound - Unknown` and the rest Nova names); text custom fields `Lead Source`, `Lead
Channel`, `Lead Campaign`, `Lead Click ID`, `Lead Consent`, `Lead Landing Page`, `Lead Referrer`, `Lead
Number Dialed`, `Lead Heard About` (group Inbound Leads), plus `Deal Channel` and `Lead Generated By` (group
Deal Source, which the scoreboard reads). For review asks, the tag `Text Consent` (written texting
permission) and, for a public thank-you, the tag `Story Permission` (or your `INBOUND_STORY_CONSENT_TAG`). A
missing field is named in the lead's reply and by the doctor; a write is never forced.

### 6. Ad spend in the KPI tracker

```bash
python src/agents/cli.py kpisources connect google_ads google_ads --tool google_ads
python src/agents/cli.py kpisources connect meta_ads meta_ads --tool meta_ads
```

## Asking the team in Slack

Name the employee and the job, in plain words. Examples:

- "Scout, run a rank grid for we buy houses"
- "Penn, build the Google campaign at $1,500 a month"
- "Penn, write Meta copy for the rental avatar"
- "Penn, show the seller avatars" and "Penn, run the seller seed for Knox County"
- "Penn, plan the Meta campaign at $3,000 a month"
- "Nova, what did each channel cost per contract last quarter?"
- "Remy, plan a video on selling an inherited house in Knox County"
- "Remy, cut plan" with a caption file (.srt, .vtt or .sbv) or a transcript posted in the thread
- "Scout, who is above us on the map, and what do they have that we don't?" (the map gap)
- "Scout, build the keyword map" and "Scout, tune up https://www.example.com/sell-inherited-house/"
- "Nova, update the brief. Fact: we have bought houses here since 2019."

| Employee | Workflows |
|---|---|
| Nova | `inbound_lead`, `inbound_report`, `inbound_doctor`, `channel_roi`, `budget_plan`, `landing_brief`, `site_brief` |
| Penn | `ppc_plan`, `keyword_plan`, `meta_plan`, `ad_copy`, `ads_review`, `competitor_ads`, `seller_avatars`, `seller_seed`, `ad_conversion_now` (the DataSift sequence calls it) |
| Scout | `rank_grid`, `local_competitors`, `map_gap`, `seo_audit`, `page_tuneup`, `internal_links`, `gbp_audit`, `review_desk`, `citation_audit`, `schema_markup`, `gsc_report`, `ai_visibility`, `keyword_map`, `seo_plan`, `link_prospects`, `link_outreach` |
| Remy | `content_calendar`, `video_plan`, `youtube_metadata`, `cut_plan`, `case_study`, `page_draft`, `video_blog`, `article_writer` ([the article writer](inbound/article-writer.md)) |

## The schedule

All in `team/autopilot.yaml`, all `mode: "plan"` until you switch them.

| Stage | Owner | When | What it does | Stages for release |
|---|---|---|---|---|
| `inbound_speed_to_lead` | Nova | every 15 min, 8am-8pm Mon-Sat | an inbound lead with no first call after 10 minutes, posted to sales once | |
| `inbound_report_weekly` | Nova | Mon 8:40 | last week by channel: spend, leads, appointments, contracts, deals, each beside what's normal; speed to lead; leads by seller avatar; the junk share; the newest lead month 120 days old as a cohort; rank, reviews, site health | |
| `inbound_ads_watch` | Penn | daily 8:25 | spend, pacing, cost per lead, droughts, disapprovals, campaigns not serving, Meta token, frequency; the Google bidding step, the Meta goal, match key coverage; each Meta micro setup judged on the ladder | `ads_change` (a budget step) |
| `inbound_search_terms` | Penn | Mon 7:10 | last week's search terms through the negative list | `ads_change` |
| `inbound_ad_conversions` | Penn | daily 6:50 | every stage a seller reached (qualified, appointment, offer, contract, closed) and the day's server-side Leads, back to Google (Data Manager API) and Meta; the safety net behind the stage below | `ad_conversions`, or sent at once with `auto_release` |
| `inbound_conversions_now` | Penn | every 15 min, 8am-8pm daily | the same, minutes after a status changes, read from the account log (no DataSift setup) | `ad_conversions`, or sent at once with `auto_release` |
| `inbound_audiences` | Penn | the 4th and 5th, 5:40 | your Top 1,000 prospects, people only, every sensitive list left out, hashed for a Meta custom audience | `meta_audience` |
| `inbound_rank_grid` | Scout | Mon 5:30 | the map grid for the top three keywords, with a heatmap | |
| `inbound_map_gap` | Scout | the first Monday, 9:40 | the three businesses above us on the map compared on about thirty checks: an action plan that copies only what all three do, a four-tab dashboard, and what moved since last month ([map gap](inbound/map-gap.md)) | |
| `inbound_review_watch` | Scout | daily 9:10 | new reviews, a reply drafted for each; a 1 to 3 star review raised the same day | `review_reply` |
| `inbound_review_asks` | Scout | 10:40 Mon-Fri | each closed seller asked once, one reminder 5 to 7 days later | `review_request` |
| `inbound_gbp_posts` | Scout | Tue 8:20 | one Business Profile update a week with a tracked button: a published article's own post first | `gbp_post` |
| `inbound_site_health` | Scout | Wed 4:30 | the site crawled against last week, each money page's first fix, the orphan pages and the internal links to add first | |
| `inbound_page_checks` | Scout | Wed 9:30 | every money page and post checked again each six months, four a week, with Google's own index status ([page tune-up](inbound/page-tuneup.md)) | |
| `inbound_citations` | Scout | the 1st, 5:15 | listings checked for the same name, phone and site | |
| `inbound_search_console` | Scout | Mon 6:40 | the week in Search Console; two pages splitting one search become a decision | |
| `inbound_ai_visibility` | Scout | Mon 6:10 | 10 seller questions asked of Google's AI Mode and a web-searching model: linked and unlinked mentions, wrong facts, content gaps for Remy and the pages they cite ([AI citations](inbound/ai-citations.md)) | |
| `inbound_content_week` | Remy | Fri 9:20 | next week's video, Shorts, the week's post topic (Scout's post stage drafts from it), one page update | |
| `inbound_blog_watch` | Remy | Mon 9:10 | the channel's videos from the last 60 days with no blog post yet, and drafts not marked published after 14 days (needs `content.youtube_channel_id`) | |
| `inbound_article_writer` | Remy | Wed 10:15 | one article a week: a contributor article for a site that said yes, else the next blog post the plan holds; researched, written, checked in code and staged for a person (about $0.09 a post) | `article` |
| `inbound_link_replies` | Scout | every 30 min, 8am-6pm Mon-Fri | replies to the link campaigns (never the homeowner campaign's), sorted and kept in the link ledger; a reply a person must answer goes on the marketing board, never the text leads channel | |
| `inbound_link_watch` | Scout | Tue 9:20 | each page we wrote to read once for a link to the site: a new live link is a win, a won link that went away is a loss | |
| `inbound_link_prospects` | Scout | the 1st, 7:10 | link prospects from searches, the links the rivals share and the pages AI answers cite, read and scored (paid) | |

## Going live, in this order

Each step: two mornings in plan on the marketing board, then switch.

1. **Profile and doctor clean.** Nothing else is worth switching before the doctor is quiet.
2. **Lead intake.** Set the hook secret, point one form at it, send a test lead, read the Slack post.
   Then add `inbound_lead` to `AGENTS_LIVE_STAGES` so leads are written, and switch
   `inbound_speed_to_lead` to live.
3. **The read-only reports.** `inbound_report_weekly`, `inbound_site_health`, `inbound_search_console`,
   `inbound_page_checks`, `inbound_ads_watch`, `inbound_content_week` and `inbound_blog_watch` write nothing
   beyond the team's own history, and
   `inbound_link_watch` writes only the team's own link ledger; switching them changes only that they run
   as live.
4. **Paid reads.** `inbound_rank_grid`, `inbound_map_gap`, `inbound_citations`, `inbound_ai_visibility` and
   `inbound_link_prospects` spend SerpApi, DataForSEO (when it is set up) and model calls inside the team's
   caps: switch them and add their ids to `AGENTS_LIVE_STAGES`. Paid asks in Slack (the map gap, the keyword
   map, link prospects) pay only on a live box or with `INBOUND_SPEND_WHEN_DRY=1`; otherwise they read what
   is free and say what the rest would cost.
5. **Things a person releases.** `inbound_review_watch`, `inbound_gbp_posts`, `inbound_review_asks`,
   `inbound_search_terms`, `inbound_ad_conversions`, `inbound_conversions_now` and `inbound_audiences`
   (an outreach stage: add it to `AGENTS_LIVE_STAGES` too). Live, they stage batches; nothing goes out
   until a releaser confirms. Release the first batch of each kind small and check it where it landed.
   Link outreach comes last: name its inboxes and the postal address, switch `inbound_link_replies` live
   (an unsubscribe then goes on Instantly's block list), and release the first `link_outreach` batch from
   a live box; check that campaign in Instantly (the follow-up delay, the merge fields, no tracking).
6. **Conversions on their own.** Once a few released conversion batches read clean in Google Ads (Goals,
   Conversions, the import history) and in Meta's Events Manager, set `auto_release: true` on
   `inbound_ad_conversions`: each stage then reaches the ads within the quarter hour, and the daily run
   stays as the safety net. Optionally add the DataSift sequence (Property Status Change, Send a webhook
   to `/hooks/datasift/<secret>/inbound-conversion`) for an instant send; `inbound_doctor` lists the steps.

## What it costs

| Work | Cost |
|---|---|
| Rank grid | 49 SerpApi searches a keyword at 7 by 7; three keywords a week is about 600 searches a month |
| Review watch without the API | two searches a day (the public listing's newest reviews) |
| Citations | up to 20 searches a month |
| AI answers | 20 answers a week at the defaults (10 from Google's AI Mode, 10 from the model), about $0.30 a week, capped at $1 a run |
| Map gap | about $0.17 a month on SerpApi alone (13 searches and a few cents of model), about $0.36 with DataForSEO (5 searches plus about $0.27); a repeat ask the same day is free |
| Keyword map | about $0.30 with DataForSEO (two local volume tasks, keyword ideas, difficulty, about 18 organic searches), capped by `KEYWORD_MAP_MAX_USD` ($1); about $0.26 on SerpApi alone, volumes from Keyword Planner or Search Console, else "no data" |
| Page tune-up, internal links, page checks | free: page reads, Search Console and URL Inspection |
| Drafts | a few cents a week at the drafting model's price |
| Competitor ads | up to 8 searches a run, plus Ad Library reads at about $0.006 an ad |
| Seller seed | free: a capped sample of deed reads (150 by default) inside the deal workflows' daily read budget |
| Link prospects | up to 30 SerpApi searches and 60 page reads a run, plus about $0.14 of DataForSEO for the links the rivals share and real authority (cap $0.50) |
| Link outreach | the Instantly inboxes kept for it (billed by Instantly), a ZeroBounce check per address when set |
| Video to blog | the post's drafting cents and one People Also Ask search; a posted video file is transcribed at the walkthrough rate |
| Seller seed trace (opt in) | SmartSkip per person found plus a Trestle Real Contact check per number, quoted first, capped by `max_usd` and `INBOUND_SEED_DAILY_USD` |

Google Ads, Meta and Search Console reads are free, and so are conversions through the Data Manager API and Meta's Conversions API; the Business Profile API is free once approved.

## Without Slack

```bash
python src/inbound_team.py grid --keyword "we buy houses" [--commit]   # prints the cost; --commit runs it
python src/inbound_team.py audit [--site https://www.example.com]
python src/inbound_team.py schema
python src/inbound_team.py gsc --days 28
python src/inbound_team.py roi --leads leads.csv --spend spend.csv --target 3000
python src/inbound_team.py ppc --budget 1500                            # a paused Google Ads Editor file (one or two campaigns)
python tools/render_seller_avatars.py                                   # docs/inbound/seller-avatars.md from the engine
python src/inbound_team.py keywords
python src/inbound_team.py terms --csv search_terms.csv
python src/inbound_team.py meta --budget 3000 [--avatars inherited,rental] # a Meta plan to build by hand
python src/inbound_team.py lead --json payload.json                    # what the intake would do with a lead
```

Add `--example` to any command to try it on the invented business.

## Community skills

The same engine ships as six skills in the plugin marketplace, for anyone who wants the method without
the brain: `local-seo-engine`, `local-rank-grid`, `seller-google-ads`, `seller-meta-ads`,
`seller-content-engine` and `inbound-attribution`. The skills carry copies of `src/inbound/`;
`tools/sync_inbound_skills.py` keeps them the same and a test fails when they drift.

## Where things live

- Engine: `src/inbound/` (the portable core uses the standard library and requests only).
- Brain wiring: `src/agents/autopilot/inbound_*.py` (stages), `src/agents/workflows/` (the 39 workflows),
  the hook routes in `src/agents/brain.py` (`/hooks/inbound/...` for leads, `/hooks/datasift/.../inbound-conversion`
  for status changes).
- The seller avatars: `src/inbound/avatars.py`, written out as [seller avatars](inbound/seller-avatars.md).
- History: `<AGENTS_DATA_DIR>/inbound/inbound.db` (`/data/inbound` on the box): every grid scan, review
  seen, lead received, draft and daily snapshot, with the files the team made beside it.
- Employees' briefs: `team/inbound/`, `team/ads/`, `team/seo/`, `team/content/` (each `CLAUDE.md`).

## Not built yet

- Creating a Meta campaign by API (it needs the media uploaded and is a large outward write); the plan is
  for a person to build.
- An automatic retraction when a closed deal falls through (there is no reliable status for it yet, and
  Google's Data Manager API documents no retraction): restate it by hand on the same order id.
- Lookalike audiences: Meta allows none in the Housing category and Google takes only first-party lists, so
  the team builds the seller seed, a prospects custom audience and the stage events instead (the [paid ads
  playbook](inbound/paid-ads-playbook.md), Audiences).
- Sending review asks: a released ask is handed to a person to text or email, since this build has no
  texting integration of its own.
- The KPI sheet's lead and deal credit reads the call log and does not yet show the inbound channel beside
  the outbound lanes; the intake writes `Deal Channel` and `Lead Generated By` ("Inbound: <channel>") so the
  data is there.
- Reading a YouTube link directly needs `yt-dlp` on the box; without it, post the caption file.
