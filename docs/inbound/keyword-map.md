# The keyword map: which seller pages to build

For an operator deciding what pages and posts a local home buying site needs. Scout (local SEO) builds the map in
Slack; the same engine runs from the `seller-content-engine` skill on any computer. The map decides which pages get
built, and the SEO plan, the content calendar, the map gap and the rank grid all read it. It never builds or
publishes a page: it says which page is worth a person's time and why.

## The idea in one paragraph

Every search a seller in your area might type is listed once, with how many people make it in your county (or "no
data" when nothing measured it), what the searcher wants, the kind of page that answers it, the seller situation it
belongs to, and the page on your site that already answers it, if any. Searches that one page should answer are
grouped, and each group gets one main keyword. A missing page is recommended only when it passes four tests, so the
map never tells you to build thirty near-copies of the same page.

## Ask for it

- **In Slack:** "Scout, build the keyword map" (`keyword_map`). Say `refresh` to build it again on a day it was
  already built, and `max_serp_checks: 15` to allow more results checks (default 10, at most 25).
- **From the skill:** `python content_engine.py keywords --profile me.json --quote` says what a run would cost and
  spends nothing; drop `--quote` to build it. `--max-usd` caps DataForSEO for the run (default $1.00),
  `--gsc-csv Queries.csv` adds a Search Console export, `--site` reads a site other than `business.site`.

The answer is at most 12 lines: how many searches and pages, the top missing pages by priority, any conflicts for
the Search Console cleanup, what had no data and what would measure it, and the cost. Two files come with it:
`keyword_map.csv` (one row a search) and `keyword_map.md` (what to do first, then the pages, then every search).

Every action the map recommends carries its numbers, when it is done, and the number to watch with today's
value: "Build the area page for 'we buy houses maryville' (140 searches a month, county; priority 112). Done when:
the page is live with 'we buy houses maryville' in its title and main heading. Watch: Search Console impressions
for it, today none." A weak page's number to watch is its position today; a conflict's is how many pages compete
for the search. Run the map again in 30 days to see what moved.

## What each row holds

| Column | What it means |
| --- | --- |
| `keyword` | The search, in lower case |
| `main` | yes when this search is its page's main keyword; the rest of the group supports it |
| `page_type` | `service` (your home page), `area` (one city or county), `situation` (one kind of seller), `post` (a question) |
| `cluster` | The seller situation it belongs to (inherited, repairs, landlord, vacant, moving, coowned, deadline), else `general` |
| `intent` | `local`, `situation`, `question`, `navigational` (your own name) or `unknown` |
| `volume` | Monthly searches, or `no data`. Never 0 for a search nobody measured |
| `volume_scope` | Where the number comes from: `county`, `city`, `country` (a national idea), `gsc` (Search Console impressions) |
| `difficulty` | How hard the search is to rank for (0 to 100, national), or `no data` |
| `priority` | Volume, times the intent's value, times the room to rank; `no data` when either part is missing |
| `status` | `have`, `weak`, `missing`, `conflict` or `skip` (below) |
| `target_url` | The page that answers it now |
| `why` | The reason for the status, in plain words |
| `sources` | Where the search came from (seed, autocomplete, People Also Ask, Search Console, Labs) |

## Where the searches come from

1. **Seeds:** the core seller phrases ("we buy houses", "sell my house fast") and each seller situation's own
   searches, with and without your places, plus your profile's keywords.
2. **Search Console**, when it is connected: the searches your site already shows up for.
3. **Autocomplete** for each situation's head search, and the **People Also Ask** questions and related searches
   from one results page per head search.
4. **With DataForSEO:** keyword ideas and related keywords (national, labelled `country`). An idea naming words or
   places your business never uses is left out.

Searches for realtors, rentals, jobs, buying a house, or another company's name are dropped before anything else.

## Volume, and why "no data" is not zero

The number is read once for the whole list at your first county, then once at your main city for whatever the
county left blank (DataForSEO's search volume). Without DataForSEO, Google Ads Keyword Planner gives the number when
it is connected, then Search Console impressions. When none of them knows a search, the map says `no data` and
names what would measure it, usually "connect DataForSEO". A blank is honest; a zero would claim nobody searches
for it. Rows without a number sort after the numbered ones and never count as zero in a priority.

## Intent and page type

Read by rules, never by a model:

- A place plus a core seller phrase ("we buy houses maryville") is **local** and belongs on an **area** page. Your
  home city's searches belong to your home page, never an area page of their own.
- A seller situation ("sell inherited house knox county") is a **situation** page.
- A question ("how long does it take to sell a house with tenants") is a **post**. Its variants are one post's
  questions, never a page each.
- Your business's own name is **navigational**.
- A core seller phrase with no place is your **service** page, the home page.

## One main keyword per page

Inside each page group (one situation and page type, plus the place for an area page and the question for a post),
the main keyword is chosen on intent first (local beats general), then your home place, then volume. Every other
search in the group supports it: the page answers them too, in its headings and its questions, but it is built for
one. A "near me" search keeps its number so you can see the demand, and is never a page's main keyword: Google reads
"near me" from the searcher's location, not from a page that repeats it.

## The pages you already have

Your site is read (robots.txt obeyed, one host, up to `links.max_pages` pages or 60). The map starts from your
pages, not from its own wording:

- **A group goes to the page that holds its searches.** A page holds a search when its title or main heading says it
  (word for word, or in close form on an address that fits the page type). When no page says the group's top search
  but a page says another of its searches, that page answers the whole group, and the search it says becomes the
  main one unless the top search has more than twice its volume. "Sell an Inherited House in Knoxville" answers the
  inherited-house group even when "sell estate house knoxville" has the most searches.
- **Word for word means the same words in the same order**, with only small words (a, the, in, your) between them:
  "Sell an Inherited House in Knoxville, TN" says "sell inherited house knoxville". House, home and property count as
  one word in the close form.
- **A seller's search goes to a page, a question to a post.** When a situation page and a how-to post both hold a
  search, the page takes the seller's search and the post keeps the how-to question, and the two are no conflict.
- **A search another page says word for word moves to it.** "Sell house as is knoxville" belongs to your as-is page
  rather than the home page that holds the other service searches.

Search Console adds the pages that already earn impressions for a search; a page it shows ranking for a service
search wins over the home page that holds it only by default.

- **have:** one page answers it, at position 10 or better (or with no position data).
- **weak:** a page exists but ranks past 10, or its title lacks the search. Improve that page; do not build another.
- **missing:** no page answers it.
- **conflict:** two or more pages answer the same main keyword. The Search Console cleanup picks one and points the
  other to it.
- **skip:** a page is not worth building, and `why` says which test it failed.

## The four tests for a new page

A missing page is recommended only when all four hold:

1. **Demand:** 10 or more searches a month at your county or city, or Search Console impressions.
2. **Dedicated results:** one results check shows at least 3 of the top 10 results are pages about this topic. When
   the results are directories (Yelp, the BBB, Angi and the like), the map says to list the business there instead.
3. **You offer it:** its seller situation is one your profile serves (the profile's `avatars` list, when you set
   one), or it is a core seller phrase. Searches about land, lots, mobile homes, commercial or apartment buildings
   are skipped unless your service description says you buy them.
4. **At least half different:** the page drafted from the template is compared with your existing pages, earlier
   drafts and the other pages in this map, with place names masked. A page sharing half or more of its five-word
   runs with another is a doorway: "too close to the Maryville page".

A test that could not run (no results check left, no volume) leaves the page "partly checked, not yet: ..." with
the test named, never counted as a pass or a fail. An area page needs local facts of its own, so the map recommends
one new area page at a time until you add them.

## Priority

Priority = volume x intent value x (100 minus difficulty) / 100. Intent values: local 1.0, situation 0.9, service
0.8, question 0.5, navigational 0. Without a volume or a difficulty the priority is `no data` and is never treated
as zero. Difficulty is national and most local searches have none, so a row with a volume but no difficulty is
ordered as if it had the median difficulty of the rows that have one; its shown priority stays `no data`. Without
that, a town sharing its name with a bigger city carries that city's difficulty and goes ahead of every town without
one (a live run planned "we buy houses louisville", 10 searches a month on Louisville, Kentucky's number, ahead of
"we buy houses maryville" at 20). A row with no volume sorts after every row that has one.

## What reads the map

- **The SEO plan** (`seo_plan`): each seller situation's spokes come from its missing and weak post pages, best
  priority first, with the map's main keyword as the spoke's keyword. See
  [seo-content-playbook.md](seo-content-playbook.md).
- **The content calendar** (`content_calendar` and the Friday stage): after Search Console's near misses, the map's
  missing and weak post and situation pages pick the weeks, taking turns with the questions AI answers leave you out
  of. See [content-playbook.md](content-playbook.md).
- **The map gap and the rank grid:** the three local money searches with the most volume (your home page's), or your
  profile's core phrases while no map exists. See [map-gap.md](map-gap.md).

## What it costs

| Run | What it pays for | Cost at list prices |
| --- | --- | --- |
| With DataForSEO | two search volume tasks ($0.18), Labs ideas and related keywords (about $0.05), difficulty (about $0.02), 18 organic searches and 8 autocomplete reads (about $0.05) | about $0.30, never past `KEYWORD_MAP_MAX_USD` (default $1.00) or the team's daily DataForSEO limit |
| SerpApi only | 8 autocomplete reads, 8 People Also Ask searches, up to 10 results checks at $0.01 each | about $0.26, inside the inbound team's search limits; volume from Keyword Planner or Search Console for free, else `no data` |
| Neither | nothing | free: the seed searches with `no data` |

At 25 results checks the runs cost about $0.33 and $0.41. On a box that does not spend (a dry box), the map is
built from what is free (the seeds, Search Console, Keyword Planner, answers already cached) and the answer says
what a paid run would search and cost. It pays on a live box, on a free box when a live stage queued it, or with
`INBOUND_SPEND_WHEN_DRY=1`. A map built today is reused unless you say `refresh`, so asking twice does not pay twice.

## The hard lines

- **No number is made up.** Missing data reads `no data`, with what would measure it.
- **One main keyword per page, and never "near me".**
- **No page without the four tests.** A near-copy of an existing page is refused, the same doorway line the page
  drafts and the weekly site audit draw.
- **Nothing is built or published by the map.** A person writes, reads and publishes every page.
