# The no-API playbook

Every paid step in this library has a route that needs no API key. They are
slower and they need you in the loop, but they produce the same answer, and
several of them are what the paid path was built from in the first place.

Three techniques carry all of it:

1. **Browser automation.** Playwright drives a public site the way you would.
   Best for county portals and other sites that have no API.
2. **Claude in Chrome.** The extension reads and acts on pages you are signed
   in to. Best where a site actively blocks automation.
3. **By hand, with Claude doing the reading.** You paste or screenshot, Claude
   structures it. Slow per record, free, and often the most accurate.

Pick by volume. Under about 20 records, do it by hand. Over a few hundred, the
paid API is cheaper than your time.

---

## Comping without OpenWeb Ninja
<a id="comping-without-an-api"></a>

**Use the `real-estate-comping` skill.** It is not a degraded fallback, it is
the full method with manual comp collection, and it ships with the same
two-bucket ARV logic and adjustment tables as the paid path.

What changes: you gather the sold comps yourself from Zillow, Redfin,
Realtor.com and Homes.com instead of the API returning them.

What does not change: the boundary discipline, the condition bucketing, the
bedroom-band rule, and the dual-track ARV all still apply, and those are what
actually decide the number.

Practical notes:

- Pull from at least two sites. They disagree, and the disagreement is
  information.
- In non-disclosure states the listing sites will not show sold prices. The
  skill routes you to the county assessor instead, which is free everywhere.
- Screenshot the comp table and hand it to Claude rather than retyping it.
- The 41-row cap that forces price-band partitioning on the API does not exist
  when you browse, so a wide search is genuinely easier by hand.

**When to buy the key.** If you are comping more than about five properties a
month. 100 lookups a month are free, and a single property is several lookups.

---

## Market research without the DataSift API
<a id="market-research"></a>

`sift-market-research` reads Market Finder through DataSift's API on your Open
API key. Without the key, Claude walks you through Market Finder in the app by
hand. If you have no DataSift account at all:

- Census QuickFacts and the ACS give you population, income, ownership rate and
  vacancy for any county or ZIP, free.
- FRED carries days-on-market, median sale price and inventory by metro.
- Your county assessor's sales file gives real transaction volume, which is the
  number that actually matters. `first-market-county-data` tells you where it
  lives for your county.

Score the ZIPs yourself with the same six weights the skill uses: distress 30,
value 20, equity 15, tax delinquency 15, competition 10, days on market 10.
The weights are the method. The data source is interchangeable.

---

## Presets by hand
<a id="presets-by-hand"></a>

`sequential-presets` builds the presets through DataSift's API on your Open API
key. Without the key, ask Claude for the preset definition and build it yourself:

> Give me the filter definition for the "00. Needs Skipped" niche sequential
> preset: every filter block, the exact values, and the order.

The skill's references carry all 21 preset definitions as data. Reading them
out and building 21 presets by hand is about an hour, once, and then they exist
forever. The automation is a convenience, not a dependency.

Same for the Sold exclusion: it is one filter block added to each preset.

---

## Sequences by hand
<a id="sequences-by-hand"></a>

`sift-sequences` is a by-hand guide already: sequences are not in DataSift's
published API, so every one is built in the Sequence Builder with Claude
reading out the clicks. With your Open API key its script only reads what the
account already holds, so you skip what exists.

Ask for the definition, then build it:

> Give me the full definition for the HOT A01 sequence: trigger, conditions,
> every action in order, and the delay on each.

All 26 templates are in the skill's references. The value is the template
design, not the clicking.

---

## KPIs by hand
<a id="kpis-by-hand"></a>

`kpi-engine` reads your account's activity log on your DataSift Open API key,
with GET requests only. If you would rather not run a script at all:

Export the activity log from DataSift for the period, then hand Claude the CSV:

> Here is my activity export. Give me dials, contacts, correct numbers, leads
> including new_lead statuses, and talk time, per caller and account-wide, then
> grade it against these targets: 2 to 3 leads per day, 15 to 20 leads per
> contract.

The one thing to watch is the lead count. Most manual reports miss the
`new_lead` statuses and undercount leads, which makes every downstream rate
wrong. Say the words "including new_lead statuses" and you avoid it.

---

## Phone scoring without Trestle
<a id="phone-scoring-without-trestle"></a>

Trestle scores a number for line type, activity and litigator risk at about
$0.015. Without it, you can recover most of the dial-order value free:

- **Line type** from a free carrier lookup. Mobile beats landline for SMS and
  for pickup.
- **Disconnected numbers** surface on the first dial. One pass through a list
  removes them permanently, so the cost is one wasted call each.
- **Order by source instead.** A number that appeared in two independent skip
  trace sources outranks a single-source number, and that is free to compute:
  it is just counting.
- **Recency beats everything.** The most recently reported number for a person
  outperforms an older one regardless of score.

Keep the same five tiers so the rest of the system still works: 81 to 100 dial
first, 61 to 80 second, 41 to 60 third, 21 to 40 fourth, 20 and under drop.
Assign them from what you know rather than from a score.

**The one thing you cannot replicate.** Litigator and TCPA risk flagging. If
you are dialing at volume, that check is worth the money on its own, and it is
the reason to buy the key even if you skip everything else.

---

## Heir research by hand
<a id="heir-research-by-hand"></a>

`deep-prospecting-v5` costs about $0.24 a record and it is the best value in
the library. But the free version is genuinely good, and it is where the paid
method came from.

The chain, per decedent:

1. **Confirm the death.** Obituary sites, funeral home notices, FindAGrave.
   Free and authoritative.
2. **Check the decedent against the owner of record** before anything else.
   This is the single most important step and it is free. An obituary on a
   record does not mean the owner died: it is frequently the spouse. Getting
   this wrong means asking a recent widow for her dead husband.
3. **Pull relatives from the obituary itself.** Survivor lists name the
   children, the spouse and often the grandchildren, in order, with married
   surnames. This is better data than most paid relative graphs, because a
   human who knew the family wrote it.
4. **Find the probate filing.** County clerk or court portal, usually free and
   searchable by name. It names the personal representative, who is the person
   with authority to sign.
5. **Get phone numbers** from free people-search sites: TruePeopleSearch,
   CyberBackgroundChecks, FastPeopleSearch. Expect to work around bot walls.
6. **Rank the signers** by TN-style intestacy order, or your state's, which the
   skill's references carry.

This takes about 20 to 40 minutes a record versus a few minutes paid. At low
volume that is fine. At any real volume, buy the key.

**Do not skip step 2 just because you are in a hurry.** It is the check the
paid path cannot do for you either.

---

## Spam flag checks by hand
<a id="spam-flag-checks-by-hand"></a>

`caller-reputation-monitor` polls Telnyx for the reputation of every outbound
number. Without it:

- **Call your own numbers** from a phone on each major carrier and look at what
  the screen says. Tedious, completely accurate, and free. Once a week per
  number is enough to catch a flag early.
- **Register with the free carrier lookup portals.** The major US carriers each
  run one, and they will show you a number's current label and accept a
  remediation request.
- **Watch your own answer rate per number.** A number that was answering at 8
  percent and drops to 2 has almost certainly been flagged, and you will see
  that in your dialer stats before any portal tells you.

The mitigations are the same either way and they matter more than the
monitoring: rotate numbers, keep per-number daily volume low, never let one
number carry a whole campaign, and retire a flagged number rather than trying
to rehabilitate it while still dialing from it.

---

## Coaching without a dialer API
<a id="coaching-without-a-dialer-api"></a>

The three coach skills pull recordings from SmrtPhone. If you use a different
dialer, or none:

1. **Export the recordings.** Every dialer has a download, even if it is one at
   a time. You only need a handful: five real conversations tells you more than
   fifty voicemails.
2. **Transcribe.** Any audio model works. If you would rather not use one at
   all, most dialers ship a built-in transcript, and free transcription tools
   are adequate for grading.
3. **Grade against the rubric.** This is the part that matters and it needs no
   integration:

> Grade this call against the cold-calling rubric: opener, motivation probing
> across the four pillars, objection handling, tonality, and close quality.
> Score each, quote the exact moment it went wrong, and give me one thing to
> change on the next call.

The rubric lives in the skill's references and is the actual product. The
pulling and transcribing are plumbing.

**One thing to keep.** Grade only real conversations. Voicemails and wrong
numbers are not calls, and scoring them drags every average down and hides the
signal in the calls that were real.

---

## MLS offers by hand
<a id="mls-offers-by-hand"></a>

The `mls-offer-engine` skill screens every listing in a market on your DataSift
Open API key. Without the key, the method still works on a smaller scale, and
it is the method the skill was built from.

1. **Pull the listings.** On Zillow or Realtor.com, filter your area to
   single-family homes for sale, sort by days on market, and keep the ones
   listed 90 days or longer or cut in price. Screenshot the list and hand it to
   Claude to turn into a table.
2. **Price the cash offer off what investors paid.** For each house, find two
   or three nearby sales to investors in the last two years (county deeds, or
   houses that resold after a renovation). The median price per square foot
   times the house's size, less your fee, is the number. Cap it at 70% of list.
   Anything under half of list waits for a price cut.
3. **Look for a creative offer.** The county register of deeds shows the
   seller's mortgage: amount, date and lender. A loan from 2020 or 2021 is very
   likely under 4%. When the seller owes close to the list price, offer to keep
   the loan in place, pay them a small amount at closing and cover the
   commission.
4. **Call the listing agent.** Say you are a local investor, give both numbers,
   ask one question. Never contact the homeowner of a listed house.

Practical notes:

- Re-check every listing's status before you call. Listings go pending fast.
- Write contracts "and/or assigns" and tell the agent you may assign. Check
  your state's wholesaling rules with a closing attorney.
- A subject-to keeps the loan in the seller's name, and the lender can call it
  due. Use a closing attorney who does them.

**When to get the key.** Once you want to work more than about 20 listings a
week. The screen covers a whole county in minutes and reads the loans for you.

---

## Visual distress by hand
<a id="visual-distress-by-hand"></a>

The `visual-distress` skill scores how run down each house looks from the street
with DataSift's model, on your DataSift Open API key. Without the key, this is
driving for dollars the way it was always done, with Street View in place of the
car.

1. **Pick a short list.** Fifty to a hundred records you already market: vacant,
   absentee, tired landlord, an estate. Export the addresses.
2. **Look at each house on Street View.** Score it 1 to 5 on what you see: the
   roof, siding and paint, windows, an overgrown or cluttered yard, and whether it
   looks empty. Write down the photo's date (it shows at the top of the screen).
   A photo from years ago shows the house as it was then.
3. **Work the 4s and 5s first.** Call, text and mail them before the rest of the
   list. Tag them in DataSift so the order sticks.
4. **Never mention the condition.** Use the same scripts and letters as the rest
   of the list. The score decides the order, never the words.

**When to get the key.** Once the list is more than about 100 houses, or you want
every new record scored as it arrives. The model scores a list of hundreds in the
time it takes to look at ten by hand.

---

## Local SEO checks without SerpApi
<a id="local-seo-by-hand"></a>

Most of `local-seo-engine` needs no key at all: the site audit, the schema
markup, the name, address and phone comparison, the location page check, the
copy check and the review stats from a file all run free. Only three steps use
SerpApi, and each has a hand route.

1. **Citations.** For each directory that matters (Bing Places, Apple Business,
   Facebook, Yelp, the BBB, Nextdoor, Yellow Pages, Manta, LinkedIn), search
   Google for `site:yelp.com "Your Business Name"` and note the name and phone
   the listing shows. Then search your phone number in quotes with
   `-site:yourdomain.com` to find pages printing it under an old name. Put what
   you find in a CSV and run `local_seo.py nap --listings` on it.
2. **Public reviews.** Copy your reviews from the Business Profile into a CSV
   (id, rating, text, date, author, reply) and run `local_seo.py reviews
   --file`. You get the same stats and safe reply drafts.
3. **AI answers.** Once a month, in a private browser window, ask ChatGPT,
   Gemini, Perplexity and Google's AI Mode the same four questions that name
   only your town ("Who are the best cash home buyers in [your city]?"). Note
   whether you are named, who is named instead, and which sites they cite.
   Ask each one more than once: answers change from run to run.

**When to get the key.** When you want the citation check on a schedule, or the
AI answer check run the same way every month without an afternoon of searching.

---

## Rank tracking by hand
<a id="rank-tracking-by-hand"></a>

The `local-rank-grid` skill searches Google Maps from every point of a grid.
By hand you can sample the same picture at a handful of points.

1. **Pick the points.** Your verified address, then four points two to three
   miles out (north, south, east and west), and four corners if you can. Nine
   points tell you most of what a 49 point grid does.
2. **Search from each point.** In a private window, signed out, set the
   browser's location to the point (Chrome's developer tools have a location
   override under Sensors), open Google Maps and search the keyword exactly as
   a seller types it ("we buy houses").
3. **Write down** your rank (or "not in the top 20") and the top three names at
   each point.
4. **Count** the points where you are in the top three. That share is your
   share of local voice. Track it monthly in a spreadsheet, same points, same
   keyword, same day of the month.

Practical notes:

- Never set up a script or a browser automation to do this: Google's terms bar
  automated searching. By hand, or through a licensed API, only.
- Your own phone near your office is the worst place to check from: it always
  shows you near the top.
- Your Business Profile's performance report lists the searches people used to
  find you, free, about a month late.

**When to get the key.** Once you track more than two or three keywords, or
want the full grid weekly. A 7 by 7 grid costs about 49 cents a keyword.

---

## What has no substitute

Being honest about the limits:

- **Litigator and TCPA risk screening.** If you dial at volume, buy it.
- **Bulk skip trace at scale.** Free people-search sites bot-block hard and do
  not do batches. Under about 50 records a month you can work by hand. Above
  that you cannot.
- **Deed-level buyer data.** Some of this exists only behind a paid parcel API
  or a title account. County records have it, but assembled by hand it is
  days of work per county rather than minutes.

Everything else in this library has a free route that gets you to the same
decision.
