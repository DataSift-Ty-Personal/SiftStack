# Content playbook

What sellers watch and read before they call: local YouTube videos, the Shorts cut from them, Business Profile post topics, local pages, past sellers' stories, and the seller landing page. Remy plans and packages all of it on paper, and Nova scores landing pages. A person films, edits, approves and publishes: nothing the team does posts, publishes or sends until a person releases it. Setup is in [docs/inbound-team.md](../inbound-team.md).

## House rules

- **Name the place on purpose.** The viewer searched for it, so the county and city go in titles, descriptions, chapters and spoken lines.
- **Never invent a number.** Every local figure is a slot, "[local fact: what; source: where]", until a person fills it from the named source. A draft that brings in a number its source does not say goes back to the template.
- **Educate, never pressure.** Probate, an inherited house, a lien, a divorce and a foreclosure are explained in neutral third person and never said to be the viewer's own. A foreclosure piece never offers to stop or delay the sale; it points to a HUD-approved housing counselor and a lawyer.
- **Real over drawn:** real screens and real places, a coded card only where nothing real exists, never a generated face or a cloned voice.
- **Privacy is stricter for homeowners:** blur house numbers, street signs, mailboxes, license plates and anything readable on a document; keep neighbors and family photos out of frame; check every blurred screen at full size; anyone on camera other than you gives written consent covering face, voice and first name.
- Captions on for Shorts and social, and music only from a licence the business owns.
- **A person does** the filming, consent, every privacy check at full size, the music by ear, the title pick and the publish go.
- **Every draft reads the business brief.** "Nova, build the site brief" (`site_brief`) keeps one record of what the business is, where it works, its offer and what it never promises, its proof (each fact with its source: the profile, the owner's own "Fact:" lines, or a plain statement on the business's own site), its voice and what it never says. Every model draft gets the part that fits its job; a review reply gets the name, the sender and the private-facts rule, never the proof. A marketing claim on the site ("best", "fastest") is not a fact, a number comes only from the owner or the profile, and whatever is missing becomes a question for the owner.
- **A story is the owner's, or it is a placeholder.** A first-hand story the business has not given shows as "[A real closing story from the owner goes here]" and is never invented. Give one as a "Story:" line to `site_brief` or with the ask, with the seller's written permission for anything that could identify them.

## Calendar

The `inbound_content_week` stage (Friday 9:20) plans next week on paper; ask "Remy, plan the next four weeks" (`content_calendar`) for a month. Each week holds:

- **One local YouTube video.**
- **The Shorts it should yield:** three, each with a hook and a payoff, cut once the video is filmed.
- **One Business Profile post topic.**
- **One page update.**

### Choosing the video
The weeks fill from four sources, in this order:

1. **Search Console** (when connected): the last 28 days' seller queries at positions 8 to 20 with real impressions, or queries naming a place you serve or "near me", matched to a topic in the bank. A page-two query scores highest and a local query next.
2. **The keyword map** (Scout's `keyword_map`, [keyword-map.md](keyword-map.md)): the post and situation pages it calls missing, or weak (a page exists but ranks past 10 or its title lacks the search), best priority first, each mapped to its topic.
3. **Questions AI answers leave you out of** (the AI answer check saves them, see [ai-citations.md](ai-citations.md)): each one goes to its seller situation, labelled "AI answers leave you out of this one". The map and these questions take turns.
4. **The seller topic bank** fills whatever is left, in order:

1. How probate works
2. Selling a house as-is
3. How a cash offer is worked out
4. Selling an inherited house
5. How long a house sale takes
6. Cash buyer or listing with an agent
7. Selling a rental house with tenants
8. Closing costs when you sell a house
9. Selling a house with a lien
10. What happens after you ask for an offer
11. Selling your house before a move
12. How to check a home buyer is real
13. Selling a house during a divorce
14. How foreclosure works
15. What to do with things left in a house

The hard topics are spaced out so a month never reads as a run of bad news, and a topic planned in the last 6 weeks goes to the back of the line. A court topic (probate, an inherited house, a lien, divorce, foreclosure) names the county; the rest name a city, taking turns. The calendar says which source picked each week (search, the keyword map, a question AI answers leave you out of, or the bank), with the number behind it.

### Post topics
**The week's Business Profile post is the week's blog post.** When you tell Remy the post's live link (`video_blog published_url: ...`), its Business Profile post (under 1,500 characters, no phone, email, link or social handle in the text: the post's Learn more button carries the link, tagged `utm_source=gbp`) goes to Scout's weekly post stage once, as a `post_ready` draft the stage takes first. It is staged for a person to release like every other post; nothing posts on its own. A blog post marked published twice hands over once. The calendar still saves a topic from the post bank as the week's backup, for a week whose post is not published in time.

The backup comes one a week from the post bank: what happens after you ask for an offer, how a cash offer is worked out, who pays closing costs, how long a sale takes, selling a house that needs repairs, selling a rental with tenants, selling before a move, things left in a house, checking a home buyer is real, cash buyer or agent, what to expect at a walkthrough, and "we buy houses in [place]". A post may never name a private situation, so a hard topic's week pairs with a neutral post, and every topic passes the post rules in the [local SEO playbook](local-seo-playbook.md#posts-one-a-week). The topic is saved in the team's history, and Scout's weekly post stage (`inbound_gbp_posts`) drafts from it first: the topic and its angle brief the draft, the closest built-in template is the fallback, and the topic is marked used once its post is staged for release. With no planned topic waiting, the post stage uses its own rotation. Set `posts_per_week` higher only if you also post more than once a week.

### The page update
- A page already ranks for the week's query: **update** it with the local facts and embed the video.
- Two pages split a query: **merge**, picking one to answer it and linking the other to it.
- The site already has a page for the topic's seller situation (the keyword map found it): **update** that page
  with what the video teaches and embed it. When the situation has more than one page, the one whose search fits
  the topic: an as-is video goes on the as-is page, not the code violations page.
- Otherwise: **draft** the topic's page with `page_draft` and embed the video once it is up.

The stage plans each week once; a second run that week reports the same plan and saves nothing twice.

## Video

"Remy, plan a video on selling an inherited house in Knox County" (`video_plan`) plans one video end to end: an outline, a run of show, a shot list, packaging and the Shorts it should yield.

### The skeleton
6 to 12 minutes, 8 by default, budgeted at 150 spoken words a minute:

| Part | Share | Words at 8 minutes | What it holds |
|---|---|---|---|
| Hook | 5% | 60 | one line on the topic and the place |
| Promise | 7% | 84 | "By the end, you will know" what the video covers; who you are; the soft push: "If you would rather talk it through, the link in the description reaches us." |
| The steps | 45% | 540 | each step opens on a step card |
| Local specifics | 20% | 240 | how it works in your county, every figure a source slot |
| Questions people ask | 15% | 180 | the objections, answered |
| The one ask | 8% | 96 | "If you want an offer on a house in [place], call or text us, or use the link in the description. Getting an offer costs nothing, and you don't have to take it." |

The lines are anchors the speaker riffs from; only the figures are exact.

### Run of show and shot list
The run of show is two tables. Table 1 gives every anchor line, camera or screen, and what the viewer sees: you, a coded step card or call-or-text card (never stock or generated images), a real page captured at 2x and dated for a figure from a page, register, court or trustee, or b-roll under the second line of each step so a talking stretch keeps moving. Table 2 lists every asset with its maker, file, status and privacy note.

The shot list: one camera at 4K, medium framing, a plain shirt with no text, the background a stop darker than your face and one light behind you; speech peaking between -12 and -6 dBFS, with 30 seconds of room tone at the end; say "cut" and restart a stumbled line; capture every page at 2x before filming and note each date; shoot two extra takes of the opening line, which is also the first second of a Short.

### Packaging
`youtube_metadata` packages a finished video from its transcript (post the caption file in the thread; a YouTube link needs yt-dlp on the box).

- **Three place-led titles:** "[Topic] in [place], [state]: what to expect", "[Topic] in [place] (step by step)" and "[Topic] in [place]: the honest answer". The owner picks one and keeps two as alternates. A title names the place, stays under YouTube's 100-character limit (about 60 show in search, and over 70 is flagged) and carries no clickbait.
- **The description** opens with the tracked link ("Get a cash offer on your house in [place]: [link]", with UTM tags naming YouTube and the video), then a plain paragraph of 3 to 5 sentences naming the place and topic, then the chapters, all under 5,000 characters.
- **Chapters:** the first at 0:00, at least 3, each starting at least 10 seconds after the one before.
- **Tags:** 10 to 15, under 500 characters in all.
- **Thumbnail:** 1280 by 720 and under 2 MB; three words or fewer that never repeat the title; a real photo of the owner, never a generated face; one object that names the topic (a house key, a court folder, a for-sale sign); no arrows or red circles; house numbers, signs and documents blurred.
- A Business Profile video runs at most 30 seconds, 75 MB, 720p or better.

### Cut plans: Shorts from a long video
"Remy, cut plan" with a caption file (.srt, .vtt or .sbv) or a transcript (`cut_plan`) finds the Shorts on paper:

- **25 to 60 second windows that stand alone:** a hook in the first sentence, the meat, and a real payoff (a rule, a number, a verdict or an action). Windows never overlap.
- **Scoring:** opening on a hook and landing a payoff count most. A window that starts on "and", "but", "so that" or "because" leans on what came before and scores low. A pace of 2.2 to 3.6 words a second and naming the place add a little.
- Each window gets in and out times, its opening line, a **hook card of 6 to 12 words** (a direct question, a how-to with an outcome, a conditional claim, a numeric breakdown or step by step), and captions re-timed for the clip: two-word cards for split-screen ads, 4 to 6 words for organic clips, every caption file checked for negative, empty or out-of-order stamps.
- Filler words are suggestions, never automatic cuts: "like" and "actually" are often real words.

A recorded call carries a seller's voice: no clip from it goes public without that seller's written permission.

### Case studies: only with written permission
"Remy, case study for 12 Example St, Knoxville" (`case_study`) writes a past seller's story from the closed deal's record, and only when the seller's written permission is on file.

- **First name and town only.** Never the street, the house number, the price or why they sold.
- It opens "[First name] sold a house in [town] to [business]." The days from first call to closing come only from the deal file, and the seller's own words only with their OK. A line that breaks a rule is dropped and named.
- With no permission on file, no story is written; the workflow drafts the request instead: "Hi Pat, it was good working with you on the sale. Would it be OK if Example Home Buyers shared a short story about it on our Google profile and website? We would use your first name and your town only, never your street, the price, or anything personal. A quick reply saying yes in writing is all we need."
- The permission covers only the uses it names. An ad needs permission that names ads, and Penn checks the platform's testimonial rules first.
- A testimonial on your own site is your own advertising: a claim like "closed in five days" must be true and typical, and any disclosure wording is the owner's and counsel's call.

## Local pages

"Remy, draft a page on selling an inherited house in Blount County" (`page_draft`) writes one of two kinds:

- **A situation page:** a topic from the bank (inherited houses, probate, repairs, tenants, liens and the rest), or a plain skeleton for one outside it.
- **An area page:** "we buy houses in [city]".

Each draft carries an H1 naming the place, a short intro, then sections whose every heading is a question a seller asks, each answered in two sentences directly under it ("Who can sell a house in probate?", "What is different in Blount County?", "How does a sale with us work?", "What is the catch?"), a local section of slots to fill, one comparison table where the topic has a comparison (a cash buyer or listing, timelines, closing costs: never more than one), the questions people ask, the owner's closing story (or its visible placeholder), a "Get my offer" button, and a footer with the business name and the Equal Housing Opportunity line. It comes as markdown and HTML with structured data: a Service node with the page's place as its area served, FAQPage markup for the questions, and breadcrumbs. The check file lists where every filled line came from (a slot's named source, a fact given in the ask, or the owner by way of the brief).

### Real local facts
An area page's slots ask for the county offices a seller deals with there (the deed and the property tax, from the register of deeds and trustee pages); common repairs in older houses there (from your walkthroughs); how long a sale with you usually takes there (from your own closed deals, and only what is true); and the neighborhoods or ZIP codes you buy in most. A past seller's story is the owner's closing story from the brief, never a slot a draft fills. Every legal statement links a primary source with a "last verified" date, is re-checked every six months, and is read by a person, ideally a lawyer, before it goes live.

### The doorway test
A page that reads as another page with the place swapped is a doorway page, which Google demotes. Each draft is held against the site's own location pages and earlier drafts:

- Place names and numbers are masked, the text becomes overlapping five-word runs, and the runs are compared.
- **A draft sharing half or more of its runs with an existing page is refused,** the same line the weekly site audit draws, so a draft that passes is never flagged later. Same place: update that page instead. Another place: add a section to the existing page, or give the new one more words of real local facts the other lacks (the workflow says how many).
- A page under 300 words is thin. Every page should carry five or more local facts of its own.
- The verdict is doorway (refused), thin, needs local facts (slots still empty), or ready for a person.

The weekly site audit flags pairs of live pages at half their runs shared, a stricter line than the draft check, so aim well under it. Before publishing, delete the town's name and read the page: if it reads the same, it is not ready. Add at most two new location pages a month.

### How a situation page talks
Write to the person ("If you've inherited a house in Blount County"), never "motivated seller" or "distressed owner". Put the process first, the offer second, and other options beside it. Every page carries the honest comparison: "We are investors, so we usually offer less than a listing might bring. What you get is speed, certainty and no repairs. If listing would likely bring you more and you have the time, we will say so." For AI answers, put the plain answer in the first 40 to 100 words, then sections headed by the questions sellers ask, each answered in its first two sentences so the answer can be lifted on its own, one table where the topic compares options, and the questions people ask. Which pages to build at all is the keyword map's call: one main search per page, chosen on intent, and a page only when it passes the four tests in [keyword-map.md](keyword-map.md).

## Seller page rubric

`landing_brief` scores a live seller page out of 100, or plans a new one from a topic. Every part is scored only from what the page shows.

| Part | Points | What earns them |
|---|---|---|
| Outcome and certainty | 15 | The outcome (a cash offer, selling the house) in the headline, the line under it or the first 60 words: 6. What makes the sale certain (your own money, no bank approval, the seller picks the date): 5.25. A number about time or process near the top: 3.75 |
| Local proof | 15 | Two or more testimonials signed with a first name and a town: 6.75 (one: 3.75). A count of houses bought: 3. Reviews shown: 2.25. Two or more places named: 3 (one: 1.5). Capped at 10.5 when the count is not in the facts file |
| Time to close | 8 | A stated time to close: 4.8. The seller picks the date: 3.2 |
| Effort removed and simplicity | 12 | 1.44 each for as-is, no repairs, no cleaning, no showings, and no fees or commissions. A menu of three links or fewer: 2.4. Fast on a phone: 2.4 (middling or not measured: 1.2; slow: 0) |
| Headline and message match | 12 | A headline of 14 words or fewer: 3.6. It names the market: 3.6. It names the outcome: 2.4. It echoes half or more of the ad's words: 2.4 (a quarter: 1.2; no ad given: 1.2). Keep one H1 |
| What we cover | 8 | Items you truly cover (closing costs, no commission, no fees, the paperwork, things left behind, the title work, moving help): one 3.2, two 5.6, three or more 8 |
| Honest comparison and risk | 8 | The honest comparison with listing: 4. Getting an offer costs nothing and they need not take it: 4. A price claim or any guarantee caps the part at 4.8 |
| Form and CTA | 12 | The property address first: 3. Four required fields or fewer: 2.4. A button that says what they get, such as "Get my offer": 3 (another label: 1.44; "Submit", "Learn more", "Click here" or "Get started": 0). Consent words with the phone field: 2.4. A click-to-call link: 1.2 |
| Voice and compliance | 10 | 10, less 3 with no Equal Housing Opportunity line and 1 for each other warning. Any compliance block fails the page whatever the total |

### Gates
- **85 or more ships.**
- **70 to 84:** fix, then ship.
- **Under 70:** do not ship.
- **Any compliance block** (a dash, a price claim, a rescue promise, a form without consent words) fails the page until it comes out.

### The fixes, in order
1. Any [PLACEHOLDER] or [CONFIRM] marker still showing on the live page.
2. Compliance blocks.
3. Every other fix, the biggest missing points first, each named with its part and score.
4. The questions sellers ask before they call that the page leaves open: Is this a scam? How did you get my information? Will you lowball me? Will you change the price after the walkthrough? Do I pay anything? Will my neighbors know?
5. Hidden form fields for the click ids and UTM tags, so every lead is credited to its channel.
6. Structured data: LocalBusiness, plus Service and FAQ markup on the page, and any problems in what is there.

A person checks what code cannot: that every promise and every covered item is true, every testimonial is real and consented, the stated close time is one you keep on most deals, and the thank-you page says who calls and how soon.

### Planning a new page
Given a topic, `landing_brief` lays out the sections in order: a hero (the headline, the line under it, the form beside it and one proof line under the button), how it works in three steps, what we cover, the honest comparison, proof, the questions, a final call to action with click-to-call, and the footer. It drafts three headlines and the form: property address first (required, with autocomplete), first name and phone (required, the consent words beside the phone), email (optional), a "Get my offer" button, hidden attribution fields, and a thank-you naming who calls and how soon. A fact the profile does not hold stays a placeholder. Before it ships: every placeholder replaced, counsel has read the consent words, the form posts to the inbound hook, PageSpeed on mobile reads 50 or more with a good largest paint, and the live page scores 85 or more.

Ask in Slack: "Nova, check our seller page at https://www.example.com/sell" (`landing_brief`). By hand: `python src/inbound_team.py audit --site <url> --max-pages 1`, then score the page with the table above.
