# Campaign structure for seller search ads

## Before the first dollar

- A landing page per theme with the legal business name, a local phone, how
  the process works, an honest tradeoff ("cash offers are usually below what a
  fully repaired house might list for, in exchange for speed, certainty and no
  repairs"), real reviews only, a short form with the consent checkbox, and a
  privacy policy that says lead data is never sold or shared.
- Click capture: hidden form fields for the Google click ids (gclid, gbraid,
  wbraid) and UTM tags, stored on the lead for life (see
  `references/search-terms-and-tracking.md`).
- Google advertiser verification done as the entity that signs contracts.
- Someone ready to call: first call within five minutes in business hours.

## Settings

- Search network only; search partners off at launch.
- Locations: the counties and cities you serve, with "presence" targeting
  (people in the area, not people interested in it).
- No demographic targeting: Google's housing rules forbid targeting by age,
  gender, parental or marital status or ZIP code for anything that enables the
  sale of homes.
- Calls only during staffed hours.

## Ad groups

One per intent, so the ad and the page answer the search:

| Group | Searches like | Note |
|---|---|---|
| Core | we buy houses, cash home buyers, companies that buy houses | the head terms |
| Speed | sell my house fast, need to sell my house quickly | |
| As-is | sell house as is, sell house that needs repairs | |
| No agent | sell my house without a realtor | negate agent searches as phrases only |
| Valuation | what is my house worth | early stage; low budget, its own group |
| One per seller avatar | inherited (and any search about a death), tenants, condition, relocation, vacant, co-owned, foreclosure | neutral copy; final URL carries `?a=<avatar>` |

Each avatar is one kind of seller, named by the house and what the owner is
doing with it, so the ad group, its ad, the page it links to and the first call
all speak to the same person. The inherited, co-owned and date-to-sell-by
(foreclosure) groups are about a death, a divorce or debt, which Google treats
as sensitive: the build puts them in a second "| Situations" campaign that takes
no audience lists at all, so the core campaign can still use your own customer
lists. The co-owned and foreclosure groups echo nothing about the search in
their ads ("A Simple, Private Sale").

On a small budget, run the core, speed, as-is and the most common avatars
first. Split further once the budget can afford about one target cost per lead
a day in each campaign.

## Match types

Launch on exact and phrase. Add broad match only once Smart Bidding has about
30 qualified leads in 30 days. Keep automatic text and URL expansion off at
launch: they can land clicks on blog pages and loosen matching.

## Bidding, step by step

| Step | When | Strategy |
|---|---|---|
| 1 | Under 15 conversions in 30 days | Manual CPC, or Maximize clicks with a CPC cap |
| 2 | 15 or more | Maximize conversions on leads (forms plus calls over 60 seconds) |
| 3 | 30 or more | Target CPA at the 30-day actual |
| 4 | 30 or more qualified lead imports | Qualified Lead as the only primary goal |
| 5 | Enough deal-stage conversions with values | Maximize conversion value |

Move a target 15 to 20% at most, and no more than every 14 days.

## Assets

- **Sitelinks** (25 characters, two 35-character lines): how it works, request
  an offer, inherited houses, rentals with tenants, about the team, direct sale
  versus listing.
- **Callouts** (25 characters): no repairs needed, no agent commissions, pick
  your closing date, any condition, no showings.
- **Structured snippets:** property types, and the towns you serve.
- **A call asset** on a verified local number, during staffed hours, with call
  conversions counted at 60 seconds.

## What to leave out

- **Performance Max** at launch: in lead generation it tends to buy junk leads
  and train itself on them. Test it only after search sends about 30 qualified
  lead imports a month, with lead quality data flowing back.
- **Local Services Ads:** the real estate category serves licensed agents, not
  cash buyers.
- **Display** and auto-applied recommendations.

## Budgets

Costs per click for seller searches run high and vary widely by market, from
under $20 in small markets to $100 or more in competitive metros. Plan with
ranges and replace them with your own numbers after 90 days. A useful planning
line: cost per click divided by the landing page's conversion rate is your cost
per lead (a $25 click at 12% is about $208 a lead), and leads per contract
decides what a contract costs. Judge the channel on cost per contract and per
deal, never on cost per lead alone.

Above about 85% search impression share, extra money is better spent on other
channels than on loosening match types.
