# Local SEO playbook

How a company that buys houses gets found when a homeowner searches Google Maps, Google search or an AI assistant. Scout, the local SEO employee, runs it on a schedule and on request in Slack; Nova reports the results weekly. Setup is in [docs/inbound-team.md](../inbound-team.md).

- **Nothing goes public on its own.** Stages start in plan mode, and a review reply, post or review ask waits as a batch until a named person releases it.
- **The owner decides the profile's identity.** The team never creates a Business Profile or changes its name, address, primary category or primary phone.
- **Rules move.** Check anything marked "as of 2026" against the platform's help pages first.

Google ranks local results on relevance, distance and prominence. Distance from your verified point caps your map reach: win the map near your office with category, reviews and true hours, and the rest of your area with your website, listings and AI answers.

## Business Profile

### Address and service area (owner decides)
One profile per business, owned by the company that signs the purchase contracts; Google does not allow lead generation companies, PO boxes, mailbox stores, virtual offices or unstaffed coworking desks. Show the address only for a real office with signage and a person there during posted hours; otherwise run as a service area business with the address hidden. Hiding it costs some ranking: a 2026 survey of local search specialists put an address in the city of search and a visible address in the top ten local factors. Set `business.service_area_business` to match (true by default); `gbp_audit` flags a service area business that shows its street. List up to 20 service areas within about two hours' drive: both counties, then the towns where you really buy.

### Name (owner decides)
The real name exactly as on your signs, papers and vehicles, never with a city, "We Buy Houses" or "Cash Offer" added. Keyword names are a top suspension trigger because competitors report them. `gbp_audit` flags a name carrying a place you serve or a sales word (we buy, cash, sell, fast, offer). If your registered name holds a keyword, keep the DBA paperwork ready.

### Categories, most literal first (owner decides)
The primary category is the strongest single map factor. Use as few as possible, starting with the one that finishes "This business is a". There is no "Real estate investor", "Home buyer", "Property buyer", "We buy houses" or "Real estate investing service" category. The team checks, in order: **Property investment company**; **Real estate consultant**, only if you truly advise sellers on their options; then any other category the map pack leaders use that carries no legal risk. Avoid **Foreclosure service** (it implies foreclosure rescue, which state law regulates; in Tennessee, Tenn. Code 47-18-5401 et seq.) and **Real estate agency** or **agent** without a license. Change one thing at a time, then watch the rank grid for 3 to 4 weeks.

### Description, services, hours, phone and photos
- **Description:** about 750 characters on what you do, where and how. No link, phone, price, percentage or discount: Google rejects them and the copy check blocks them.
- **Services:** Google's predefined ones, then your own (buying as-is, a rental with tenants, a house that needs repairs), under the same rules. Never "stop foreclosure".
- **Hours** when a person answers. Open 24 hours with nobody there is a suspension risk.
- **One main phone everywhere.** A tracking number may be the profile's primary phone, with the real number as additional, and nowhere else.
- **Website link** tagged `?utm_source=google&utm_medium=organic&utm_campaign=gbp-profile`, so visits are credited to the profile and still read as organic.
- **Photos:** real ones of the team, the office or vehicle and houses you bought, with no seller faces, names or house numbers without written consent; 4 to 8 a month, never stock. Videos run up to 30 seconds (as of 2026). `gbp_audit` does not count photos.

### Posts: one a week
The `inbound_gbp_posts` stage (Tuesday 8:20) drafts one update a week as a `gbp_post` batch; an unreleased post holds the next. Topics rotate: selling as-is, how an offer is worked out, closing, a rental with tenants, cash sale or listing, you pick the date, local people. A deal closed in the last 60 days with `Story Consent` on its record gets a thank-you naming only the town.

The copy check blocks a post over 1,500 characters; **a phone number in the text** (Google rejects it; use the Call button); a link, email or social handle; a dollar figure or a highest-offer claim; a seller's situation (foreclosure, probate, an inheritance, divorce, liens, eviction, a death); a street or ZIP. Drafts also aim for 50 to 110 words, one idea, and no percentages or promises of speed. The Learn more button opens a page tagged `utm_source=gbp&utm_medium=organic&utm_campaign=gbp_post&utm_content=<topic>`, or calls when no site is set.

### Q&A and API access
Q&A is gone (its API closed November 3, 2025, and an AI "Ask" feature in Maps answers from your profile, reviews and website FAQ), and **the team does not read Q&A**: keep a real FAQ page instead. Replies, posts and insights by API need Google's Basic API Access (a profile verified 60 days or more and a matching website); until then reviews come from the public listing through SerpApi, and a released reply or post goes to a person to paste.

### What the owner decides
| Decision | Why it is yours |
|---|---|
| Business name | Must match signs and papers; a change can trigger re-verification |
| Address shown or hidden | The biggest ranking choice, and it must be true |
| Primary category | The strongest map factor; one change at a time |
| Primary phone | One number everywhere; a tracking number only as the profile's primary |

Never edit these while a verification code is pending. If the profile is suspended, fix the cause, gather documents matching its name and address, and appeal once; never create a new profile.

Ask in Slack: "Scout, audit the Business Profile" (`gbp_audit`: the profile against the top three in the map pack, fixes in order, owner decisions marked) or "Scout, who owns the map pack?" (`local_competitors`).

## Rank grid

A geogrid scan shows where you rank in Google Maps across your area, since a phone at your office sees a different map pack than one three miles away. At each point it runs the same Maps search (SerpApi's `google_maps` engine at that point's coordinates) and records where you and every competitor rank in the first 20 results.

- **The grid:** 7 by 7 points, 1 mile apart (49 points over a 6 by 6 mile square), centered on `business.lat` and `lng`, else the service area's center. The size is always odd so the center is your spot.
- **Matching** is by place id, phone or website. A name alone is weak, so put `business.place_id` in the profile.

| Metric | What it is | How to read it |
|---|---|---|
| ARP, average rank position | The mean rank over the points where you show up at all | Flattering: ranking well near the office and nowhere else still looks good |
| ATRP, average total rank position | The mean over every point scanned, a point where you do not show counted as 21 (20 deep, plus one) | The honest number; lower is better |
| SoLV, share of local voice | The share of points where you rank in the top 3, the map pack, out of 100 | The number to grow |

The same numbers are worked out for every competitor, showing who owns which part of the map. The heatmap marks points green (1 to 3), amber (4 to 10), red (11 to 20) or gray (not shown). Each scan is compared with the last one for the keyword: SoLV, an ATRP move of 0.5 or more, and points found.

**Cost:** one SerpApi search per point per keyword, so **49 searches a keyword**, about $0.49 at $0.01 each (`SERPAPI_USD`). The `inbound_rank_grid` stage (Monday 5:30) scans the profile's first three core keywords: 147 searches inside a cap of 150, about 600 a month. On top sit the team's caps of 400 searches and $10 a day. An ask they cannot cover scans nothing and says so, and a scan that runs out leaves the rest of the points gray, never guessed. Answers are kept 12 hours, so a repeat that morning is free.

Ask in Slack: "Scout, run a rank grid for we buy houses knoxville" (`rank_grid`) for the heatmap, the grid and a competitors file. Never scrape Google.

## The three above you on the map

The rank grid says where you show; the map gap says why the three businesses ahead of you might be there. For the money searches it picks the three ranked ahead of you most often at your spot, then compares the four of you on about thirty checks: the profile (category, reviews and their pace, replies, photos, description, hours), the website (title, structured data, the phone, seller situation and place pages, click-to-call, mobile speed, the organic position), off-site (websites linking to each of you and searches for each name, with DataForSEO; the directories the rivals use) and AI answers.

- **Copy only what all three do.** A yes or no check is a gap only when all three have it and you do not; a number is a gap only when you are below the lowest of them (within 5% is level). Something two of three do is "worth a look"; one rival alone is never a gap. A value nobody could measure reads "no data", never zero.
- **Every step carries real numbers**, a "done when" and the number to watch, for example "Their lowest is 121 reviews. You have 34. Ask every seller you close with, and never offer anything in return. Done when: 121 or more."
- **Don't copy** lists what a rival does that breaks Google's rules (a city or "we buy houses" stuffed into the business name, a virtual address); **can't change** lists distance.
- A four-tab dashboard (Overview, Compare, Action plan, Map) and the CSVs; the monthly run (`inbound_map_gap`, the first Monday) says what moved since last month.

Ask in Slack: "Scout, who is above us on the map?" (`map_gap`). Full method: [map gap](map-gap.md).

## Reviews

Reviews are among the strongest map factors, and recent ones count most: in one 2025 study, a business that stopped asking for 18 days lost ground. A steady pace beats a burst, which Google treats as manipulation.

### Asking: every seller, once, plus one reminder
The `inbound_review_asks` stage (10:40 Monday to Friday) stages an ask for each deal that reached `closed`:

- **Every seller who closed,** with no "were you happy?" screen first.
- **One ask within 14 days of the closing, one reminder 5 to 7 days later, never again,** at most 3 asks a run.
- **Text only with written texting permission** (`Text Consent` on the record); a number in the CRM is not consent. Otherwise email, only to an address carrying the seller's own name.
- Do Not Market, litigator, opt-out, death and mail-only holds still apply. A released ask goes to a person to send.

Blocked: any incentive (a gift card, discount, raffle or dollar figure); gating or steering ("if you had a great experience", "5 stars", or asking for keywords or a staff name, which Google barred in April 2026); the seller's street, ZIP or situation; a missing review link (`business.review_link`). Keep it under 60 words by text and 120 by email:

> Hi Pat, it's Sam with Example Home Buyers. Thanks again for trusting us with the house. If you have a minute, would you share how it went? It helps other homeowners here know what to expect: {link} Reply stop to opt out.

Google bans review incentives of any kind and asking only happy customers. The FTC's Consumer Reviews and Testimonials Rule (16 CFR 465, in force since October 21, 2024) bans fake or bought reviews, incentives tied to sentiment and review suppression, with penalties up to $53,088 per violation (the 2025 figure). Never write a review for a seller, pay to remove one or threaten a reviewer.

### Replying within 2 business days
The `inbound_review_watch` stage (daily 9:10) reads new reviews (the API when connected, else the public listing), drafts up to 10 replies a run as a `review_reply` batch, and raises a 1 to 3 star review the same day, then again after 2 business days if it is still unanswered.

- **First name only;** 2 to 4 short sentences, under 80 words.
- **Never confirm anything private about the seller,** even if the reviewer did: no property, street, price, estate, loss, divorce, foreclosure or debts.
- No link or phone number in the reply.
- Unhappy: acknowledge it, say what you will do, invite a call to the office. Never argue.

A draft that breaks a rule falls back to a safe template. Never write: "Glad we got you out before the auction on Example St."

Ask in Slack: "Scout, open the review desk" (`review_desk`): count, rating, pace and reply rate against the map pack leaders, with a draft for each waiting review. Fewer than about 2 new reviews a month is flagged.

## Citations

A citation lists your name, phone and website on another site. Citations weigh less on the map than they did, but AI assistants quote these platforms directly. The audit checks:

- **Bing Places** (Bing, Copilot and ChatGPT search read it) and **Apple Business** (formerly Apple Business Connect; Apple Maps and Siri).
- **Facebook** and **Yelp** (assistants quote both; Yelp feeds Apple Maps), the **Better Business Bureau** (the trust check sellers run) and **Nextdoor**.
- Yellow Pages, Manta, Foursquare, MapQuest, Chamber of Commerce, Alignable, LinkedIn and YouTube.
- **Data aggregators**, which feed hundreds of smaller sites: Data Axle (Infogroup), TransUnion Digital Business Profile (formerly Neustar Localeze) and Foursquare. Submit once to each and check them by hand.

**NAP consistency:** one exact name, phone and website everywhere; a service area business hides its address wherever it can. A listing is flagged when its name is under 85% similar to yours, its phone differs, or its website is another domain. Never put a tracking number on a directory.

The audit makes one search per directory plus one for your phone outside your own site, which finds duplicates under an old name. "Not found" is not proof a listing is missing, so check by hand before creating one. A listing under a near name ("Sample Buyers" for "Sample Home Buyers") counts as yours only when it shows your phone, your website or one of your towns; otherwise it is reported as likely another business, because a company with a similar name in another city is not your listing to fix. Phone lookup pages, which print every number they can find, are counted and set aside: there is nothing to fix on them. It costs about 15 SerpApi searches (capped at 20). The `inbound_citations` stage runs on the 1st at 5:15, or ask "Scout, check our listings" (`citation_audit`). People claim and fix listings; never buy citation packages. Also claim your profile on the marketplace sites that publish "best cash home buyers in [city]" lists: they hold the top results and feed AI answers.

## Website

### What the site needs
A home page that says where you buy, a "sell your house" page, how offers are worked out, real people on the about page, an FAQ, reviews and contact; then situation pages, a hub per county, and city pages only where you have something true and local to say (see the [content playbook](content-playbook.md)).

### Site audit
`seo_audit` (on request) and the `inbound_site_health` stage (Wednesday 4:30, against last week's crawl) crawl up to 60 pages and obey robots.txt.

- **Every page:** an error status; a title missing, over 65 characters (Google shows about 60) or under 20; a meta description missing or over 160 characters; no H1 or several; noindex; no mobile viewport tag; images without alt text; structured data that does not parse; a phone that is not the business phone; no click-to-call link; a lead form with no consent language near it.
- **Site wide:** robots.txt, sitemap.xml, HTTPS, titles or descriptions repeated across pages, pages that error, no structured data anywhere, location pages failing the doorway test.
- **Speed** (PageSpeed Insights, mobile): Core Web Vitals pass with the largest paint in 2.5 seconds or less, interaction in 200 ms or less and layout shift of 0.1 or less. A mobile score under 50 is flagged.
- **Page by page:** `page_tuneup` checks one page against the rules for its type and its one main keyword (title 60 characters or fewer with the keyword in the first half, a 70 to 160 character description, one H1, question headings and a table on a post, real local substance on a money page, schema that says only what the page shows), with the exact current text and a suggested change. `internal_links` finds the orphan pages and the links worth adding, each with the real sentence and the exact words (at most 3 new links on a page, 8 to one page). The `inbound_page_checks` stage checks every money page again each six months, with Google's own index status. Full method: [page tune-up](page-tuneup.md).
- **Which pages to build:** the keyword map (`keyword_map`) gives each seller search its local volume or "no data", one main keyword per page, and the page that targets it or "missing"; a missing page is recommended only when there is demand, the results show pages dedicated to the topic, you really offer it, and the page would be at least half different from its siblings. A "near me" search is never a page's main keyword. Full method: [keyword map](keyword-map.md).

### Structured data
`schema_markup` writes JSON-LD to paste and lists what is wrong with the current markup. Use type **LocalBusiness** (a cash home buyer is not a RealEstateAgent). A service area business shows no street, only its city and state, and names its `areaServed` (cities and counties); a storefront gives its full address and coordinates. Put the phone in international form (+1-865-555-0100), keep every URL absolute, list `sameAs` only for profiles you own, and carry **no aggregateRating** on your own markup, since Google ignores self-serving stars. Add Service markup to service pages and FAQPage markup to FAQ blocks.

### Location pages, not doorway pages
Google demotes doorway pages, near-copies made to rank for each town. The audit (`src/inbound/pagecheck.py`) tests the pages whose web address names a place you serve:

1. Every place name and number is masked, so a city swap reads as identical.
2. The text becomes overlapping five-word runs. **Two pages sharing half or more of their runs are near duplicates.**
3. Each page needs **five or more local facts** the other pages do not all share: distinct numbers, named places, and process words such as probate court, clerk and master, register of deeds, trustee, codes enforcement or a ZIP code.
4. A page under 300 words is thin.

The verdict is "doorway risk" (any near duplicate pair, or more than half the pages weak), "needs local substance" or "clean". Also delete the town's name and read the page: if it reads the same, do not publish. Add at most two location pages a month, each fact-checked and edited by a real, named person.

## Search Console

Search Console needs the inbound Google sign-in and the property in `INBOUND_GSC_SITE`. The `inbound_search_console` stage (Monday 6:40) reads the last 28 days against the 28 before, ending three days ago because the data settles late:

- **Clicks, impressions, click rate and average position** against the period before.
- **Striking distance:** queries at positions **8 to 20** with at least 20 impressions, one good page update away from page one.
- **Local queries:** searches naming a place you serve or saying "near me".
- **Pages splitting a search:** a second page holding 20% or more of a query's impressions.
- **Movers:** queries that gained clicks, lost them or newly appeared.

Update the page that ranks for a striking-distance query (local facts, the week's video). Draft a page for a local query that has none, after the doorway test. A split becomes a decision: pick one page and link the other to it, merge two pages that cover the same topic, or make them different when they serve different intents; a sure decision says "do this", an unsure one goes to a person with the evidence. Remy's content plan reads the same queries.

Ask in Slack: "Scout, Search Console for the last 90 days" (`gsc_report`).

## AI answers

More homeowners ask an AI assistant who buys houses near them, and map success does not carry over: in one 2026 study, Maps named a tracked business about two times in three and AI surfaces about one in three, and repeated AI runs agreed only 20% to 33% of the time.

Ten seller questions a homeowner asks when choosing a buyer, built from the profile's places, one per seller avatar plus the general ones and the keyword map's questions (up to 25 on an ask). For the example profile, the first reads "Who are the best cash home buyers in Knoxville, TN?" **The business name never goes into a question;** each answer is checked on your own machine for your site, domain or name.

The `inbound_ai_visibility` stage (Mondays, 6:10) asks **Google's AI Mode** through SerpApi once per question, searched from your main city, and **a model that searches the web live** through OpenRouter once per question, with data collection denied. That is 20 answers, about $0.30 a week, capped at $1 a run.

- **Named share:** half the answers or more is healthy, 10% to 49% is "visible sometimes", and **under one in ten is a warning.** Read the trend against last week, by question and by engine. Answers that link your site are counted apart from answers that only name you.
- **Wrong facts:** an answer that names you with the wrong phone, the wrong place or the wrong line of work (a realtor, a lender, "lists houses") is quoted for a person to correct where the answers read it: the Business Profile, the site, the listings.
- **Content gaps:** each question no answer names you in is saved as a content gap for Remy, who answers that exact question next.
- **Cited sources are the next listings to win:** the directories the answers lean on go to your citation work, and the other cited pages to the link prospect sweep, which reads them free. Full guide: [AI citations](ai-citations.md).
- **Named instead:** the competitors from your last rank grid that the answers mention.
- It is a steady proxy, not the consumer apps, which can answer differently.

What moves it: a complete profile, a page per service and county (service and location pages are what AI answers cite most from business sites), a real FAQ page, consistent listings, places on "best of" lists, reviews on more than one platform, and recent YouTube videos. An llms.txt file is not a lever: Google's 2026 guidance says Search does not use it.

Ask in Slack: "Scout, check the AI answers" (`ai_visibility`). By hand: ask Google (AI Mode) and two AI assistants the ten questions once each, with your location set to your main city, and note who they name, whether each answer links you, and which pages they cite.
