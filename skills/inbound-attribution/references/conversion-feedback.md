# Sending CRM stages back to the ad platforms

Ad platforms find more of whatever you report as a success. Report only form
fills and they find more form fillers; report qualified sellers, appointments
and contracts and they find more sellers. This skill computes the stage counts
and costs; uploading them is a separate, deliberate step a person sets up.

## The stage map

| CRM stage | Google conversion action | Meta event | Value at a $15,000 fee |
|---|---|---|---|
| Lead (a form, or a call over 60 seconds) | Web lead, call 60s+ | Lead (server-side, only once the lead passes your junk checks) | none |
| Qualified | Qualified Lead | Qualified Lead | $900 (6% close) |
| Appointment set | Appointment Set | Appointment Set | $2,700 (18%) |
| Offer made | Offer Made (secondary) | Offer Made | $4,500 (30%) |
| Contract signed | Contract Signed | Contract Signed | $11,250 (75%) |
| Closed | Deal Closed | Deal Closed | the actual fee |

A stage's value is the share of sellers at that stage who eventually close,
times your average fee per deal. The percentages above are starting figures;
recompute them quarterly from your own numbers (`attribution.py rollup` gives
the stage counts by channel, and `attribution.py bidding --average-fee N`
prints the values). "Sold" in a CRM that means someone else bought the house is
never a closing.

## Google

- Store the gclid, gbraid or wbraid, UTM tags, landing page and keyword on
  every lead for life.
- One conversion action per stage; one primary goal at a time (leads first,
  qualified leads once there are about 30 a month).
- Upload daily, or within minutes of a status change, with the conversion time
  and value. New integrations must use Google's Data Manager API (since June
  2026 the old Google Ads API upload fails for accounts not on Google's
  allowlist); enhanced conversions for leads add a hashed email or phone. Google
  checks the events after it answers, so read each request's result about 30
  minutes later: an accepted request is not an accepted conversion.
- Google drops click uploads after 90 days and enhanced lead uploads after 63,
  so the contract stage carries the value signal for slow closings.

## Meta

- Send every stage, the first lead included, through the Conversions API for
  CRM: the stage name, the time it happened, the CRM as the source, and Meta's
  lead id for instant form leads (its strongest key), plus hashed email and
  phone.
- Meta rejects events older than 7 days or timed before the lead.
- Only qualified results should reach Meta as conversions; a junk lead sent as
  a success trains it to find more junk.

## Checks before trusting it

- A test lead appears in the CRM, in each platform's test tools, and in this
  skill's rollup under the right channel.
- Upload errors and match rates are read every day: an accepted upload is not
  the same as a matched one.
- An alarm when uploads stop: a dead token with no alarm means weeks of lost
  signal.
