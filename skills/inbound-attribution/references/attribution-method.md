# How credit is assigned and channels are judged

## Evidence, strongest first

A lead's channel is decided by the first piece of evidence it carries, in this
order. The evidence is kept with the lead, so any credit can be traced back.

1. **A click id.** gclid, gbraid or wbraid is Google Ads; msclkid is Microsoft
   Ads; fbclid with a paid medium (or no medium) is Meta.
2. **A tracking number** the seller dialed, mapped to its channel in the
   profile's `tracking_numbers`.
3. **A Meta lead form** (the payload came from a Meta lead ad).
4. **UTM tags:** the source and medium (a paid medium such as cpc or
   paid_social means the paid channel; otherwise the organic one). A campaign
   tag naming the Business Profile credits the profile.
5. **The referrer:** Google, Bing or DuckDuckGo is organic search; Facebook,
   Instagram, Nextdoor or YouTube is social; ChatGPT, Perplexity, Gemini or
   Copilot is an AI answer.
6. **What the seller said:** "a letter" is direct mail, "your sign" is signs,
   "a friend" is a referral, "Facebook" is Meta, "Google" is organic search.
7. **A website form with no source,** then **unknown.**

## Capturing the evidence

- **Hidden form fields** for the click ids (gclid, gbraid, wbraid, fbclid,
  msclkid), the UTM tags, the landing page and the referrer, filled by a small
  script on the page and stored on the CRM record for life.
- **Two cookies** where the site allows it: a first-touch one that is never
  overwritten and a last-touch one that is. Credit the first touch; keep the
  last for reference.
- **Call tracking:** a tracking number as the Business Profile's primary phone
  and your real local number as the additional phone; dynamic number insertion
  on the website (the page's HTML keeps the real number, a script swaps it per
  source); never a tracking number on a directory listing. Use local tracking
  numbers that ring your own phones.
- **Tag the Business Profile's website link,** for example
  `?utm_source=google&utm_medium=organic&utm_campaign=gbp-profile`. Untagged
  profile visits usually land as direct traffic.
- **Ask** "how did you hear about us?" on the first call, and store the answer.

## Judging a channel

- **On contracts and deals, not leads.** A cheap lead that never becomes a
  contract is expensive. Shift budget toward the lowest cost per contract, not
  the lowest cost per lead.
- **By cohort.** A month's spend against the deals that month's leads
  eventually close, read about 120 days later. Judging last month's spend
  against this month's closings credits the wrong month.
- **Never on a thin sample.** Cost per contract with one contract behind it is
  noise. The rollup gives advice only once a channel has 20 leads or 2
  contracts.
- **Against a target.** At or under 80% of your target cost per contract there
  is room to add budget; 130% or more means cut or fix the follow-up before
  adding a dollar; in between, hold.

## Break-even

Break-even cost per lead = revenue per closed deal x closed deals / leads.
Above it, ad spend eats the whole fee. Most operators keep ad spend to a share
of gross profit per deal (about a fifth is a common ceiling), so the cost per
lead to aim for is break-even times that share. `attribution.py break-even`
does this arithmetic for any fee and close rate.

## Channel names

The rollup uses these: Google Ads, Microsoft Ads, Facebook and Instagram ads,
YouTube ads, Google Business Profile, organic search, AI answers, social
(organic), direct mail, cold calling, texting, cold email, referral, signs,
driving for dollars, pay per lead, website (direct), other, unknown. A
`channel` column in the leads CSV overrides the evidence when you already know
the source.
