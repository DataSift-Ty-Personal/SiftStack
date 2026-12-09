# Search terms, negatives and conversion tracking

## The weekly search terms pass

Export the search terms report as CSV and run `google_ads.py terms`. It flags
terms the negative list already names, and terms that spent with no conversion
and read like a buyer, renter or job search. Each suggestion says why.

Rules for adding negatives:

- Classify a term first: seller, buyer, renter, job seeker, agent, another
  town, research. Negate only the confident classes.
- Check every negative against your keywords before adding it. Never add these
  as bare one-word negatives, because each blocks real seller searches:
  rental, rent, landlord, realtor, commission, how to, investor, repair,
  estate, foreclosure, auction, tax sale.
- Ambiguous terms ("what is my house worth") are a person's call, never
  auto-blocked.
- Add the exact terms of one ad group as exact negatives in another when two
  groups compete for the same search, so each search meets its own ad.

## When to cut and when to grow

- A search term that cost one target cost per lead with no seller intent
  becomes a negative.
- A keyword at twice the target cost per lead with no lead, or three times the
  target cost per qualified lead with no qualified lead, pauses.
- An ad group above 1.5 times the target cost per qualified lead after
  $1,500 and 60 days gets new copy and a new page, or stops.
- Grow a budget 15 to 20% a week when cost per qualified lead meets target for
  two weeks and impression share lost to budget is over 20%.
- One change per campaign per 14 days; never judge on a few clicks.

## Conversion tracking that teaches Google what a seller is

Bidding learns from what you report. Report only clicks and form fills and it
finds more clicks and form fills; report qualified sellers and contracts and it
finds more of those.

1. **Store the click.** Every lead keeps its gclid, gbraid or wbraid, UTM tags,
   landing page and keyword, captured in hidden form fields and, for calls,
   through dynamic number insertion on the page.
2. **Name the stages.** One conversion action per CRM stage (lead, qualified,
   appointment, offer, contract, closed), with one primary goal at a time:
   leads first, qualified leads once there are about 30 a month.
3. **Upload daily.** Send each stage change with its time and a value. New
   integrations use Google's Data Manager route; enhanced conversions for leads
   add a hashed email or phone.
4. **Mind the windows.** Google drops click uploads after 90 days and enhanced
   lead uploads after 63, so an early stage (the contract) carries the value
   signal for slow closings.
5. **Values:** a stage's value is its close rate times your average gross
   profit per deal. Recompute quarterly.

## Benchmarks

Published figures for seller search ads vary by market and year: costs per
click from under $20 to over $100, costs per lead commonly in the low hundreds
of dollars, and roughly 10 to 20 leads per contract. Treat any outside number
as a starting assumption and replace it with your own after 90 days. Judge
channels by lead cohort (a month's spend against the deals that month's leads
eventually close, read about 120 days later) and shift budget toward the lowest
cost per contract, not the lowest cost per lead.
