# The map gap

"Who is above me on the map, and what do they have that I don't?" Scout answers it on an ask in Slack and once a month on its own: the three businesses ahead of you on Google Maps for your money searches, compared with you on about thirty checks, an action plan that copies only what all three do, a four-tab dashboard, and, a month later, what moved. Setup is in [docs/inbound-team.md](../inbound-team.md); the rest of local search is in the [local SEO playbook](local-seo-playbook.md).

- **Copy only what all three do.** One rival doing something is noise; two of three is "worth a look", never a must.
- **A difference is not a cause.** Nobody outside Google knows how Maps ranks. The plan says "all three have it, you don't", never "this is why they rank", and never promises a position.
- **Nothing changes on its own.** The map gap writes nothing to your listing, your site or DataSift. Its steps go on the team's board for a person to do.
- **Google's rules hold.** A rival breaking them (a city or a sales phrase added to its name, a category Google does not have) goes under "Don't copy", with the reason.

Ask in Slack: "Scout, who's above me on the map?" (the `map_gap` workflow). Three optional inputs:

| Input | What it does |
|---|---|
| `keyword` | One search instead of your three money searches, for example "sell my house fast" |
| `rivals` | Up to three names or websites, comma separated, to compare with instead of the three above you |
| `refresh` | `yes` searches again; otherwise an answer from the last 12 hours is reused and costs nothing |

## Who is compared

The searches are your three money searches (the keyword map's top local buying searches, else `keywords.core` in the profile), each made from your pin (`business.lat` and `lng`, else `service_area.center`) at zoom 13, reading the first 20 places.

- **The three above you:** the businesses ranked ahead of you in the most searches; a tie goes to the better average place (a search where one does not show counts as 21). When you are in the top three, they are the other top places.
- **Blueprint mode:** when your own listing is not in the first 20 for any search, the three are the top three by average place, and every check shows "what you need" (what all three have) or "you meet it". Nothing is called a gap or a strength, because there is no ranking of yours to compare.
- **Named mode:** the `rivals` input takes their places in the order given, matched to the map by website, then by name. One the map never showed stays in the comparison with every map value empty ("not found on the map for these searches"); every check it touches reads "partly checked".
- **Left out:** directories and portals (Zillow, Realtor.com, Redfin, Trulia, Yelp, Facebook, BBB, Angi, HomeAdvisor, Thumbtack, Nextdoor, Yellow Pages). The dashboard lists any that showed.
- **One business across searches** is matched by place id, then Google's listing id, then name and phone.
- **Nearby places:** up to five places in the stage block's `nearby` list or the profile's `service_area.places` (each `{"name", "lat", "lng"}`), one search each for the main keyword, shown on the Map tab beside last month's result. With none set, four points around your pin stand in, but only when they fit under the run's search cap (on the free path the three searches and their lookups take most of it, so they are skipped there and the Map tab says so). No place is ever looked up with a geocoding service.

## The checks

Each business gets one value per check, or "no data" with the reason and what would measure it.

| Group | Check | Kind | Bucket | Priority | How to check by hand |
|---|---|---|---|---|---|
| Profile | Main category | category | Fix this week | 1 | Open the listing on Google Maps: the category is the line under the name. |
| Profile | Extra categories | number | Fix this week | 2 | Google shows only some on the listing; the Business Profile API or DataForSEO reads them all. |
| Profile | Star rating | number | Takes time | 3 | The stars beside the name on Google Maps. |
| Profile | Total reviews | number | Takes time | 4 | The count beside the stars on Google Maps. |
| Profile | Reviews in the last 90 days | number | Takes time | 3 | Sort the reviews by newest and count the ones under three months old. |
| Profile | Newest reviews with an owner reply | number | Fix this week | 5 | Sort the reviews by newest and count the ones with a response from the owner. |
| Profile | Reviews talk about selling a house | yes or no | Takes time | 2 | Read the newest reviews: do sellers mention the sale, the offer, closing or repairs? |
| Profile | Photos on the listing | number | Fix this week | 4 | Open Photos on the listing; the All tab shows the count. |
| Profile | Description says what they do or where | yes or no | Fix this week | 6 | Read the From the business text on the listing. |
| Profile | Hours listed | yes or no | Fix this week | 7 | Hours show under the address on the listing. |
| Profile | Listing claimed by its owner | yes or no | Fix this week | 1 | An unclaimed listing shows Own this business? under its details. |
| Profile | Website on the listing | yes or no | Fix this week | 3 | A Website button shows on the listing. |
| Profile | Miles from where the searches were made | number, lower is better | Can't change | 9 | Measure from your pin to theirs on Google Maps. |
| Profile | Name carries a place or a sales phrase | yes or no | Don't copy | 9 | Read the name on the listing. |
| Website | Home page title has a seller phrase and a place | yes or no | Fix this week | 2 | Open the home page: the title is the text on the browser tab. |
| Website | LocalBusiness structured data on the site | yes or no | Fix this week | 3 | Paste the home page into Google's Rich Results Test. |
| Website | Main heading says what they do | yes or no | Fix this week | 4 | The biggest heading on the home page. |
| Website | Site shows the listing's phone | yes or no | Fix this week | 3 | Compare the phone on the home page with the one on the listing. |
| Website | Seller situation pages | number | Takes time | 5 | Count pages for inherited houses, rentals, repairs, moving, divorce or foreclosure. |
| Website | Pages for places they serve | number | Takes time | 6 | Count pages named for a town, county or neighborhood. |
| Website | Tap-to-call phone link | yes or no | Fix this week | 5 | On a phone, tap the number on the home page. |
| Website | Mobile speed score (0 to 100) | number | Fix this week | 6 | Run the home page through PageSpeed Insights, mobile. |
| Website | Place in the plain search results | number, lower is better | Takes time | 7 | Search the main keyword and the city in a private window and count the plain results. |
| Off-site | Websites linking to them | number | Takes time | 3 | A backlink tool's count of linking sites. |
| Off-site | Searches for their name a month | number | Takes time | 8 | Google Ads Keyword Planner, set to the county. |
| Off-site | Listed on each of three directories | yes or no | Fix this week | 4 | Search site: and the directory with the business name and city. |
| Social and AI | Site links to a YouTube channel | yes or no | Takes time | 8 | Look for a YouTube link in the site's header or footer. |
| Social and AI | Site links to a Facebook page | yes or no | Fix this week | 9 | Look for a Facebook link in the site's header or footer. |
| Social and AI | Named in an AI answer to a seller's question | yes or no | Takes time | 4 | Ask Google's AI Mode who buys houses for cash in the city. |

The three directories are the ones the rivals' own sites link to most, from Yelp, BBB, Facebook, Nextdoor, Angi and Yellow Pages. Business Profile posts are left out on purpose: no source we have can read them for a rival, and a check that is "partly checked" every month is noise.

Where each value comes from: the listing from DataForSEO's business lookup when it is connected, else SerpApi's public listing lookup, else the map row (yours from the Business Profile API when it is connected); reviews from one SerpApi read each, newest first (a value with a + is a floor: every review read was that new); websites from our own polite crawl, up to 12 pages each, plus a mobile speed test; links, name searches and directories from DataForSEO only; the plain results from one search for the main keyword and your city; AI answers from two seller questions asked to a web-searching model and the first asked to Google's AI Mode, never your business name.

## The gap rule

| Kind | Verdict | When |
|---|---|---|
| yes or no | Gap | All three have it and you don't |
| yes or no | Worth a look | Exactly two have it and you don't (shown, never counted) |
| yes or no | Strength | You have it and none of them do |
| number | Gap | You are more than 5% below their lowest (above their worst when lower is better) |
| number | Level | Within 5% of that line |
| number | Strength | You beat all three by more than 5% |
| number | Between | Inside their range |
| any | Partly checked | A rival's value could not be read (never counted) |
| any | No data | Your value could not be read; the note says what would measure it |
| any | Don't copy | A rival breaks Google's rules, or shares a category Google lacks or that carries a legal risk |
| any | Can't change | Distance from the searches; shown so the picture is whole |

## The action plan

One action per gap, from the check's own wording, with the real numbers: "Their lowest is 121 reviews. You have 34. Ask every seller you close with for a review: ask every seller, not only happy ones, and never offer anything in return." Each carries a done-when ("121 or more reviews") and the number to watch (total reviews, today 34).

Actions sit in four buckets: **Fix this week**, **Takes time**, **Don't copy** and **Can't change**, ranked 1 to 9 in each by the check's priority, then by the size of the difference; the rest wait under "After these". The plan never edits your address, adds words to your name, buys links or reviews, or names a category Google does not have. A main category is suggested only when all three use one Google really has and it is true for your business; change one thing at a time, then watch the map for 4 weeks.

## The dashboard and files

Each run writes `map_gap.html` (one page that works offline, with no outside script, font or map tile), `checks.csv`, `actions.csv` and `map_gap.json` (the whole run). The four tabs work without JavaScript and all four print:

- **Overview:** the verdict line, your place per search now and last run, counts of gaps, strengths and "worth a look", the first three things to do, what moved since the last run, and what could not be measured.
- **Compare:** every check by group, you beside the three, with the verdict; on a phone each check becomes a card.
- **Action plan:** the four buckets, each action with its done-when and the number to watch.
- **Map:** your pin at the center, the three at their real distance and direction, rings at 1, 3 and 5 miles, the nearby places colored by your place there, and the last rank grid for the main search when one was scanned.

## What moved

Each run is kept in the inbound history (source `map_gap`). The next one says who joined or left the top three, your place per search, each check whose verdict or your value changed, and each step now done ("Done: you have 125 total reviews, their lowest was 121."). A run of the monthly stage names the day its own schedule runs it next ("Next check Jan 4."); an ask or the skill is on no schedule, so it suggests a month on instead ("Check again around Jan 6 to see what moved."). Other team members read the newest rivals with `inbound.mapgap.latest_rivals()`.

## The monthly stage

`inbound_map_gap` runs on the first Monday of the month at 09:40 and starts in plan mode, where it spends nothing and says which searches and dollars a run would spend and when the last one was. Live, it posts the verdict, what moved and the first three steps as the team's work.

| Setting | Default | What it does |
|---|---|---|
| `keywords` | the keyword map's money searches | Up to 5 searches to compare on |
| `max_usd` | 0.50 | The most DataForSEO one run may spend |
| `max_searches` | 16 | The most SerpApi searches one run may make |
| `directories` | true | Check the three directories (DataForSEO) |
| `ai_check` | true | Ask the seller questions to an AI model and Google's AI Mode |
| `nearby` | true | Search from nearby places (true, false or a list of up to 5 places with a name, lat and lng) |

## What a run costs

| Source | With DataForSEO | Without DataForSEO |
|---|---|---|
| Map searches | 3 at your pin plus 4 nearby, $0.014 | 3 SerpApi searches (nearby skipped under the cap of 16) |
| Listing lookups | 4, $0.022 (3 with the Business Profile API) | 4 SerpApi searches (3 with the API) |
| Websites linking to them | 4, $0.096 | no data |
| Searches for their names | 1, $0.09 | no data |
| Directories | 12 searches, $0.024 | no data |
| Plain results | 1, $0.002 | 1 SerpApi search |
| Mobile speed | 4 Lighthouse tests, $0.02 | PageSpeed Insights, free |
| Reviews | 4 SerpApi reads | 4 SerpApi reads |
| AI answers | 1 AI Mode search and 2 model answers (about $0.04) | the same |
| In all | about $0.27 of DataForSEO, 5 SerpApi searches and $0.04 of model: about $0.36 | 13 SerpApi searches and $0.04 of model: about $0.17 |

A run pays only on a live box or with `INBOUND_SPEND_WHEN_DRY=1`; otherwise it answers from saved answers and says what a full run would search and cost. Every search goes through the team's day caps.

## Running it yourself

The local rank grid skill carries the same engine:

```
python scripts/rank_grid.py rivals --profile data/my_profile.json --keyword "we buy houses" --out out/
python scripts/rank_grid.py rivals --profile data/my_profile.json --rivals "A Buyer, b-buyer.example" --out out/ --commit
```

It reads `SERPAPI_KEY` and, when present, `DATAFORSEO_LOGIN` and `DATAFORSEO_PASSWORD`; without `--commit` it prints what a run would search and cost and stops. `--max-usd` caps DataForSEO for the run (default 0.50). Each run lands in `out/map_gap/<date>/`, and the next one compares with the last.

## Limits

- Maps results move with the searcher's spot, device and history; one spot per search is a snapshot, not the whole map. The rank grid covers the area.
- SerpApi does not give photo counts, and a public listing does not always show its description; those read "no data" until DataForSEO or the Business Profile API is connected.
- A crawl reads up to 12 pages a site; counts of situation and place pages are floors on a bigger site without a sitemap.
- Review counts in the last 90 days come from one page of the newest reviews, so a busy rival reads as "8+".
- A listing that was read and shows no stars and no review count has no reviews: it reads 0 reviews and "no reviews yet" for the rating, never "no data".
