---
name: seller-google-ads
description: >
  Plan Google search ads for seller leads for a company that buys houses, without touching an ad account. Writes the keyword universe by intent and place (we buy houses, sell fast, as-is, inherited, tenants, no agent), the negative list that keeps buyers, renters, job seekers and wholesaling students off the budget, responsive search ads held to Google's 30 and 90 character limits and the seller copy rules, and a paused Google Ads Editor import file, and mines the search terms report for new negatives. Trigger for: Google Ads for motivated sellers, PPC campaign for we buy houses, seller keywords, negative keywords, responsive search ad copy, check my ad headlines, Google Ads Editor import, search terms report, wasted ad spend.
---

# Seller Google Ads

A Google search campaign for homeowners who want to sell, built as a file you
review before anything runs. It writes the keywords by intent and place, the
negatives, one responsive search ad per ad group, and the campaign settings
into a CSV that Google Ads Editor imports with everything paused.

It never touches an ad account, never calls an API and never spends a dollar.
A person imports the file, reviews every row, posts it in Editor and turns the
campaign on.

Use it when someone says "set up Google Ads for motivated sellers", "what
keywords should a we buy houses company bid on", "write my ad headlines",
"check these ads", "build a Google Ads Editor import", or "what search terms
are wasting money".

## What you need

- Python 3.10 or newer. Nothing to install and no key.
- A business profile: copy `data/example_profile.json` to your own file. The
  ads read `service_area` (state, cities, counties: every keyword and the
  `{City}` in the ads come from it), `business.site` (the landing page) and
  `ads.google_monthly_budget` or `ads.monthly_budget` (or pass `--budget`).
  `keywords.extra` adds your own phrases. `--example` runs on the invented
  "Example Home Buyers".
- Google Ads Editor (free, from Google) to import the file.

Replace `SKILL_DIR` below with this skill's folder (for example
`~/.claude/skills/seller-google-ads`). Files go to
`~/SiftStack/inbound/google_ads` unless you pass `--out` (or set `INBOUND_OUT`).

## Run it

```bash
# What the profile allows. Free.
python SKILL_DIR/scripts/google_ads.py doctor --profile me.json

# The keyword groups, the negatives, and the brand names never to write in an ad.
python SKILL_DIR/scripts/google_ads.py keywords --profile me.json --csv keywords.csv

# The whole campaign as a paused Google Ads Editor file ($2,250 a month is about $74 a day).
python SKILL_DIR/scripts/google_ads.py build --profile me.json --budget 2250 --out google-ads

# One ad group's default ad with your place filled in, or check your own lines.
python SKILL_DIR/scripts/google_ads.py copy --profile me.json --group as_is
python SKILL_DIR/scripts/google_ads.py check --headline "Sell Your House As-Is" \
    --headline "Pick Your Closing Date" --headline "A Local Home Buyer" \
    --description "Sell your house as-is. No repairs, no cleaning, no agent fees."

# The weekly search terms export (CSV from Google Ads) mined for negatives.
python SKILL_DIR/scripts/google_ads.py terms --csv search_terms.csv --min-cost 10

# Prove the default ad lines still fit once your longest place name is in them.
python SKILL_DIR/scripts/google_ads.py bank-check --profile me.json
```

`build` exits 1 when any ad breaks a rule, with the reason; fix the copy or the
profile and build again.

## What the build contains

- **One search campaign, or two,** Search network only, a daily budget from the
  monthly one shared by ad group count, Maximize clicks with a bid limit to
  start, the service area's cities and counties as locations, everything
  paused. When the inherited, co-owned or date-to-sell-by groups are in the
  build they go in a second "| Situations" campaign that takes **no audience
  lists**: Google treats searches about a death, a divorce or debt as
  sensitive, so that campaign uses no customer lists, data segments or
  expansion.
- **Ad groups by intent:** core ("we buy houses", "cash home buyers"), speed
  ("sell my house fast"), as-is, no agent, valuation, and one group per seller
  avatar (inherited, tenants, condition, relocation, vacant, co-owned,
  foreclosure), each phrase typed with your places and "near me". Searches
  about a death ("sell house after death", "executor selling house") go to the
  inherited group; FSBO and expired-listing searches are negatives.
  Each avatar group's final URL carries `?a=<avatar>`, so the page and the lead
  know which seller clicked. `--no-situations` leaves the avatar groups out.
- **Exact and phrase match** by default (`--match`); an avatar's exact seeds go
  in exact match only. Add broad only after the account has about 30 qualified
  leads in 30 days on Smart Bidding.
- **Bidding climbs one step at a time:** Maximize clicks under 15 conversions
  in 30 days, Maximize conversions from 15, a target cost per acquisition from
  30, Qualified Lead as the only primary goal once 30 qualified leads a month
  are uploaded, and Maximize conversion value once 15 value-bearing conversions
  near the deal come back. Move a target 15 to 20% at most, every 14 days at
  most.
- **Negatives:** buyers and renters, the listing portals, jobs and courses,
  finance shoppers, goods and services that are not you, and foreclosure
  listings. Agent searches are negated as phrases, so "sell my house without a
  realtor" still matches.
- **One responsive search ad per ad group** from a copy bank that already
  passes every check: up to 15 headlines and 4 descriptions, a line left out
  (never cut mid-word) when your place makes it too long.

The structure, bidding and budgets: `references/campaign-structure.md`. The ad
rules and the words never to use: `references/copy-rules.md`. Weekly upkeep and
conversion tracking: `references/search-terms-and-tracking.md`.

## Guardrails

- **Nothing runs until a person turns it on.** The file imports paused; a
  person reviews and posts it in Editor.
- **Responsive search ad limits:** 3 to 15 headlines of 30 characters at most,
  2 to 4 descriptions of 90, display paths of 15. No exclamation mark in a
  headline, no phone number or email in ad text (use a call asset), no
  shouting, no repeated punctuation.
- **Housing rules:** no targeting by age, gender, parental or marital status or
  ZIP code. Target the counties and cities you serve.
- **Never say the searcher is in a hard situation.** A situation ad group may
  echo the search in neutral words ("Sell an Inherited House"); the copy talks
  about the house and the offer.
- **No claims you cannot stand behind:** no "top dollar", "highest offer",
  "guaranteed", "close in 7 days" or "stop foreclosure". Never offer to stop or
  delay a foreclosure, and never imply ties to a lender, a court or the
  government.
- **Other companies' names and registered marks** never go in ad text (the
  keyword list prints them).
- **Fair housing:** no wording about who you buy from or who lives in an area.

## When something looks wrong

- **`build` reports problems.** Each line names the ad group and the rule.
  Usually a long place name pushes a line past 30 characters: `bank-check`
  shows which, and `copy --group` shows what survives.
- **No locations in the build.** Set `service_area.cities` or `counties` and
  `state` in the profile.
- **"no final URL".** Set `business.site` or pass `--final-url`.
- **Editor rejects the import.** Open the CSV and check the columns; Editor
  wants the file as written, comma separated, with its header row.

## More

The same engine runs SiftStack's inbound team in Slack:
https://github.com/DataSift-Ty-Personal/SiftStack/blob/main/docs/inbound-team.md
and the paid ads playbook,
https://github.com/DataSift-Ty-Personal/SiftStack/blob/main/docs/inbound/paid-ads-playbook.md
