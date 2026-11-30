# Putting Visual Distress to work

The score answers one question: how run down does this house look from the
street? That is the question a driving for dollars route answers, and it has
always been a strong one. A house the owner cannot or will not keep up is often
a house the owner would sell. This playbook is how to spend the score well.

## 1. What the score is, and what it is not

It is DataSift's model reading one Google Street View photo of the house. It
returns a score from 0 to 100 and nine parts: looks rough overall, looks
abandoned, roof, siding and paint, windows, overgrown, cluttered yard, driveway
and walks, and dated. Two photo checks (photo quality, house visible) say whether
the photo could judge the house at all.

It is not a reason to sell. A run-down house with a happy owner is still a no.
The score is strongest beside a reason: vacancy, an estate, long ownership, taxes
owed, a landlord who is tired, an owner who lives out of state.

It is not a repair number. One photo from the street cannot see a foundation or
a kitchen. Use it to choose who to call, then walk the house.

## 2. Who to score first

Scoring costs money on most accounts, and every record a run takes is charged,
including houses with no Street View photo. Score the records where condition
changes what you do next, in this order:

1. **The lists you already work.** They are records already, so nothing has to be
   pulled in, and the score reorders work you are paying for anyway. Your hottest
   call list, foreclosures and probates, vacant, absentee owners, tired landlords.
2. **Estates and inherited houses.** Heirs often leave a house as it was. A high
   score on a probate or obituary record is a strong pairing.
3. **Long ownership plus another signal.** Twenty years in the house and free and
   clear, or a senior owner, or an out-of-state owner.
4. **A driving for dollars sweep.** Older single-family houses in the ZIP codes
   you buy in, built before about 1990, owned ten years or more, not listed, not
   sold in the last two years. Pull them into your account first (SiftMap, with
   the free quote before the pull), then score them, then keep the ones at 60 and
   up.

Do not score:

- Condos, apartments and other non-single-family records (the model does not
  score them, and the run still charges them; the tool leaves them out unless you
  add `--any-type`).
- New builds, roughly 2010 and later. They rarely look rough.
- Houses listed for sale or sold in the last two years.
- Rural roads with no Street View coverage, until the rest is done. A record with
  no photo is charged and comes back with no score.
- Anything you would never market. A score you will not act on is money spent.

## 3. What to do with each band

The bands are a starting point. Every report prints your own records' score at
the middle, the top quarter and the top tenth, so set your line from your own
data.

| Band | Score | What to do |
|---|---|---|
| Visibly distressed | 80 and up | Call and text first. Check the photo by eye before the first touch. Mail them too. |
| Worn | 60 to 79 | Mail and text. Call when the record has another reason to sell. |
| Some wear | 40 to 59 | Keep the order your other signals give. |
| Kept up | under 40 | Lower in the order unless a strong reason says otherwise (an estate, a tax sale). |

## 4. The presets to build in DataSift

The score is a field on the record, and the records list filters on it like any
other range. So the presets need no tags:

- **Visual Distress 80+ - Ready to Call**: your ready-to-call filter plus
  Visual Distress score 80 to 100.
- **Visual Distress 60-79 - Mail**: your mail filter plus score 60 to 79.
- **Visual Distress - Check by eye**: score 80 to 100, for a person to open the
  Street View link before the first touch.

Copy your existing lane presets and add the score range, so the rest of your
rules (do not market, sold, already a lead) stay in place.

## 5. Reading the parts

The parts say what the photo showed, which helps you guess the story before the
first call:

- **Looks abandoned, roof, windows high**: check vacancy (the record's vacant
  flag, mail coming back). A vacant house that looks abandoned is the classic
  driving for dollars lead.
- **Overgrown, cluttered yard high**: often an absentee owner or a tired landlord.
- **Dated high, the rest low**: an older owner who has lived there a long time.
  Gentle, slow follow-up works better than urgency.

## 6. Outreach rules

Never mention the condition of a house in a text, call or letter. "I noticed your
house needs work" makes the owner defensive and feels like being watched. The
seller should feel found, not judged. The score decides the order you work and
which lane a record goes in. It never decides the words. Use the same scripts
and letters your other lanes use.

## 7. Check before you trust

- **"poor photo" or "house hard to see"**: the photo could not judge the house.
  Open the Street View link and look.
- **An old photo** (five years or more): the house may have been fixed up, or
  gotten worse, since. Look at the record's recent sale and permit history if you
  have it.
- **A surprising score**: open the photo. The link in the report opens the exact
  photo the model scored.

## 8. Measure it

Tag each run (`--add-tag "Visual Distress Nov 2026"`) so you can count what came
of it. After a month or two, compare the bands: conversations, leads and deals
per 100 records scored, against the same list's records that scored low. Keep
the bands that earn their place and drop the ones that do not.

## 9. Keep it fresh

- New arrivals: score them weekly or monthly in batches of 20 or more.
- The same list: score again after a year (`--fresh-days 365` keeps a run from
  paying twice before then).
- A new model: the full result names the model (`score_version`). When DataSift
  changes it, scores can move; one house went from 46 to 73 between two versions
  of the same model. Re-score before you trust an old cutoff.
