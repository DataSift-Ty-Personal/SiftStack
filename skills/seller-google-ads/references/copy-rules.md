# Ad copy rules for seller search ads

`google_ads.py check` runs every rule below on your own lines; the default ads
from `copy` and `build` already pass them.

## Responsive search ad limits

- 3 to 15 headlines of 30 characters at most; Google shows up to 3.
- 2 to 4 descriptions of 90 characters at most; Google shows up to 2.
- Display paths of 15 characters, one word each.
- Keyword insertion written as `{KeyWord:default}`, with a default that fits.
- No duplicate headlines. Pin as little as possible: pinning cuts the
  combinations Google can test.

## House style

- No exclamation mark in a headline, no repeated punctuation, no word in all
  capitals unless it is an acronym people write that way.
- No phone number or email in ad text. Use a call asset.
- No emoji, no em or en dash, none of the stock marketing words that read
  machine-written.
- Title Case is normal for headlines; every claim must be typical.

## Claims a cash buyer cannot make

Google's misrepresentation rules ban improbable results, unavailable offers and
implied ties to a lender, a court or the government; egregious cases are
suspended without warning. Its clickbait rules ban using negative life events
to induce fear.

| Risky | Say instead |
|---|---|
| Cash offer in 24 hours | Request a cash offer |
| Close in 7 days, guaranteed | Pick your closing date |
| We pay top dollar | No agent commissions |
| Stop foreclosure now | Sell before a deadline (and say you are not a lender, law firm or loan modification service) |
| No fees, no costs | We pay closing costs (only if every contract says so) |
| Avoid probate | We can work with your attorney and the probate timeline |

Never offer to stop or delay a foreclosure: state foreclosure-rescue laws and
federal mortgage relief rules regulate anyone who does, and selling a purchase
as relief invites both.

## Never say the searcher is in a hard situation

Bidding on "sell inherited house" is fine. The ad may echo the search in
neutral words ("Sell an Inherited House"), then talk about the house and the
offer: as-is, no repairs, no showings, the closing date the seller picks, a
local buyer. It never says "your parents passed", "behind on payments?" or "you
can't afford repairs".

Campaigns centered on debt, divorce or death fall into Google's sensitive
categories: no audience lists, customer lists or lookalikes there.

## Superlatives and numbers

"Best", "number one", "fastest" and "most trusted" need a third-party source.
A number (houses bought, years in business, days to close, reviews) must be
true and typical for your business; a template never invents one.

## Other companies' names

Registered marks and competitors' brand names never go in your ad text or your
slogan, even when bidding on them is allowed. `google_ads.py keywords` prints
the list the engine checks against.

## Fair housing

No wording or imagery about who you buy from or who lives in an area (no
"seniors", "widows", "family neighborhood"). Target whole counties and cities,
and run one offer process for everyone.
