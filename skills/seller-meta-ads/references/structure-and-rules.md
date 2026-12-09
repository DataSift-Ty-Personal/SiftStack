# Structure, creative and the ladder

## The structure

- **One campaign, budgets on the ad sets.** In testing, a campaign-level
  budget spent unevenly and performed far worse than budgets set per ad set.
- **One creative per ad set.** Put three ads in one ad set and delivery piles
  almost all the spend onto one of them before the others are tested. With one
  creative per ad set, the creative is the only variable.
- **Each ad set excludes its own viewers:** the people who watched three
  seconds of that ad set's video in the last 365 days. A person sees each
  version once, and the next reason to sell comes from another ad set. A still image is
  turned into a short video so the exclusion works on it too.
- **Exclude your CRM.** Upload your own list and exclude it, so the ads look
  for new sellers.
- **New versions join as new ad sets.** Never move a winner to another
  campaign: moving resets its learning.
- **Post first.** Run each ad from a post on your page, so comments and
  reactions stack on one public post. The face in the ad is the face on the
  page.
- **Placements:** Facebook and Instagram feeds, stories and reels. Never the
  Audience Network, which spends and sells nothing.
- **Attribution:** 7 days after a click, 1 day after a view.

## Micro setups

A micro setup is one ad set at $50 a day (`ads.meta_micro_daily`) with one
creative. The plan puts as many live as the monthly budget covers in whole
setups ($1,520 a month each, one at least); money past that is headroom for
stepping a winner up the ladder, and the other avatars wait on the bench to
rotate in when one is paused. Meta's delivery wants about 50 results per ad set
per week to leave learning; a seller market rarely gets there, so judge slowly.

## The ad is the targeting: seller avatars

The Housing category takes away almost all targeting, so the creative does it.
Each micro setup names one seller avatar in its first line and its first five
seconds, spoken and on screen. An avatar is named by the house and what the
owner is doing with it, never by their money, health, age, marriage or a death:

1. Inherited house: "Selling a family house nobody plans to live in?"
2. Needs work: "Got a house that needs more work than you want to take on?"
3. Rental with tenants: "Own a rental with tenants in it?"
4. Empty house: "Own a house that's sitting empty?"
5. Moving on: "Moving, and need the house sold on your schedule?"
6. Co-owned house: "Selling a house you own with someone else?"
7. A date to sell by: "Need the house sold by a set date?" (a person reads it
   before it runs)

Anything about a death (a probate, an estate, a parent who passed away) is the
inherited house; the callout never says so. Expired listings and houses for
sale by their owner are left out on purpose: no setup runs for them.

With three or more live, one slot runs the base ad with no callout as the
control. `meta_ads.py avatars` prints each callout and the one visual to film.

## Versions and the base angles

A version changes the callout and one visual element (a room still full of old
furniture, a for rent sign, a tarp on a roof, moving boxes by the door) and
nothing else, so a difference in results comes from the callout. Build versions
on the proven winning ad, the one with the lowest cost per qualified lead once
judged. Everything after the first seconds is the base angle, about the house
and the offer:

1. Sell it as it is: no repairs, no cleaning, no showings.
2. Pick your closing date: no buyer's loan to wait on.
3. A local buyer you can meet: local people, straight answers.
4. No agent, no showings: the comparison with listing.
5. Any condition: the house's condition, never the owner's.
6. A rental with tenants: sold with the lease in place.

The first primary text carries one line that filters at the click: "If your
house is already listed with an agent, this is not for you."

## Creative

- 9:16 video (1080 by 1920) with a 4:5 version cut from its center, so keep
  everything that matters inside the middle band.
- Captions burned in: about eight in ten people watch with the sound off.
- The message lands in the first second: a real face, a hard cut at frame one,
  no title card, no logo intro.
- Keep the top 14% and the bottom 20% of the frame clear of text.
- Real houses and a real local face beat graphics. Real people film every
  version: no AI presenter, no cloned voice. Say "tap below" instead of reading
  out a web address.
- 30 to 90 seconds plus a 15 second cut. Turn off Meta's automatic creative
  enhancements.

## The ladder: judging, stepping and pausing

`meta_ads.py judge` applies these to each ad set, on cost per qualified lead
from your CRM against your target. Daily calls read the last 3 days; weekly
calls 7 days and the ad set's whole life.

- **Too early:** live under 72 hours, or spent less than one target cost per
  lead. Never judge before both.
- **Step up:** the 3-day cost per qualified lead at 0.8 of target or better on
  2 or more, or the 7-day at target or better on 3 or more: up one rung ($50,
  $100, $150, $200, then 20% a day to the cap, $250 by default).
- **Step back:** after 7 days or 3 targets of spend, the 3-day cost at 1.5
  targets or worse (or no qualified lead on 1.5 targets of spend): down a
  rung. Step back before pausing.
- **Pause:** on the first rung, three target costs spent and no qualified lead
  after 7 days.
- **Rotate:** once judged, a cost per lead 2.5 times the best ad set's;
  replace it with a version of the winner.
- **Fix the opening:** a link click rate under 0.7% after 2,000 impressions
  means the first seconds are generic; replace them.
- **Refresh:** each person seeing it more than 3 times a week; put a new
  opening on the same body.
- **Hold:** everything else.

Judge on qualified leads from your CRM, not Meta's lead count alone. One change
per ad set per day. A winner gets a new opening on the same body every two to
four weeks.

## Launch checklist

1. A test lead shows up in the CRM and in Meta's test events (browser and
   server deduplicated) and in your lead source report.
2. The page or form matches the ad's promise, and the consent words sit beside
   the phone field.
3. The campaign declares the Housing special ad category.
4. Every line passes the seller copy rules: no situation, no price, no rescue,
   no deadline.
5. Search all copy for dashes and dates; evergreen copy carries no date.
6. Publish paused and preview on a phone with the sound off.
7. A person turns it on.
