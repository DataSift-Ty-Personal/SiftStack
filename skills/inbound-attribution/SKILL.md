---
name: inbound-attribution
description: >
  Know where every inbound seller lead came from and what each channel really costs. Normalizes any lead form payload (a website form, a Meta lead ad, a Google lead form, call tracking, a Zapier hook) into one shape with the consent it carried and whether you may text or autodial the lead, credits each lead to its channel by the strongest evidence (click id, tracking number, UTM tags, referrer, what the seller said), and rolls leads and spend up into cost per lead, appointment, contract and deal by channel, with the break-even cost per lead. Also writes the capture script your forms need, says which Google bid strategy your volume has earned and what each stage is worth as a conversion value, and holds a number against what's normal. Contacts nobody. Trigger for: lead source tracking, marketing ROI by channel, cost per lead or per deal, break-even cost per lead, TCPA consent on a lead form, tracking pixel and hidden fields, bid strategy, is my cost per lead normal.
---

# Inbound attribution

Every channel claims the deal. This skill decides from evidence: the click id
the ad left on the lead, the tracking number the seller dialed, the UTM tags on
the landing page, the referrer, and last what the seller said. The first piece
of evidence wins and is kept, so every credit can be traced back.

Then it rolls leads and spend up by channel into cost per lead, appointment,
contract and closed deal, and the most a lead can cost before a channel loses
money. A channel is never judged on a thin sample.

It reads files you export and writes a report. It never contacts a lead, never
uploads a conversion and never touches an ad account. No key, no network.

Use it when someone says "where are my leads coming from", "which marketing
channel is worth it", "what does a deal cost me from Google versus Facebook",
"what is my break-even cost per lead", "can I text this lead", or "normalize
these form submissions".

## What you need

- Python 3.10 or newer. Nothing to install and no key.
- Exports: lead form payloads as JSON (one object or a list), a leads CSV (one
  lead a row) and, for costs, a spend CSV (`channel, spend`).
- Optional: a business profile (`--profile`, or `--example` for the invented
  "Example Home Buyers"). It supplies `tracking_numbers` (ten digits to a
  channel name, so a call to a tracking number credits that channel),
  `ads.average_fee` and `ads.target_cost_per_contract`.

The leads CSV columns it reads (all optional except at least one source
column): `stage` (lead, appointment, offer, contract, closed; words like
"under contract" and "closed" are understood), `fee` (on closed deals),
`channel` (when you already know it), `utm_source`, `utm_medium`,
`utm_campaign`, `gclid`, `gbraid`, `wbraid`, `fbclid`, `msclkid`, `landing_url`,
`referrer`, `tracking_number`, `heard_about`.

Replace `SKILL_DIR` below with this skill's folder (for example
`~/.claude/skills/inbound-attribution`). Reports go to
`~/SiftStack/inbound/attribution` unless you pass `--out` (or set
`INBOUND_OUT`).

## Run it

```bash
# What the profile supplies, and the columns read. Free.
python SKILL_DIR/scripts/attribution.py doctor --profile me.json

# One payload or a list: the clean lead, its channel and evidence, and whether you may text it.
python SKILL_DIR/scripts/attribution.py lead --json payload.json --source meta_lead_ad --save

# Leads and spend rolled up by channel, with break-even cost per lead and advice per paid channel.
python SKILL_DIR/scripts/attribution.py rollup --profile me.json --leads leads.csv --spend spend.csv --out attribution

# The most a lead can cost: at a $12,000 average fee and 20 leads per closed deal.
python SKILL_DIR/scripts/attribution.py break-even --average-fee 12000 --leads-per-deal 20 --spend-share 20

# The capture script for every page with a form (click ids, utm tags, the avatar parameter, for 90 days).
python SKILL_DIR/scripts/attribution.py snippet --pixel-id 123456789 --google-tag AW-123456789

# Which Google bid strategy your last 30 days have earned, the Meta goal, and each stage's conversion value.
python SKILL_DIR/scripts/attribution.py bidding --conversions 22 --qualified 9 --meta-leads 60 --instant-form --average-fee 15000

# Is a number normal for a market this size, or what a month's budget normally buys.
python SKILL_DIR/scripts/attribution.py normal --metric google_cpl --value 210
python SKILL_DIR/scripts/attribution.py normal --google 2250 --meta 750 --market mid
```

`--source` names the sender of a payload: `website`, `meta_lead_ad`,
`google_lead_form`, `call_tracking`, `zapier`, or your own name.

## What it decides

- **The lead:** person (first, last, phone, email), house (street, city, state,
  ZIP), what they said (situation, timeline, condition, asking, message), the
  consent they gave (the words, when, from which page), and the attribution
  evidence. A field the payload does not carry stays empty; nothing is guessed.
- **May you text or autodial it:** only when the form recorded consent and kept
  the words. A call-in may be called back by hand and texted only after the
  seller agrees. No consent recorded means call by hand or email.
- **The channel,** strongest evidence first: a Google, Microsoft or Meta click
  id; a tracking number you mapped; UTM tags (a Business Profile link tagged
  `utm_campaign=gbp-profile` counts as the profile); the referrer (Google, Bing,
  Facebook, AI assistants); what the seller said ("a letter in the mail", "saw
  your sign"); a website form with no source; unknown.
- **The rollup:** leads, appointments, offers, contracts and closed deals per
  channel, spend, cost per stage, revenue, and lead to contract rate.
- **Break-even cost per lead:** revenue per closed deal (or your average fee)
  times the channel's own lead-to-deal rate. Above it, the channel spends its
  whole fee on ads.
- **Advice per paid channel,** only once it has 20 leads or 2 contracts:
  room to add budget (cost per contract at or under 80% of your target), hold,
  or cut and fix (130% of target or more).
- **The capture script:** keeps gclid, gbraid, wbraid, fbclid, msclkid, the utm
  tags, the seller avatar parameter `a`, the landing page and the referrer in
  first-party storage for 90 days; builds Meta's click cookie from the fbclid;
  reads Meta's browser id and Google's conversion linker cookie; makes one event
  id per submit; fills every form's hidden fields. The pixel fires PageView only:
  send the Lead from your server after you check it is a real seller.
- **The bidding step:** one Google goal at a time, climbed only when the last 30
  days have the volume (Maximize clicks, then conversions at 15, a target cost at
  30, Qualified Lead as the only goal at 30 qualified uploads, value at 15
  value-bearing conversions). Stage values are your fee times the share of
  sellers at that stage who close (6%, 18%, 30%, 75%, 100% by default; your own
  in the profile's `ads.stage_close_rates`).
- **What's normal:** ranges for small, mid and metro markets (cost per click and
  per lead, click and qualified rates, leads and spend per contract, speed to
  lead), each marked industry, worked out or a starting target. Your own numbers
  replace them after 20 leads.

How credit is assigned and channels are judged: `references/attribution-method.md`.
Consent, speed to lead and follow-up: `references/consent-and-follow-up.md`.
Sending stages back to the ad platforms: `references/conversion-feedback.md`.

## Guardrails

- **It contacts nobody.** Reports only.
- **Consent decides texting.** A marketing text or an autodialed call needs the
  seller's prior express written consent, captured on the form in its own
  optional checkbox naming your business, with the words kept. This skill tells
  you which leads have it; it never decides the law for you, and counsel
  reviews your consent wording.
- **Never share or sell a lead,** and never say you might.
- **Judge on contracts and deals,** never on cost per lead alone, and never on a
  handful of leads.
- **Lead data is personal data.** Keep exports out of shared folders and public
  repositories.

## When something looks wrong

- **Everything lands in "Unknown".** The leads carry no source columns. Add
  hidden fields for click ids and UTM tags to your forms, a tracking number per
  channel, and a "how did you hear about us" question.
- **A Meta lead reads "Unknown".** Pass `--source meta_lead_ad` for Meta
  payloads; their own fields carry no UTM tags.
- **"too few to judge".** Under 20 leads and 2 contracts, cost per contract is
  noise. Keep collecting.
- **Calls are not credited.** Add your tracking numbers to the profile's
  `tracking_numbers` and a `tracking_number` column to the leads CSV.

## More

The same engine runs SiftStack's inbound team in Slack:
https://github.com/DataSift-Ty-Personal/SiftStack/blob/main/docs/inbound-team.md
and the paid ads playbook,
https://github.com/DataSift-Ty-Personal/SiftStack/blob/main/docs/inbound/paid-ads-playbook.md
