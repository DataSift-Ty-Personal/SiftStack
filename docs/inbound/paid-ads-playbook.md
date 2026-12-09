# Paid ads playbook

How a company that buys houses runs Google search ads and Meta ads for seller leads, organized around seven seller avatars, sends every real outcome back to the platforms, and learns what each channel costs per contract. Penn builds and watches the ads; Nova splits the budget and credits every lead. Setup is in [docs/inbound-team.md](../inbound-team.md).

**Nothing turns on, spends or uploads on its own:** the Google campaign is a paused Editor file, the Meta campaign is a plan a person builds paused, and negatives, budget steps, audiences and conversions are batches a named person releases. A person turns campaigns on and changes budgets. A status change in DataSift reaches Google and Meta on its own only after you switch that on (see Conversions). Rules marked "as of 2026" were read in December 2026; confirm them before launch.

## Before the first dollar

- A test lead shows in Google Ads (Goals, Conversions), in Meta's Test Events and in DataSift, and the lead's evidence note lists its match keys (a click id, an email, a phone).
- The capture script from `landing_brief` is on every page with a form, so each lead carries its click id, its avatar and the browser ids Meta matches on (see Tracking).
- The five Google conversion actions exist (see Conversions) and the Google sign-in carries the Data Manager scope.
- The landing page scores 85 or more on the seller page rubric in the [content playbook](content-playbook.md). The call asset carries a tracking number mapped in `tracking_numbers`.
- Google has verified you as the company that signs the contracts, and a Meta business admin has accepted the housing non-discrimination policy.
- Someone calls each lead within 5 minutes; the `inbound_speed_to_lead` stage posts any lead to sales after 10 minutes of business time with no first call.

## Seller avatars

An avatar is one kind of seller, named by the house and what they are doing with it, never by their money, health, age, marriage or a death. Operators who run this method often keep about 11 seller types; ads may never name a death, a divorce, money trouble or age, so the pairs that differ only in that word run as one. One type is left out on purpose: an expired listing or a house for sale by its owner is not worth the time, so it has no ad group and no setup, and its searches ("fsbo", "for sale by owner", "expired listing", "relist") are negative keywords. The team runs 7:

| Avatar | Covers | Google ad group | Meta callout (first line, first five seconds) |
|---|---|---|---|
| Inherited house | inherited, probate, anything about a death in the family | situation_inherited | a family house nobody plans to live in |
| Needs work | major repairs, code violations | situation_condition | a house that needs more work than you want to take on |
| Rental with tenants | tired landlord | situation_tenants | a rental with tenants in it |
| Empty house | vacant or out of town | situation_vacant | a house sitting empty |
| Moving on | relocation, downsizing | situation_relocation | moving, and the house sold on your schedule |
| Co-owned house | divorce, siblings, partners | situation_coowned | a house you own with someone else |
| A date to sell by | pre-foreclosure, tax trouble | situation_foreclosure | a set date to sell by (a person reads it before it runs) |

Each avatar runs the same way on every channel: a Google ad group that answers its searches, a Meta micro setup whose first line names it, a landing page whose headline swaps to it when the link carries `?a=<avatar>`, and a first call that opens on it. A lead keeps its avatar (read from the link, the ad set or keyword, or the form's answers), so the reports show what each one costs per qualified lead and per contract. Every line of every avatar passes the compliance checks in code before an ad can use it.

**Anything about a death is the inherited avatar.** Probate, an estate, an executor, an heir, a widow selling, "that was my mom's, she passed away": all of it is an inherited house. A lead whose own words say so is opened by the lead manager as an inherited house whatever ad it came from (the lead card says which ad it was, and spend stays credited to that ad), and someone selling for a parent or an estate is never marked "not the owner" by the junk check, so the ads learn that these are good leads. The inherited ad group bids on the death searches too ("sell house after death", "how to sell a house after a parent dies", "executor selling house"); the ad copy itself never mentions a death.

**Which avatar first.** The default order is inherited, needs work, rental, empty, moving, co-owned, a date to sell by. `seller_seed` reads who actually sold to investors in your county over the last two years from the deeds (free) and ranks the avatars by their share there, so the first micro setups go to the sellers your market really has.

The full cards (who, the house, the copy, the keywords, the page, the call opener): [seller avatars](seller-avatars.md).

Ask in Slack: "Penn, show the seller avatars" (`seller_avatars`) or "Penn, run the seller seed for Knox County" (`seller_seed`).

## Google search

`ppc_plan` builds one campaign, "Sellers | [place] | Search": Google Search only (no Display, no search partners), your cities and counties as locations, a daily budget of the monthly figure divided by 30.4, everything paused.

### Keyword groups and negatives
Ad groups follow intent, so the ad and the page answer the search (`src/inbound/keywords.py`):

| Group | Examples |
|---|---|
| core | we buy houses, cash home buyers, companies that buy houses |
| speed | sell my house fast, need to sell my house fast |
| as_is | sell house as is, sell house that needs repairs |
| no_agent | sell my house without a realtor |
| valuation | what is my house worth (early stage, its own small group) |
| one group per avatar | inherited, tenants, condition, relocation, vacant, co-owned, foreclosure, listed |

Each phrase is written with "near me", with each place you serve, and with the place plus your state. **Phrase and exact match only at launch.** Situation keywords are fine to bid on, but the ad must not say the searcher is in that situation: a neutral echo ("Sell an Inherited House") passes with a warning for a person, and the foreclosure and co-owned groups echo nothing ("A Simple, Private Sale"). Each avatar group's final URL carries `?a=<avatar>` so the page and the lead know which seller clicked.

**Sensitive groups.** Google treats ads about debt, divorce or death as sensitive: the inherited, co-owned and date-to-sell-by groups take **no audience lists** of any kind (no customer lists, no data segments, no expansion). Keep them in their own ad groups so the rest of the campaign can still use your own lists.

The negatives keep out buyers, renters, portal searches, job seekers, students of wholesaling, loan shoppers and services that are not you. Agent searches are excluded as **phrases** ("realtor near me"), because a broad "realtor" would block "sell my house without a realtor". Never add a bare negative that blocks sellers: rental, landlord, realtor, how to, repair, estate, foreclosure, auction, or free ("free cash offer" is a seller search).

### Responsive search ads
- **3 to 15 headlines of at most 30 characters, 2 to 4 descriptions of at most 90**, and one-word display paths of 15 characters at most.
- No exclamation mark in a headline, no repeated punctuation, no capitalized word that is not an acronym, no duplicate headline.
- **No phone number or email in ad text**: use a call asset. A superlative (best, top-rated, fastest) needs a third-party source.
- **Trademarks never appear in ad text.** Bidding on a competitor's brand is legal; writing their registered name or slogan is not. The check refuses any line carrying a name on the list in `keywords.py`, which includes a national franchise's well-known slogan.

Say "Request a Cash Offer", not "Cash Offer in 24 Hours", and "Pick Your Closing Date", not "Close in 7 Days Guaranteed".

### Bidding: one goal at a time
A bid strategy is only as good as the conversions it learns from, so the campaign climbs one step at a time, and only when the account has the volume for the next one (`src/inbound/bidding.py`; `ads_review` says which step you are on and what unlocks the next):

| Step | When (last 30 days) | Strategy |
|---|---|---|
| 1 | under 15 conversions | Maximize clicks with a cost-per-click cap |
| 2 | 15 or more | Maximize conversions on Lead (forms plus calls of 60 seconds or more) |
| 3 | 30 or more | Target cost per acquisition at the 30-day actual |
| 4 | 30 or more Qualified Lead uploads | Qualified Lead as the only primary goal |
| 5 | 15 or more value-bearing conversions near the deal | Maximize conversion value |

Move a target 15 to 20% at most, and no more often than every 14 days. Step 4 is the one that changes what Google looks for: it bids for the people your lead manager called real sellers, not the people who fill in forms.

### Turning it on
In Google Ads Editor choose Account, Import, From file, review every row and post it, all paused. The file starts on step 1: set a bid limit in Editor before you post it. Turn off auto-applied recommendations, skip Performance Max to start, and target by presence (people in or regularly in your area).

### Search terms and the daily watch
- **`inbound_search_terms`** (Monday 7:10) stages last week's terms that match the negative list, or that spent with no lead and read like a buyer, renter or job search, as an `ads_change` batch, up to 40 a week. A negative that would block a keyword you bid on is never suggested, and the release checks again.
- **`inbound_ads_watch`** (daily 8:25, read only) reports spend and leads, pacing above 115% of the month's pace (or below 60% from day 5), cost per lead over 1.3 times target, a drought (3 days of spend with no conversion means a broken tag or upload), disapproved ads, campaigns not serving, the Meta token's expiry and creative seen over 3 times a week, and judges every Meta ad set on the ladder below. It also says which bidding step Google has earned, which Meta goal your volume supports and the share of the last 30 days' leads carrying each match key.

Ask in Slack: "Penn, build the Google campaign at $1,500 a month" (`ppc_plan`), "Penn, keyword plan" (`keyword_plan`), "Penn, how are the ads doing?" (`ads_review`) or "Penn, what ads do competitors run?" (`competitor_ads`; the longest-running ads are the ones that work).

## Meta

`meta_plan` writes a campaign for a person to build in Ads Manager, everything paused.

### The Housing special ad category
An ad from a company that buys houses is Housing; declare it on every seller campaign, retargeting set and boosted post. As of 2026 (Meta's developer page, read December 2026) it means:

- age fixed at 18 to 65 and older, all genders, no detailed targeting exclusions;
- **a city, a county or a pin with at least a 15-mile radius**, no ZIP code, neighborhood or location exclusions;
- **no lookalike audiences** ("unavailable for housing"), and the special ad audiences that once replaced them ended in 2022;
- custom audiences may be included and excluded; Meta checks each customer list's eligibility, and Advantage+ audience is supported. Whether a custom audience may be added as an audience suggestion is not stated: confirm in Ads Manager.

### Micro setups
The campaign is a set of small, separate tests, each one an ad set with one ad:

- **One campaign, objective Leads, budgets on the ad sets,** lowest cost bidding, Facebook and Instagram only. Never the Audience Network: in an earlier account it spent thousands and produced nothing.
- **A micro setup is one ad set at $50 a day.** The live count is Meta's monthly budget divided by $1,520 ($50 x 30.4), rounded down, and never fewer than one; the rest of the slots wait on the bench. $3,000 a month is one micro setup, and the other $49 or so a day is headroom that pays for stepping a winner up the ladder; $4,560 is three.
- **One creative per ad set,** so spend cannot pile onto one ad (in a normal ad set, three ads took 95% of the spend).
- **Each ad set excludes people who watched 3 seconds of its own video in the last 365 days,** so a person sees each angle once and the next reason to sell comes from another ad set. A still image becomes a short video so the exclusion works.
- **The ad is the targeting.** Housing takes away almost all targeting, so each micro setup names its seller in the first five seconds, spoken and as the first line: the callout from its avatar. The slots fill in avatar order (your seller seed's order once it has run); with three or more live slots, one slot runs the base ad with no callout as the control.
- **Post first.** Run each ad from a post on your page, so comments and reactions stack on one public post. The face in the ad is the face on the page, and real people film every version: no AI presenter, no clone.
- Your CRM list is excluded. New angles go in as new ad sets; **a winner is never moved** to another campaign, because moving resets learning. The pin's radius is the profile's `radius_miles` (25 by default, never under 15).

Ad set names read `AS01 <avatar> | <base angle>`, and each ad's link carries `a=<avatar>` and the UTM tags, so every lead knows which micro setup produced it.

### Versions
A version changes **the callout and one visual element, nothing else**: the first line and the spoken first seconds name a new avatar, and one thing in the picture changes to match (a room still full of old furniture, a for rent sign, a tarp on a roof, moving boxes by the door). Everything after the first seconds stays the same, so a difference in results comes from the callout. Build versions on the proven winning ad, the one with the lowest cost per qualified lead once judged, never on whatever is easiest to cut.

### The ladder: judge, then step
Every ad set is judged on **cost per qualified lead from the CRM** (a lead your lead manager marked real), never Meta's lead count, against the profile's `target_cpl`. Daily decisions read the last 3 days; weekly decisions read 7 days and the whole life of the ad set; never one day or one lead.

| Verdict | When | Action |
|---|---|---|
| Too early | live under 72 hours, or under one target spent | Leave it |
| Step up | 3-day cost per qualified lead at 0.8 target or better on 2 or more, or 7-day at target or better on 3 or more | Next rung |
| Step back | after 7 days or 3 targets, 3-day cost at 1.5 targets or worse (or none on 1.5 targets of spend), above the first rung | Down a rung |
| Pause | 3 targets spent and no qualified lead after 7 days, on the first rung | Pause the ad set |
| Rotate | once judged, cost per qualified lead 2.5 times the best ad set's | Replace it with a version of the winner |
| Fix the hook | link click rate under 0.7% after 2,000 impressions | New opening seconds |
| Refresh | each person seeing it more than 3 times a week | New opening on the same body |
| Hold | anything else | No change |

The rungs are $50, $100, $150 and $200 a day, then 20% a day up to a cap (`ads.meta_ad_set_max_daily`, $250 by default, about what one county absorbs per ad set). Step back a rung before pausing, and make one change per ad set per day. A step up or down is staged as an `ads_change` budget item for a person to release; nothing changes a budget by itself. Meta wants about 50 results per ad set a week to leave learning, which a seller market rarely reaches, so judge slowly.

### Creative and the lead form
- 9:16 video plus the 4:5 center crop; captions burned in (about 8 in 10 watch muted); a real face and the callout in the first second; the top 14% and bottom 20% of the frame clear of text; real houses over drawn graphics, "tap below" instead of a web address; 30 to 90 seconds plus a 15-second cut.
- **Your own page is preferred:** in a scan of 13 cash home buyer advertisers, ads sending people to their own page outlasted instant forms.
- **The instant form**, when no page is ready: higher intent type with phone verification on; **the property address first**, then the county (each county you serve plus "Somewhere else", which closes the form as a non-lead), the condition, who lives there, the timeline and whether they own it, then name, phone and email; a privacy link; a thank-you that says you will call shortly. Never a question on age, mortgage, payments, income or marital status. **The consent words sit beside the phone field** as a checkbox that is not required; the plan carries the exact wording for counsel to review. If Ads Manager refuses address fields on a Housing form, ask for the address as a custom short answer.
- URL tags: `utm_source=facebook&utm_medium=paid_social&utm_campaign=<campaign>&utm_content=<avatar>&utm_term={{adset.id}}`, plus `a=<avatar>`.

### What the copy may say
Meta's personal attributes policy forbids asserting or implying a reader's finances, health, age or other attributes. Talk about the house and the offer: "Own a rental with tenants in it?" and "We buy houses in Knox County in any condition" pass; "Behind on payments?", "Facing foreclosure?", "Inherited your parents' house?" and "Seniors, ready to downsize?" are blocked. "Inherited" used about the house ("Selling an inherited house in Knox County?") goes to a person before it runs; every other situation word stays blocked on Meta. Every avatar but one has a clean callout that needs no review; the inherited avatar also carries that stronger version, and the date-to-sell-by avatar has only a callout a person reads first.

Ask in Slack: "Penn, plan the Meta campaign at $3,000 a month" (`meta_plan`) or "Penn, write Meta copy for the rental avatar" (`ad_copy`).

## Budget

`budget_plan` splits a monthly inbound budget from break-even, never from a guess:

- **Break-even cost per lead = average fee x lead-to-contract rate x contract-to-close rate.**
- **Break-even cost per contract = average fee x contract-to-close rate.**

The fee is `ads.average_fee` in the profile. The rates are measured over your last 180 days once there are 20 inbound leads (lead to contract) and 2 contracts with a closing (contract to close); until then they come from the profile, and only then from an assumed 2% and 70%, said as assumed every time. Worked example: $15,000 x 2% x 70% = **$210 a lead** and $10,500 a contract.

The starting split is Google search 55%, local SEO 20%, Meta 15%, and content and video 10%. Once a paid channel has 20 leads or 2 contracts behind it, its measured cost per contract moves its share: at 0.8 times break-even or better its weight grows by a quarter; at 1.3 times or worse, or with leads but no contract, it halves; in between it holds.

**Meta is funded in whole micro setups.** A micro setup is one ad set at $50 a day, $1,520 a month (`ads.meta_micro_daily` changes the $50). Meta's share of the split becomes a whole number of setups, rounded to the nearest (a half rounds up), and the difference moves to or from Google search: at $3,000 Meta's $450 goes to Google search, $10,000 funds one setup and $20,000 two. Meta also gets its first setup once the whole budget reaches `ads.meta_min_total` ($5,000 by default), unless its own numbers halved its share. Say how many setups to run and your number wins ("plan $4,000 with one Meta setup"); a number the budget cannot hold is cut to what it holds, and the plan says so. The plan names the seller avatars the setups start on, in your seller seed's order once it has run, with a control ad among three or more. It warns when the setups leave Google search under `ads.google_min` ($2,000 by default, so $5,000 with one setup is warned at $1,980), because search is where a seller who is ready right now shows up, and keeps your numbers as they are.

Every plan also says what the money normally buys, as a range: clicks, leads, qualified leads, appointments and contracts a month for each paid channel, from the normal numbers below. A result outside its range is a question to answer, not a verdict.

Judge channels by **cost per contract and per deal**, not cost per lead. `channel_roi` reports all four by channel (90 days by default) and by avatar, and, asked with `cohort yes`, by the month the leads arrived, each month read once it is 120 days old (a cohort, so a slow month of contracts is not blamed on the newest leads); it advises only past 20 leads or 2 contracts. A target cost per contract above break-even loses money on every contract that hits it. The `inbound_report_weekly` stage (Monday 8:40) posts the week's scoreboard with each number beside its normal range.

Ask in Slack: "Nova, plan a $3,000 inbound budget" (`budget_plan`) or "Nova, what did each channel cost per contract last quarter?" (`channel_roi`). A budget plan changes nothing in an ad account.

## What's normal

| Number | Mid-size market | Small market | Competitive metro | Kind |
|---|---|---|---|---|
| Cost per Google click | $15 to $40 | $10 to $20 | $30 to $100 | starting target (a competitive metro's is industry) |
| Google click rate | 4% to 7% | same | same | industry |
| Google click to lead rate | 10% to 20% | same | same | industry |
| Cost per Google lead | $150 to $280 | $90 to $180 | $250 to $500 | starting target |
| Cost per Meta lead | $40 to $100 | same | same | industry |
| Meta link click rate | 0.7% or more | same | same | starting target |
| Google leads per contract | 10 to 15 | same | same | industry |
| Meta leads per contract | 20 to 30 | same | same | industry |
| Google spend per contract | $2,100 to $3,100 | $1,300 to $1,900 | $3,700 to $5,400 | worked out |
| Meta spend per contract | $1,000 to $5,000, plan on $2,500 | same | same | worked out |
| Google qualified rate | 40% or more | same | same | starting target |
| Meta qualified rate | 20% or more | same | same | starting target |
| Google lead to appointment rate | 25% to 35% | same | same | starting target |
| Meta lead to appointment rate | 10% to 20% | same | same | starting target |
| Cost per Google appointment | $500 to $930, plan on $800 | $310 to $580, plan on $500 | $870 to $1,600, plan on $1,400 | worked out |
| Cost per Meta appointment | $270 to $670, plan on $500 | same | same | worked out |
| Ad spend per contract | $3,500 or less | $2,500 or less | $5,500 or less | worked out |
| Ad spend per closed deal | $4,500 or less | $3,200 or less | $7,000 or less | worked out |
| Junk share | 15% or less | same | same | starting target |
| Median minutes to the first dial | 5 minutes or less | same | same | starting target |
| Leads reached within 48 hours | 60% or more | same | same | starting target |
| Stage changes sent up within 24 hours | 95% or more | same | same | industry |

A Meta lead costs less than a Google lead and is worth less: it takes about twice as many to reach a contract, so compare channels on spend per contract, never on cost per lead.

The ranges sit in `src/inbound/benchmarks.py` with the date they were set and where each comes from: industry figures, numbers derived from them, or an assumption said as one. Set `ads.market_size` in the profile (`small`, `mid` or `metro`; a Knoxville-size market is `mid`). Nova and Penn put every number they report beside its range; a number out of range with a small sample is said as a small sample.

## Conversions back to the platforms

Without real outcomes, a platform learns to find people who fill in forms (one account set every conversion to upload, never uploaded, and bid blind). Each stage a seller reaches, sent back, teaches the ads what a real seller looks like.

| Stage | When (statuses in the stage settings) | Meta event | Google conversion action | Value at a $15,000 fee |
|---|---|---|---|---|
| Lead | the lead arrives and passes the junk checks | Lead | (the form or call conversion in the ad account) | |
| Qualified | Hot Lead, Warm Lead, Cold Lead | Qualified Lead | Qualified Lead | $900 |
| Appointment | underwrite, appointment, Appointment Set, Appointment Booked | Appointment Set | Appointment Set | $2,700 |
| Offer | none until you name them (`offer_statuses`) | Offer Made | Offer Made | $4,500 |
| Contract | under_contract, transactions | Contract Signed | Contract Signed | $11,250 |
| Closed | closed, close_out | Deal Closed | Deal Closed | the fee |

**Values are what each stage is worth on average:** your fee times the share of sellers at that stage who close (6%, 18%, 30%, 75%, 100% by default; set your own in `ads.stage_close_rates` once you have them). A value-based bid strategy then pays more for a click that looks like a contract than for one that looks like a form.

**Closed means closed.** "Sold" is never a closing: in a DataSift account, sold means the house sold to someone else after it became a lead, and calling that a closing would teach the ads the wrong seller. A lead the junk checks flagged (a repeat, out of the area, a bad phone, not the owner, listed with an agent, a test) is never sent as a Lead.

### When it fires
Two paths call the same function, and either is enough:

- **Every 15 minutes** the `inbound_conversions_now` stage reads the status changes in the brain's copy of the account log. It needs no setup in DataSift.
- **At once**, if you add one action to a DataSift sequence: when a status changes, send a webhook to `https://<your brain>/hooks/datasift/<secret>/inbound-conversion`. The brain checks DataSift's signature and runs `ad_conversion_now` for that record. DataSift's status trigger names one status, so make one sequence per stage status within your plan's sequence limit; the quarter-hourly stage covers the rest, and a second change on the same record within a day waits for it. The webhook fires for every record that reaches the status, inbound or not, so it posts nothing unless it fails.

A conversion goes up on its own only when the `inbound_ad_conversions` stage is live **and** its setting `auto_release` is true. Otherwise every conversion is staged as an `ad_conversions` batch for a person to release, as before; the daily 6:50 run still sweeps anything missed, and it carries the day's server-side Leads in the same batch rather than one release per lead. The release checks each again (still at that stage, not declined, not sent before) and uploads.

### How each platform gets it
- **Google** gets each stage through the Data Manager API (as of 2026, new offline conversion setups must use it; uploads through the old Google Ads API path fail unless the account is on Google's allowlist, set `INBOUND_GOOGLE_UPLOAD=ads_api` only then). The strongest click id wins (gclid, then gbraid, then wbraid); with none, the hashed email and phone go instead. Google answers with a request id and checks the events later, so the brain asks for the result about 30 minutes after an upload and reports what Google refused and why (an expired click, a click not found, a duplicate).
- **Meta** gets a CRM event per stage on your dataset (the pixel id), with the lead ad's id first, then the click id and the hashed email and phone. Each event has its own id from the lead and the stage, so a later stage is never dropped as a duplicate. Meta's Conversion leads goal needs instant forms, about 200 leads a month and daily uploads; until then the campaign optimizes for leads and the stages keep teaching it.

**Consent is recorded, never assumed.** It is the person's own answer about ad data use, read from what the form or the site's consent banner kept; consent to calls and texts never counts. A person who declined is never uploaded, and an unknown answer leaves the consent field out instead of writing it as granted.

As of 2026, Google keeps a click id 90 days and drops hashed-contact uploads after 63, so a late closing may count only through an earlier stage (the contract carries most of the value for that reason), and Meta takes a CRM event up to 7 days after it happens. A deal that falls through is retracted by hand on the same order id; automatic retractions are not built.

Setup: create the five Google conversion actions (Goals, Conversions, New conversion action, Import, from clicks, count One) and put their ids in the stage's `google_actions`; the dataset in `meta_dataset` (or `ads.meta_pixel_id`); a Meta token with `ads_management`; the Data Manager API enabled in your Cloud project and the Google sign-in re-run so it carries the scope.

## Tracking

The platforms can only learn from a lead they can match to a click, so every lead should carry as many match keys as it can.

- **The capture script** (`landing_brief` writes it for your pixel and Google tag) keeps the click ids (gclid, gbraid, wbraid, fbclid, msclkid), the utm tags, the avatar parameter, the landing page and the referrer in first-party storage for 90 days, so a seller who comes back a week later still carries the click. It builds Meta's click cookie from the fbclid, reads Meta's browser id and Google's conversion linker cookie, makes one event id per form submit, and fills the hidden fields of every form on the page. With a Google tag id it hands the email and phone to Google's tag at submit (enhanced conversions). On the pixel it fires only PageView: the Lead goes server-side, after the junk checks.
- **Hidden fields** on every form: the click ids, the utm tags, `a`, `fbp`, `fbc`, `gcl_aw`, `event_id`, the landing page and the referrer.
- **Match keys.** Each lead's note lists the keys it carries for Google and for Meta, and `inbound_doctor` reports the share of the last 30 days' leads carrying each one. A channel whose leads mostly carry no click id is a broken page or form, not a weak channel.
- **Junk checks.** Every lead is checked before it counts: the same phone or street as a lead in the last 30 days, an address outside the service area, a phone that cannot be real, "not the owner", "already listed with an agent", or a test. (The same form sent twice within 72 hours is merged into one lead before that.) A flagged lead still reaches the lead manager; it is never sent to the platforms as a Lead, and the weekly report shows the junk share against its normal range.

## Audiences: what the platforms allow

A seller who just sold to an investor is the best picture of the next one, so the team uses that data, but only the ways the platforms allow:

- **Meta has no lookalikes in Housing,** and nothing has replaced them since 2022. Meta's business terms also bar sending data that reveals health or money trouble, so a foreclosure, probate, obituary, tax or lien list never becomes a Meta audience.
- **Google takes only first-party lists** (people who gave you their information: your own leads and sellers). A list of people who sold to someone else is not first-party and never goes to Google, and the sensitive ad groups take no list at all.

What the team builds instead:

1. **The seller seed** (free, `seller_seed`): a capped sample of the county's sales to investors read from the deeds, sorted by the kind of seller (an estate, a landlord, a long-time owner, a failed listing) to rank the avatars for your market. Banks, government bodies and trustee deeds are left out of the shares and said as left out, and the empty-house and date-to-sell-by avatars are said as not measurable from a deed. The sample file names organizations only, never a person.
2. **Your prospects as a Meta audience** (`inbound_audiences`, monthly): the owners of your Top 1,000 records, people only, every hold respected. An owner is left out whole when any of their houses is held, has a do-not-call number, or carries a sensitive list or tag. That covers foreclosure, probate, obituary, tax, lien, eviction, code, court, bankruptcy and estate lists, DataSift's own distress lists, and any list or tag whose name says the same thing, whatever your account calls it; that word check cannot be switched off. Because the county feeds put distress records in the Top 1,000 on purpose, the audience holds well under 1,000 people, and fewer than 100 stages nothing. The list is hashed, staged as a `meta_audience` batch, checked again at release, and uploaded only when a person releases it. On a free box, name `inbound_audiences` in `AGENTS_LIVE_STAGES`. Use it as an included audience or a suggestion where Ads Manager allows, never as a lookalike.
3. **Past sellers to investors as a Meta audience** (paid, opt in, `seller_seed` with `trace yes`): the individuals and co-owners from the seed, never an estate, company or trust. Each is traced by SmartSkip at the house they sold, and each number is kept only when Trestle Real Contact matches it to the person's name, so the list is phones, hashed and staged the same way. It shows a quote first, runs only on a live box under `max_usd` and `INBOUND_SEED_DAILY_USD` ($50 a day), never pays twice for a person, and goes to Meta only. These people are not records in your account, so someone who asks to be left alone leaves this audience only when the next seed upload replaces it.
4. **Exclusions**: your CRM and your closed sellers out of every prospecting ad set.

The stage events above are the strongest audience signal there is: each one tells the platform exactly which kind of person became a qualified lead, an appointment or a contract.

## Attribution

Every inbound lead is credited to one channel by the strongest evidence it carries. The first that applies wins and is kept on the lead:

1. **A click id:** gclid, gbraid or wbraid is Google Ads; msclkid is Microsoft Ads; fbclid with a paid medium is Meta.
2. **A tracking number** the profile maps to a channel.
3. **A Meta lead form** delivery.
4. **UTM tags:** `utm_source` names the channel; a paid medium (cpc, ppc, paid, paid_social, cpm, display, video) credits the paid channel and anything else the organic one; a campaign naming the Business Profile (gbp, gmb) credits the profile.
5. **The referrer:** a search engine is organic search; Facebook, Instagram or Nextdoor is social; ChatGPT, Perplexity, Gemini or Copilot is an AI referral.
6. **What the seller said** about how they heard of you: a letter, a sign, Facebook, Google, YouTube, a referral.

With nothing stronger, a call tracker's own source label fills in; a form with no source is "Website (direct)"; the rest is "Unknown". Each lead also keeps its avatar, read from the link's `a`, the utm content, the ad set or keyword, or the form's answers, else "General".

The intake splits a Business Profile call from a web visit, and organic search from Bing or Apple Maps, a directory, organic YouTube or an AI referral. The lead gets the list `Inbound`, the tag `Inbound` and a channel tag such as `Inbound - Google Ads` or `Inbound - GBP Call`. The same form twice within 72 hours is one lead, and lead fields are filled only where empty, so the first touch stays and a person's entry wins.

So the evidence exists: the capture script and hidden fields on every form; a "how did you hear about us?" question; tracking numbers mapped in the profile (one may be the Business Profile's primary phone, never a directory's); and tagged links on the profile, post buttons, Meta ads and video descriptions.

Ask in Slack: "Nova, inbound report for the last 30 days" (`inbound_report`). To test one lead: `python src/inbound_team.py lead --json payload.json`.

## Copy rules

Every line the team drafts passes `compliance.check` for its channel before anyone sees it. A BLOCK fails the draft; a WARN sends it to a person.

- **No em dash, en dash or ellipsis character,** no emoji, and no shouting (a word of four or more capitals outside acronyms like HOA or LLC, or repeated punctuation).
- **No machine-written words.** The list in `src/inbound/textrules.py` covers form-letter phrases and ordinary marketing words like "solution" and "no obligation"; the Equal Housing Opportunity line is exempt.
- **No price claim** (highest offer, top dollar, guaranteed offer), **no manufactured urgency** (act now, limited time, offer expires), no dollar figure in texts, emails, ads, posts or review messages, and no street address or ZIP in a post, review message, testimonial or video title.
- **Never name a seller's situation where it targets them.** In outreach it is blocked: the seller should feel found, not targeted, so no foreclosure, probate, inheritance, death, taxes, liens, code violations, eviction, divorce or "behind on". Public posts and review messages block it too. In a Meta ad, "inherited" used about the house goes to a person; every other situation word, and anything about the reader (their money, health, age, marriage or a death, as in "Inherited your parents' house?"), is blocked. Google search ads and pages may describe a situation in neutral words, with a warning for a person, because the reader searched for it.
- **Fair housing:** never describe who you buy from (seniors, widows, divorced people, single parents, disabled people, a religion) or a neighborhood by who lives there; blocked in ads, sent to a person elsewhere, as the Fair Housing Act requires. Every seller page carries an **Equal Housing Opportunity** line in the footer.
- **TCPA consent:** a marketing text or autodialed call needs prior express written consent that names your company and says consent is not a condition of any sale. The words sit beside the phone field in a separate, optional box; a page with a form and none fails. Keep the words, checkbox state, time and page with the lead; a lead without consent may be called by hand and emailed, never auto-texted. Honor an opt-out by any reasonable means within 10 business days (as of 2026, an FCC order effective November 25, 2026 makes one opt-out cover all future telemarketing from that caller; confirm with counsel).
- **Never offer to stop or delay a foreclosure,** an auction or a sale date, and never "save your home". State foreclosure-rescue laws (Tennessee's is Tenn. Code 47-18-5401 et seq.) and the federal mortgage relief rule regulate that promise. Sell a purchase, never relief. The date-to-sell-by page says the company is a home buyer, not a lender, a law firm or a loan modification service.
- **Never claim to be, or not to be, automated;** that question goes to a person.
- **Facts:** a number about houses bought, years or reviews above what the owner's facts file says, or a faster close than it allows, is blocked; a number the file does not hold goes to a person. If you may assign contracts, disclose it where state law requires (Tennessee since March 25, 2025); counsel confirms the wording.

Limits by channel: a text 320 characters, one question, no link; an email subject 40 characters without spam words or "cash", and a marketing email carries an unsubscribe line and postal address (CAN-SPAM); a Meta headline 40 characters; a review ask under 60 words by text or 120 by email; a reply under 80; a testimonial first name and town only; a page headline of 14 words naming the market and a button that says what they get, never "Submit".

Ask in Slack: "Penn, write Google copy for the rental avatar" (`ad_copy`).
