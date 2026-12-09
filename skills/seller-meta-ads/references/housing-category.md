# The Housing special ad category

## Why a seller ad is a housing ad

Meta requires the Housing category for ads that market housing, and the
platforms around it are explicit that services enabling the sale of homes are
in scope. Practitioners treat every cash buyer, inherited house, probate and
vacant property ad as Housing. Declare it on every seller campaign, retargeting
set, video and boosted post. A business admin must accept Meta's
non-discrimination policy first. Run a seller campaign without the category and
it can be paused, and repeated rejections can restrict the whole business
account.

## What the category allows (US)

| Control | Rule |
|---|---|
| Age and gender | Fixed: 18 to 65 and older, all genders |
| Location | A city, county or address pin with at least a 15 mile (25 km) radius; no ZIP codes, neighborhoods or small areas; no location exclusions |
| Detailed targeting | A short list of approved interests; no behaviors or demographics |
| Lookalikes and saved audiences | Not available |
| Custom audiences | Usable for exclusions and warm audiences, never in a discriminatory way; check eligibility before relying on one |
| Bid multipliers | Not allowed |

Meta also adjusts housing ad delivery toward the eligible audience's makeup.
Plan as if that continues.

The plan reads these limits from data dated the day they were checked. Meta
changes them; confirm in Ads Manager before launch.

## Personal attributes: the copy test

Meta forbids ads that assert or imply a personal attribute: financial status,
health, age, a disability, a criminal record and more. "You" is fine when it
points at no attribute. The test applies to the primary text, the headline,
the images, the voiceover, the captions, the form intro and the landing page.

| Seller copy | Verdict |
|---|---|
| "Behind on payments? We'll buy your house." | Refused: financial status |
| "Facing foreclosure? Sell fast for cash." | Refused: financial status, and a rescue claim |
| "Struggling with taxes or liens?" | Refused: financial status |
| "Seniors: ready to downsize?" | Refused: age, and a fair housing preference |
| "Going through a divorce?" | Refused: marital status |
| "Inherited your parents' house?" | Refused: implies a death |
| "Want to sell your house as-is?" | Passes: a want, and the property |
| "Selling a rental with tenants? We can buy it with the lease in place." | Passes |

A situation word that opens a sentence speaks to the reader with "you" left
out ("Inherited a house?", "Facing foreclosure?"), and fails the same way.
`meta_ads.py check` runs this test on your own lines.

No distress imagery either: no eviction notices, no crying owners, no "for
sale by bank" signs.

## Fair housing

The Fair Housing Act bans housing ads that indicate a preference by race,
color, religion, sex, disability, familial status or national origin, and
several states add classes such as age or marital status. Target whole
counties, use one offer process for everyone, and never describe who you buy
from or who lives in an area.

## Foreclosure, guarantees and urgency

- Never offer to stop or delay a foreclosure, and never imply ties to a lender,
  a court or the government. State foreclosure-rescue laws and federal mortgage
  relief rules regulate anyone who markets that way.
- No price claims ("top dollar", "highest offer") and no guarantees.
- No manufactured urgency ("act now", "offer expires Friday").

## The form

A housing lead form cannot ask age, gender, relationship status or location
questions, so the property address is asked as its own question. Meta also bars
requests for financial details (bank, card and routing numbers); keep mortgage,
income and debt questions for the call.
