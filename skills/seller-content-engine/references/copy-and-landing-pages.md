# Seller copy rules and the landing page rubric

## The voice

Plain, warm and local, at about a fifth grade reading level. One idea and one
ask. A button that names what they get ("Get my offer", never "Submit"). Real
proof traced to real facts. No em or en dashes, no emoji, no shouting, none of
the stock marketing words that read machine-written ("seamless", "tailored
solution", "don't hesitate").

## What changes when the reader is a homeowner

- **Feel found, not targeted.** Outreach never mentions a list, a record, a
  court filing, an obituary, a tax bill or a vacancy. Inbound content (a page,
  a video, a post someone searched for) may describe a situation, in neutral
  third person, never as a claim about the reader.
- **No investor words:** wholesale, assignment, ARV, comps, motivated seller,
  lead, distressed.
- **Honest comparison:** "we're investors, so we usually offer less than a
  listing might bring; you get speed, certainty and no repairs". This builds
  more trust than any guarantee.
- **No price claims and no guarantees:** never "top dollar", "highest offer",
  "guaranteed offer". Say "getting an offer costs nothing and you don't have to
  take it".
- **No manufactured urgency:** no "act now", no countdowns, no "offer expires".
- **Numbers about time and process only,** and only when true for your
  business (the profile's `facts`).
- **Never offer to stop or delay a foreclosure.**
- **Fair housing:** never describe who you buy from ("seniors", "widows") or a
  neighborhood by who lives there. Pages carry an Equal Housing Opportunity
  line in the footer.
- **Privacy in public:** no seller names, addresses or house photos without
  written consent; testimonials signed with a first name and a town only.

`content_engine.py check` runs these rules on any title, post or page copy.

## The landing page rubric (100 points)

`content_engine.py landing-score` scores a page on what it shows:

| Dimension | Points | What earns them |
|---|---|---|
| Outcome and certainty | 15 | what the seller gets, plainly |
| Local proof | 15 | first name and town reviews, a true count of houses bought (capped when proof cannot be traced) |
| Time to close | 8 | the timeline, true for you |
| Effort removed, simplicity | 12 | no repairs, no showings, no cleaning, one path |
| Headline and message match | 12 | the market and the outcome in 14 words or fewer, matching the ad |
| What we cover | 8 | only true items (capped on anything untrue) |
| Honest comparison and risk | 8 | the honest tradeoff (capped on "top dollar" or guarantees) |
| Form and call to action | 12 | address first, 4 required fields or fewer, "Get my offer", consent words, a thank-you page that says what happens next |
| Voice and compliance | 10 | any rule that blocks fails the whole page |

Under 70: do not ship. 85 or more: ships. What code cannot judge (is every
promise true, is every testimonial real and consented) is listed for a person
and never scored as a pass.

## Questions the page answers before they call

Is this a scam? How did you get my information? Will you lowball me? Will you
back out after the walkthrough? Do I pay anything? Will my neighbors know?
Keep a "not ready yet" path so a no is respected.

## The form

- The property address first, with autocomplete; then first name, phone and
  email (optional).
- Four required fields at most.
- The consent words beside the phone field, as an optional checkbox naming the
  business: calls and texts, possibly automated, consent is not a condition of
  any sale, message and data rates, how to opt out. Counsel reviews them.
- Hidden fields that keep the ad's click id and UTM tags, so the lead is
  credited to its source.
- A thank-you page that says who calls, how soon, and what they will ask.

`content_engine.py landing-brief` plans a new page with all of this, and marks
every fact the profile does not hold as a placeholder instead of inventing it.
