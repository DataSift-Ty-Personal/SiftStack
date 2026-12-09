---
name: seller-meta-ads
description: >
  Plan Facebook and Instagram lead ads for sellers for a company that buys houses, inside Meta's Housing special ad category. Built from micro setups: one ad set at $50 a day per seller avatar (inherited house, needs work, rental with tenants, empty house, moving on, co-owned, a date to sell by), one creative each whose first line names the avatar, each ad set excluding its own video's viewers. Covers the targeting the category allows (no age, gender or ZIP code, a 15 mile radius at least, no lookalikes), copy that never says the reader is in a hard situation, an instant form with the address first, and the ladder a winner climbs ($50, $100, $150, $200, then 20% a day). Writes a page to build from in Ads Manager with everything paused; never touches an ad account. Trigger for: Facebook ads for motivated sellers, Meta lead ads for we buy houses, housing special ad category, seller avatars, ad copy check, lead form, Meta budget, which ad sets to step up or pause.
---

# Seller Meta ads

A Facebook and Instagram campaign for homeowners who might sell, planned as a
page a person builds from in Ads Manager. Meta treats an ad from a company that
buys houses as a housing ad, so the plan runs in the Housing special ad
category and uses only the targeting that category allows.

It never touches an ad account, never calls Meta and never spends. A person
builds the campaign, declares the category, keeps it paused, previews it on a
phone and turns it on.

Use it when someone says "plan Facebook ads for motivated sellers", "which
seller should my first ad call out", "is my ad allowed under the housing
category", "check this ad copy", "build my lead form", "how should I split a
Meta budget", or "which ad sets should I step up or pause".

## What you need

- Python 3.10 or newer. Nothing to install and no key.
- A business profile: copy `data/example_profile.json` to your own file. The
  plan reads `service_area` (counties and cities name the place; `center` and
  `radius_miles` place the pin), `business.site` (where the ads send people,
  and the form's privacy link), `ads.meta_ad_account`, `ads.meta_page_id`,
  `ads.meta_pixel_id`, `ads.meta_monthly_budget` or `ads.monthly_budget`, and
  `ads.target_cpl` (your target cost per qualified lead, for `judge`).
  `ads.meta_micro_daily` (50) and `ads.meta_ad_set_max_daily` (250) change the
  micro setup's daily budget and the top of the ladder. `--example` runs on the
  invented "Example Home Buyers".

Replace `SKILL_DIR` below with this skill's folder (for example
`~/.claude/skills/seller-meta-ads`). Files go to `~/SiftStack/inbound/meta_ads`
unless you pass `--out` (or set `INBOUND_OUT`).

## Run it

```bash
# What the profile allows. Free.
python SKILL_DIR/scripts/meta_ads.py doctor --profile me.json

# The whole campaign as a page to build from: $4,560 a month is three micro setups.
python SKILL_DIR/scripts/meta_ads.py plan --profile me.json --budget 4560 --out meta-ads
python SKILL_DIR/scripts/meta_ads.py plan --profile me.json --budget 1520 --avatars rental --base as_is

# The seven seller avatars: each callout and the one visual to film.
python SKILL_DIR/scripts/meta_ads.py avatars --profile me.json

# The base angles every avatar version is built on, each line checked.
python SKILL_DIR/scripts/meta_ads.py angles --profile me.json

# Check your own primary text or headline under the Housing category rules.
python SKILL_DIR/scripts/meta_ads.py check --text "We buy houses in Knox County as they are. Pick the day you close."
python SKILL_DIR/scripts/meta_ads.py check --headline --text "Sell your house as-is"

# How a monthly budget becomes micro setups, and the instant form.
python SKILL_DIR/scripts/meta_ads.py budget --monthly 4560
python SKILL_DIR/scripts/meta_ads.py form --profile me.json

# Each live ad set judged: pause, step back, rotate, fix the opening, refresh, step up or hold.
python SKILL_DIR/scripts/meta_ads.py judge --profile me.json --csv adsets.csv --target-cpl 150
```

`plan` exits 1 when the spec breaks a rule, with the reason. `judge` reads a
CSV with one ad set a row: `name, spend, leads, hours_live, days_live,
impressions, link_ctr, weekly_frequency, spend_3d, leads_3d, spend_7d,
leads_7d, daily_budget` (leads are qualified leads from your CRM, not Meta's
raw count), and says the rung each ad set moves to.

## What the plan contains

- **One campaign** with the Leads objective, the Housing special ad category,
  budgets on the ad sets (none on the campaign), lowest cost bidding, Facebook
  and Instagram feeds, stories and reels (never the Audience Network),
  everything paused.
- **Micro setups.** Each is one ad set at $50 a day with one creative. The live
  count is the monthly budget divided by $1,520 ($50 a day for a month), at
  least one; money past whole setups is headroom for stepping a winner up.
  Each ad set excludes the people who watched three seconds of its own video
  in the last 365 days, so a person sees each version once. Your CRM's own list
  is excluded so the ads look for new sellers.
- **The ad is the targeting.** Each micro setup names one seller avatar in its
  first line and first five seconds (spoken and on screen): the house and what
  the owner is doing with it, never their money, health, age, marriage or a
  death. The slots fill in launch order; with three or more live, one runs the
  base ad with no callout as the control. The rest wait on the bench.
- **Versions** change the callout and one visual element, nothing else, and are
  built on the proven winning ad (the lowest cost per qualified lead once
  judged). Run each ad from a page post so the proof stacks on one post; the
  face in the ad is the face on the page, and real people film every version.
- **The instant form** for when no landing page is ready: the property address
  first, then the county (with "Somewhere else" closing the form as a
  non-lead), the condition, who lives there, the timeline and whether they own
  it, then name, phone and email, the consent words beside the phone field, a
  privacy link, and a thank-you that says what happens next.
- **The ladder** and the judging rules, and a launch checklist.

The Housing category and the copy test: `references/housing-category.md`.
Structure, creative and the ladder: `references/structure-and-rules.md`.
Forms and sending CRM stages back to Meta: `references/lead-forms-and-tracking.md`.

## The ladder

Judge on cost per qualified lead from your CRM against your target. Never
inside 72 hours or before one target is spent; daily calls read the last 3
days, weekly calls 7 days and the ad set's whole life.

- **Step up** a rung ($50, $100, $150, $200, then 20% a day to the cap) when
  the 3-day cost per qualified lead is at 0.8 of target or better on 2 or more,
  or the 7-day is at target or better on 3 or more.
- **Step back** a rung after 7 days or 3 targets of spend when the 3-day cost
  is 1.5 targets or worse. Step back before pausing.
- **Pause** on the first rung once 3 targets are spent with no qualified lead
  after 7 days. **Rotate** an ad set costing 2.5 times the best one's.
- **Fix the opening** under a 0.7% link click rate after 2,000 impressions;
  **refresh** past 3 views a person a week.
- One change per ad set per day.

## Guardrails

- **Housing special ad category on every seller campaign,** retargeting set and
  boosted post. Meta pauses housing ads run without it.
- **Targeting the category allows only:** age fixed at 18 to 65 and older, all
  genders, no ZIP codes, a city, county or pin with at least a 15 mile radius,
  **no lookalike audiences** (nothing replaced them), almost no detailed
  targeting. Custom audiences may be included or excluded; confirm in Ads
  Manager whether one may be an audience suggestion.
- **Never assert or imply the reader's personal attributes:** money trouble,
  health, age, a death in the family, a divorce. "Behind on payments?" and
  "Inherited your parents' house?" are refused; "inherited" about the house
  ("Selling an inherited house in Knox County?") goes to a person first; "We buy
  houses in your county as-is" passes.
- **Never offer to stop or delay a foreclosure,** never claim a price ("top
  dollar"), never manufacture urgency.
- **The form never asks** about the mortgage, payments, income, age or marital
  status.
- **Consent to calls and texts** is an optional checkbox beside the phone field,
  naming your business. Counsel reviews the wording.
- **A person turns it on and a person changes budgets.** One change per ad set
  per day.
- **Meta changes these rules.** The limits are dated in the plan; confirm them
  in Ads Manager before launch.

## When something looks wrong

- **`plan` lists "missing".** Fill those profile keys (the ad account, page,
  pixel, site) before building; the plan still writes.
- **One live ad set only.** Under $1,520 a month it is one micro setup; judge it
  on weeks, not days, and add setups as the budget grows.
- **Every check fails on "situation" words.** Talk about the house (its
  condition, the closing date, no showings), never the person's circumstances.
- **`judge` says too_early.** It waits 72 hours and one target cost per lead
  before judging anything.

## More

The same engine runs SiftStack's inbound team in Slack:
https://github.com/DataSift-Ty-Personal/SiftStack/blob/main/docs/inbound-team.md
and the paid ads playbook,
https://github.com/DataSift-Ty-Personal/SiftStack/blob/main/docs/inbound/paid-ads-playbook.md
and the seller avatars,
https://github.com/DataSift-Ty-Personal/SiftStack/blob/main/docs/inbound/seller-avatars.md
