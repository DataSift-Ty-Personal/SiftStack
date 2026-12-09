# Link building playbook

How Scout, the inbound team's search employee, finds honest links for a local home buying company, writes to
the people who run those pages, reads their replies and checks which links were won. This is the operator's
guide: what each piece does, what to set up once, what a week looks like, and the calls that stay with the
owner.

Everything here reads and drafts on its own. Nothing is emailed until a named person releases a batch on a live
box, and nothing ever offers money, a product, a service or a swap for a link.

## Why links, and which ones

A link from a local page a homeowner already trusts does two jobs. People click it, and search engines read it
as a vote from someone local. One link from the county library's probate resources page is worth more than a
hundred directory listings, and it is the kind of link a competitor cannot buy.

Scout looks for ten kinds, highest value first. The first eight can be written to; the last two cost money and
are a list for the owner to price.

| Kind | Who runs the page | What they are offered |
|---|---|---|
| Data story | A local reporter who covers housing, courts or real estate | A finding from the business's own public-record data, with its source |
| Resource page | A library, nonprofit, court self-help page or attorney "helpful links" page on estates, probate, moving, seniors or home repair help | A plain guide that fits the page |
| Page AI answers cite | A page Google's AI Mode or a web-searching model cites when a homeowner asks a seller question | Its route: a guide to add, a place on its list, a local view for its next story, or an article |
| Referral partner | Estate and probate attorneys, estate sale companies, senior move managers, title companies, property managers | A guide their clients can use |
| Buyers list | A "best cash home buyers in <city>" list, a local directory of buyers, a page that names a competitor | The business's own site |
| Unlinked mention | A page that prints the business's name without linking to it | The business's own site |
| Contributor article | A local or topical site that says it takes outside articles ("write for us") and charges nothing | One useful article idea, at most 2 new sites a month |
| Podcast or channel | A local real estate or homeowner show that takes guests | A short video or guide showing how the owner explains an as-is sale |
| Association | Chambers, investor associations, business associations | Never emailed: membership costs money |
| Local sponsor page | A youth league, food bank, senior center, housing nonprofit or community foundation that thanks its business supporters in public | Never emailed: a sponsorship costs money, and is never given for a link |

A data story is only ever pitched from a finding the owner typed into the profile with its source
(`links.data_stories`). Scout never makes up a number for a reporter.

## Where the prospects come from

One sweep (`agents/autopilot/inbound_links.py` `sweep()`, the same for the workflow and the monthly stage) reads
three sources, each page once:

1. **Google searches** through SerpApi for each searched kind in the service area, contributor sites and local
   sponsor pages among them.
2. **The pages AI answers cite.** The weekly AI visibility check keeps every page the answers cite for the
   seller questions (`docs/inbound/ai-citations.md`). Those pages are read for free. With no check in the last 30
   days, the sweep asks Google's AI Mode 3 seller questions inside its own search cap.
3. **The links the rivals share.** The three businesses above us on the map (the map gap's newest run, else the
   newest local competitors check, else the profile's competitors) are compared in pairs through DataForSEO's
   domain intersection, which leaves out every site that already links to us. A site must link to at least two
   of the three.

A site is left out before it is read when its spam score is over 30, more than 70% of its links are nofollow
(when DataForSEO reports it), its domain ends in an ending that is mostly link spam (.xyz, .top and the like),
its name carries spam topics, it links to only one rival, or it is a rival's own site or our own. A directory
two rivals use (Yelp, BBB, Manta) is not an email: it is handed to the citation audit.

Each site that links to the rivals is read once: its front page, and when the link is not there, one sponsor,
partner or resource page. The page that carries the link is kept as the evidence, with its rel. Then the site is
typed from that page: a sponsor page (the owner's call), a news site, an association, a list, a resource page or
a referral partner. A site that sells posts or links, marks the rival's link sponsored, or carries paid
placements is skipped and the reason said. A site whose pages show no kind is left for a person.

**Authority** is DataForSEO's rank (0 to 100) and spam score for every prospect, two bulk calls. Without
DataForSEO both read "no data" and the score uses the free hints (a government or school site, a news outlet, an
established association). A local sponsor page is never scored on authority: it is ranked by nearness (the
business's own city first, then another city or neighborhood it serves, then its county) and fit (housing,
seniors, families, neighborhoods), so the youth league down the street is never dropped for a low number.

**A local sponsor page needs both pages**: a donate or sponsor page, and a public page listing the businesses
that support the group (found from its front page's links and its sitemap). A group with only one of the two is
left out and says which is missing. Scout never asks what a sponsorship costs and never offers one for a link;
the list is for the owner to price.

**Contributor sites** must say they take outside articles, show no price for posts and be about something a
seller reads (homes, estates, moving, seniors). At most `contributor_per_month` new sites a month (2) are kept,
best score first; the rest wait for next month and say so.

**Robots.txt** is read once a site a run and obeyed for the token SiftStack and for every reader. A site whose
robots.txt does not answer is not read at all.

**A page AI answers cite** is left out when the newest date it states is more than 2 years old, when it is a list
that ranks its own author first, when it is a rival's own page, or when it already links to us. When it names us
without a link, it becomes an unlinked mention and is asked for the link whatever its age, with its own words
kept. Otherwise its route decides the email: get listed (a list or directory), pitch an addition (a guide or
resource page), be quoted (a news story), or contribute (a site that takes articles).

## The rules every email follows

From Google's spam policies (developers.google.com/search/docs/essentials/spam-policies, "Link spam"):

> "Link spam is the practice of creating links to or from a site primarily for the purpose of manipulating
> search rankings."

Its examples include "Exchanging money for links, or posts that contain links", "Exchanging goods or services
for links", "Excessive link exchanges ("Link to me and I'll link to you") or partner pages exclusively for the
sake of cross-linking", "Using automated programs or services to create links to your site", and "links with
optimized anchor text in articles, guest posts, or press releases distributed on other sites." On paid links:
"It's not a violation of our policies to have such links as long as they are qualified with a rel="nofollow" or
rel="sponsored" attribute value to the <a> tag."

So every link email, checked in code before it can be staged (`inbound/linkoutreach.py`):

- offers one real, live page that helps the other site's readers, and leaves the link to its editor;
- never offers money, a gift, a service, a referral or a swap, never asks for a "dofollow" link, never chooses
  the words of the link, and never offers a guest post for a link;
- opens on a line about THEIR page (its title, or a fact printed on it), never praise, and a number in that line
  must be printed on their page;
- is under 130 words (under 120 for a page AI answers cite and a contributor pitch) with one question and one
  link, plain text, no tracking;
- has an honest subject (no "Re:" on a first email).

A page AI answers cite is told which seller question it answers, in the homeowner's own words. A contributor
pitch offers one useful article idea for the site's readers (the seller question the page answers, else a topic
that fits what the site writes about, with one fact from the business's own work when the business brief gives
one) and a page the owner wrote as a sample of the writing. It asks for nothing in return: no link, no chosen
words, no followed link, no payment either way. A pitch that asks for a link is refused in code.

From the FTC's CAN-SPAM guide (ftc.gov, "CAN-SPAM Act: A Compliance Guide for Business"):

> "The law makes no exception for business-to-business email."
> "Your message must include your valid physical postal address."
> "You must honor a recipient's opt-out request within 10 business days."
> "Don't use deceptive subject lines."

So every email is signed by a real person with a full name, the business name, its site and phone, a valid
postal address, and the line "If you'd rather not hear from me, reply no and I won't write again." An opt-out
is recorded the moment the reply is read and that address is never written to again. With no postal address in
the profile (or `COLD_EMAIL_ADDRESS`), nothing stages at all. The FTC's guide accepts a post office box
registered with the Postal Service or a private mailbox at a commercial mail receiving agency.

## How it runs

| Piece | What it does | Money |
|---|---|---|
| `link_prospects` (Scout's workflow) | The sweep above: the searches, the pages AI answers cite and the links the rivals share, each page read once with robots.txt obeyed; leaves out sites that sell posts, link farms, spam topics, directories, platforms, our own site and the rivals' own sites; scores the rest 0 to 100, keeps one prospect and one person per site, and matches each to a live page the business can offer. Writes a CSV, a page to read, and the list `link_outreach` picks from. On a dry or free box it pays only when the ask is live or `INBOUND_SPEND_WHEN_DRY=1`; otherwise it reads what is cached and free (the pages the AI check cited) and says what it would spend. | Up to 30 SerpApi searches (about $0.30) and about $0.14 of DataForSEO (cap $0.50); page reads free |
| `inbound_link_prospects` (stage, monthly) | The same sweep on its schedule. In plan mode it makes no searcher and no DataForSEO client: it says what it would search, read and spend. A live run pays inside the stage's and the autopilot's day caps and books both vendors in the ledger. | The same as the workflow |
| `link_outreach` (Scout's workflow) | Drafts one email per chosen prospect, every one held to the rules above, and stages them as one `link_outreach` batch. | A model first line, about a cent each; the template's line when the model's does not pass |
| The release (`release batch N`) | On a live box only: checks each email again with today's profile, verifies each address with ZeroBounce, creates or reuses one Instantly campaign per kind, reads the stored copy back, adds the leads with their own first line and page, turns the campaign on, and writes the link ledger. | ZeroBounce, about $0.008 an address |
| `inbound_link_replies` (stage) | Reads new replies to the link campaigns, sorts them by word rules, records them in the link ledger, blocks an unsubscribe in Instantly, and says on Scout's board what needs a person. | Free |
| `inbound_link_watch` (stage, weekly) | Reads each page that said yes, replied, was won, or was written to more than 14 days ago, and records a link won or lost. | Free |

Both stages run only on the install that cold email calls home (`src/cold_email/coldstate.py`), the same one
that runs the homeowner reply watcher.

### What a prospect list says

Each row has its rank, kind, score, site, page, the person to write to (only an address the site itself prints,
never a guessed pattern), the page to offer, why it sits where it does, the source (search, rivals or AI
answers), its authority and spam score (or "no data"), the route for a page AI answers cite, and the evidence (the
page that links to the rivals, the question an answer cited it for, a sponsor's two pages). A prospect with no fitting page says
which page would unlock it, for example "a guide for families with a house in an estate (for example selling a
house during probate in Knox County)". That is the to-do list for the content team: write that page, add it to
`links.assets` (or publish it through the video-to-blog workflow, whose posts are read automatically), and ask
for prospects again. Cached searches cost nothing on a re-run.

The score adds up: a service-area place on the page or in the domain (up to 25), the page's topic (estates,
probate, moving, seniors, homes, up to 20), the kind's value (10 to 30), authority (a fifth of DataForSEO's rank,
else the free hints: a government or school site, a news outlet, an established association; up to 20) and fewer
outbound links (up to 5). A local sponsor page counts only nearness, fit and its kind.

### What an email looks like

```
Hi Jamie,

I came across your page "Probate and estate resources" while looking at local help for families in Knoxville.

We wrote a plain guide that may fit there, What to do with an inherited house in Knox County: https://www.example.com/guides/inherited-house

Would it be a good fit for your page?

If you'd rather not hear from me, reply no and I won't write again.

Pat Sample
Sample Home Buyers, example.com, (865) 555-0142
100 Example Ave, Knoxville, TN 37902
```

One follow-up goes 7 days later (5 business days on the campaign's Monday to Friday schedule), naming the page
again. There is never a third email.

## Set up once

In the inbound profile (`config/inbound_profile.json`, on the box `INBOUND_PROFILE_JSON` or
`/data/inbound/profile.json`):

| Setting | What it is |
|---|---|
| `links.sender_name` | The real person who signs, first and last name (or `INBOUND_LINK_SENDER`) |
| `business.postal_address` | A valid postal address for the footer (or `COLD_EMAIL_ADDRESS`, parts split by `|`) |
| `links.sending_accounts` | The Instantly inboxes link outreach sends from (or `INBOUND_LINK_ACCOUNTS`, a comma list) |
| `links.share_inboxes` | `true` only if those inboxes may also send a homeowner campaign; otherwise a release refuses |
| `links.daily_per_inbox` | Emails a day per inbox (default 10, at most 30) |
| `links.instantly_timezone` | Only when the business's zone has no match on Instantly's list (Pacific does not) |
| `links.market` | The market in each campaign's name (default the home city) |
| `links.assets` | Published guides to offer: `url`, `title`, `kind` (guide, page, video), `topics`, `avatar` (inherited, moving, repairs, landlord, general) |
| `links.data_stories` | Findings a reporter may be pitched: `url`, `finding`, `source` (all three, or it is left out) |
| `links.max_searches`, `links.max_pages` | A run's limits (default 30 searches, 60 page reads) |

The `inbound_link_prospects` block in `team/autopilot.yaml` holds the sweep's settings, read by an ask in Slack
too: `max_searches` (30), `max_pages` (60), `max_usd` (DataForSEO a run, $0.50), `contributor_per_month` (2),
`sources` (search, rivals, citations), `citation_days` (30: how old an AI visibility check may be) and
`ai_mode_questions` (3: asked only when there is no recent check). An ask may set any of them for one run.
DataForSEO needs `DATAFORSEO_LOGIN` and `DATAFORSEO_PASSWORD`; without them every other source runs and authority
reads "no data".

In Instantly: inboxes of their own for link outreach, warmed up, on a domain that is not the homeowner
campaign's, so a link contact's reply never lands beside a seller's and a spam complaint from one program never
costs the other its inboxes. The release builds each campaign the way the homeowner campaign was proven:
Monday to Friday 9 to 5 in the business's zone, text only, no open or link tracking, stop on reply.

`ZEROBOUNCE_API_KEY` verifies each address before it is added. Without it the release still runs and says the
addresses went out unverified; with it, an invalid address is held and marked bounced, and an address
ZeroBounce cannot judge waits.

## A week of link building

1. Ask Scout: "Scout, find link prospects." Read `link_prospects.md`: who to write to, what to offer, what is
   waiting for a page, what costs money, and which sites already link to you.
2. Write the page the waiting prospects need, if the list says one would unlock several.
3. Ask Scout: "Scout, draft link outreach for 1, 3-5" (ranks or sites; with no picks it takes the best ones that
   can be written to now, up to ten). Read `link_outreach_drafts.md`.
4. Release the batch from Slack on a live box (`release batch N`, then `confirm N`). Only the people named in
   `AGENTS_RELEASERS` can.
5. Replies come to Scout's board. Answer the ones that need a person in Instantly's Unibox.
6. The weekly link check says which links were won (plain, nofollow, sponsored or user content) and which were
   lost. A thank-you note to a site that linked is a nice touch, sent by a person.

## Replies

| A reply that | Is recorded as | What happens |
|---|---|---|
| says yes or asks to see it | interested | For a person to answer in the Unibox |
| says the link is up | replied | The weekly link check confirms it |
| asks a question, or cannot be sorted | replied | For a person to answer |
| names a fee or a price | paid asked | For the owner: a paid link must carry rel="sponsored", and paying is the owner's call |
| asks for a guest post or an article in exchange | replied | For a person; a post is never written for a link |
| says yes to a contributor pitch ("please write an article for us") | interested | For a person: the article we offered, never with a link asked for |
| asks for a link swap | replied | For a person; a swap is link spam under Google's policies |
| says someone else handles it | replied | For a person; they may name who to write to |
| says no | declined | Never written to again, nor anyone at that site |
| asks not to be written to | unsubscribed | Blocked in Instantly at once; never written to again |
| bounces | bounced | The address is not used again |

Nothing is ever answered automatically. Replies are sorted by word rules, never by a model, and a reply that
names a fee is always read as a fee question even when it also says no.

The homeowner reply watcher (`src/cold_email/replies.py`) passes over every reply the link stage reads: a
reply in a link campaign, or from an address a link campaign wrote to. An address the homeowner program also
holds stays with the homeowner watcher, so a seller is never missed. With no link ledger the homeowner watcher
behaves exactly as it always has.

## The link ledger

`links_ledger.json`, beside the cold email state (`/data/cold_email` on the box), is the team's own record:
every prospect found, staged, written to and how it answered, keyed by address, and every link campaign. It
decides:

- a site written to with no reply waits 90 days before anyone there is written to again;
- a site where someone said no or opted out is never written to again;
- an address waiting in a staged batch is not staged twice;
- a reply to a link campaign is never read as a homeowner's.

It is written under its own lock, so the reply stage and the link check never lose each other's rows.

## Costs

| What | About |
|---|---|
| One prospect run | Up to 30 searches ($0.30) and, with DataForSEO, 3 domain intersections and 2 bulk calls (about $0.14, cap $0.50); page reads free. Without DataForSEO, the searches only. On a dry box with no spend allowed, nothing |
| A first line from the model | a cent or less each, inside the inbound team's daily dollar cap |
| ZeroBounce | $0.008 an address, at release |
| Instantly | the existing plan; the link inboxes and their domain are a separate small monthly cost |
| Sponsorships and memberships | the owner's call, priced from the list Scout gives |

## The owner's calls

- Which inboxes send link outreach, on which domain (they should not be the homeowner campaign's).
- The postal address for the footer, and the full name of the person who signs.
- Whether to pay for any association or sponsorship on the list (a sponsor link should carry rel="sponsored"),
  and the budget for local sponsorships. Scout ranks them; the owner prices them.
- How many contributor articles a month the owner will write (today 2 new sites a month), and who writes them.
- Whether the box may spend on a Slack ask while it is dry or free (`INBOUND_SPEND_WHEN_DRY=1`), or only the
  monthly stage once it is named live.
- What to do with an address ZeroBounce cannot judge (today it waits).
- Whether a site that said no stays closed for good (today it does).
- The first live release: look at the campaign in Instantly once to see that the follow-up lands 5 business
  days later and that each lead's first line and page are filled in.

The community skill `local-seo-engine` carries the same engine for anyone without SiftStack: `links queries`,
`links prospects`, `links drafts` and `links check` print what Scout would, and send nothing.
