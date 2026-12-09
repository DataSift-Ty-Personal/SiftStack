---
name: local-seo-engine
description: >
  Local SEO checks for a company that buys houses, run from its own business profile. Crawls the site for what local search reads (titles, one H1, click-to-call, the same phone on every page, structured data, consent words near the form), builds LocalBusiness JSON-LD for a service area business, compares every directory listing's name, address and phone with the real ones, finds citations through Google, measures reviews and drafts safe replies, catches city pages that are the same page with the town swapped, checks whether AI answers name the business, holds Business Profile posts to Google's rules, and finds honest link prospects with outreach drafts. Nothing posts, replies or sends, and paid searches need --commit. Trigger for: local SEO audit, Google Business Profile check, citation audit, NAP consistency, schema markup, review replies, location pages, doorway pages, AI search visibility, link building, backlinks, why am I not in the map pack.
---

# Local SEO engine

The checks a local home buying company needs to show up when a homeowner in its
area searches "we buy houses", "sell my house fast" or asks an AI assistant who
buys houses for cash. One business profile drives all of them.

It reads and drafts. It never posts to a Business Profile, never replies to a
review, never edits a listing and never sends a message or an email. The site
audit reads your own public pages. Four steps cost money (SerpApi searches);
each prints what it would spend and stops unless you add `--commit`.

Use it when someone says "audit my local SEO", "why am I not in the map pack",
"are my listings consistent", "write my schema markup", "draft replies to my
reviews", "are my city pages doorway pages", "does ChatGPT know about us",
"tune up this page", "which pages have no links to them", or "two of my pages
show for the same search".

Map pack rank tracking across the service area is its sibling skill,
`local-rank-grid`.

## What you need

- Python 3.10 or newer with `requests` (`pip install requests`).
- A business profile: copy `data/example_profile.json` to your own file and
  fill in your business. The checks read `business` (name, site, phone,
  address, `service_area_business`, place_id, review_link), `service_area`
  (state, counties, cities, neighborhoods), `competitors` and `voice`
  (sender_first_name). `data/example_profile.json` is the invented "Example
  Home Buyers"; `--example` runs on it.
- `SERPAPI_KEY` only for the paid steps: the citation check, `reviews --fetch`,
  Google AI Mode answers and `links prospects`. About $0.01 a search (set
  `SERPAPI_USD` to your plan's price). serpapi.com.
- For link emails, in the profile: `links.sender_name` (the real person who
  signs), `business.postal_address` (CAN-SPAM) and `links.assets` (your
  published guides: url, title, kind, topics, avatar).
- `OPENROUTER_API_KEY`, optional: a second answer engine for the AI answer
  check (a model with web search; slug from `--model` or `INBOUND_AIVIS_MODEL`,
  default `openai/gpt-6.1-terra:online`).

Keys come from environment variables, or from a `.env` in the folder you run
from (a value the shell already has wins; values are never printed).

Replace `SKILL_DIR` below with this skill's folder. In Claude Code and Cowork
Claude resolves it; on a terminal it is wherever the skill is installed (for
example `~/.claude/skills/local-seo-engine`). Pass `--out` with a folder in the
person's working directory so results land where they can find them. Without
it, results go to `~/SiftStack/inbound/local_seo` and SerpApi answers are
cached in `~/SiftStack/cache/serpapi` (`INBOUND_OUT` and `INBOUND_CACHE` move
them), never inside the skill's own folder, which an update replaces.

## Run it

```bash
# What the profile and keys allow. Free.
python SKILL_DIR/scripts/local_seo.py doctor --profile me.json

# Crawl the site (free, robots.txt obeyed, one request every 0.6 seconds), or check saved pages offline.
python SKILL_DIR/scripts/local_seo.py audit --profile me.json --out local-seo
python SKILL_DIR/scripts/local_seo.py audit --profile me.json --file saved_home.html

# LocalBusiness JSON-LD for the site, or check what a page carries now.
python SKILL_DIR/scripts/local_seo.py schema --profile me.json --save schema.html
python SKILL_DIR/scripts/local_seo.py schema --profile me.json --check https://www.example.com/

# The canonical name, address and phone, and every listing compared with it.
python SKILL_DIR/scripts/local_seo.py nap --profile me.json --listings listings.csv

# Directory listings found through Google: quote first, then --commit (about 15 searches).
python SKILL_DIR/scripts/local_seo.py citations --profile me.json
python SKILL_DIR/scripts/local_seo.py citations --profile me.json --commit --out local-seo

# Reviews: stats from an export, safe reply drafts, and the rules.
python SKILL_DIR/scripts/local_seo.py reviews --profile me.json --file reviews.csv
python SKILL_DIR/scripts/local_seo.py reviews --profile me.json --fetch --pages 2 --commit
python SKILL_DIR/scripts/local_seo.py reviews --profile me.json --check-reply "Thank you, Pat."
python SKILL_DIR/scripts/local_seo.py reviews --profile me.json --request-text

# City or neighborhood pages: the same page with the town swapped is a doorway.
python SKILL_DIR/scripts/local_seo.py pages --profile me.json --files knoxville.html maryville.html

# Is the business named when a homeowner asks an AI assistant? Quote first, then --commit.
python SKILL_DIR/scripts/local_seo.py aivis --profile me.json --engines ai_mode,model
python SKILL_DIR/scripts/local_seo.py aivis --profile me.json --engines ai_mode --commit

# Business Profile post, description, name, review reply or testimonial copy against the rules.
python SKILL_DIR/scripts/local_seo.py check --profile me.json --channel gbp_post --text "How a cash offer is worked out"

# Link building: the searches (free), the prospects (quote, then --commit), the drafts (nothing is sent).
python SKILL_DIR/scripts/local_seo.py links queries --profile me.json
python SKILL_DIR/scripts/local_seo.py links prospects --profile me.json --commit --out local-seo
python SKILL_DIR/scripts/local_seo.py links drafts --profile me.json --prospects local-seo/link_prospects_<stamp>.json
python SKILL_DIR/scripts/local_seo.py links check --profile me.json --file my_email.txt --page their_page.html

# One page against the rules for its type and its main keyword: the fixes in order, the exact text, a change. Free.
python SKILL_DIR/scripts/local_seo.py tuneup https://www.example.com/sell-my-house --profile me.json --out local-seo
python SKILL_DIR/scripts/local_seo.py tuneup /sell-my-house --profile me.json --keyword "sell my house fast knoxville"

# The pages nothing links to, and the links worth adding with the real sentence and the exact words. Free.
python SKILL_DIR/scripts/local_seo.py internal-links --profile me.json --out local-seo

# Searches two of your pages split, each turned into a decision (needs a query-and-page export). Free.
python SKILL_DIR/scripts/local_seo.py cannibal --profile me.json --csv query_and_page.csv --crawl local-seo/site_audit_<stamp>.json
```

Every command takes `--profile`, `--example` and `--out` after its name.
`--help` on any command lists the rest. `nap`, `pages`, `check`, `schema
--check` and the review checks exit 1 when they find something to fix, and
`tuneup` exits 1 when the page has a fix to make first, so they can gate a
script.

## What each check looks for

- **audit:** per page, status, title length, meta description, one H1,
  noindex, a mobile viewport, image alt text, structured data that parses, a
  click-to-call link, a printed phone that is not the business phone, and a
  lead form with no consent words near it. Site wide: robots.txt, sitemap.xml,
  HTTPS, duplicate titles and descriptions, broken pages, no structured data
  anywhere, and the doorway check on pages whose URL names a place you serve.
- **schema:** a `LocalBusiness` node with `areaServed` for your cities and
  counties. A service area business shows no street address in markup, only
  the city it is based in. No `aggregateRating` on your own markup. `--check`
  flags a wrong phone, a street address on a hidden-address business, relative
  URLs and self-serving ratings.
- **nap:** listings match by the strongest key (place id, phone, website),
  then the name. A name alone is weak and is reported as such.
- **citations:** one Google search per directory (`site:` plus the name) and
  one for pages printing your phone under another name (an old name or a
  duplicate listing). "Not found" means the search could not see it; check by
  hand before creating a listing. A listing under a near name ("Sample Buyers"
  for "Sample Home Buyers") counts as yours only when it shows your phone,
  your site or one of your towns; otherwise it is named as likely another
  business. Phone lookup pages, which print every number they find, are
  counted and set aside.
- **reviews:** count, average, recent pace, reply share, low reviews with no
  reply, a gap against the map pack's leaders (`--competitors` takes a JSON
  list or a saved rank grid scan), and a safe reply draft for each unreplied
  review.
- **pages:** shingle overlap after every place name and number is masked,
  thin pages (under 300 words), and pages with fewer than five local facts of
  their own.
- **aivis:** four or five seller prompts that name only places, asked of
  Google AI Mode (once each) and a web-searching model (`--runs` times each,
  because answers vary run to run). Reports how often the business is named,
  who is named instead, and which sites the answers cite: those are your next
  citation targets.
- **links:** Google searches (about 28, `--max-searches` caps them) for local
  reporters, resource pages on estates, probate, moving and seniors, referral
  partners (estate attorneys, estate sale companies, senior move managers,
  title companies, property managers), buyers lists, pages that print your
  name without a link, and local podcasts. Each page is read once; sites that
  sell posts, link farms, spam topics, directories and competitors' own sites
  are left out; the rest are scored 0 to 100 with one person per site, taken
  only from an address the site prints. Each is matched to a live page you can
  offer (the profile's `links.assets`, or `--assets`), or says which page would
  unlock it. Associations and sponsorships cost money: they are listed for you
  to price, never emailed. `drafts` writes one short, personal email per
  prospect and checks it; `check` holds your own email to the same rules.
- **tuneup:** first works out the page's type (home, service, city or area,
  seller situation, post, about, contact) and says the evidence, then its main
  keyword (yours with `--keyword`, else your top Search Console search for it
  from `--gsc-csv`, else its H1) and says where it came from. Then the rules
  for that type: one title of 60 characters or fewer with the keyword in its
  first half, a description of 70 to 160 characters, one H1 holding the
  keyword, at least one link in from another page's copy, a post's links out,
  question headings and a table on a comparison topic, enough local substance
  that a page does not read as another city's page with the name swapped, the
  business phone and a tap-to-call link, markup that matches the visible page
  (no hidden FAQ, no self-awarded stars), and "near me" never as the target.
  Each finding has the exact current text, a suggested change (a title or
  description built only from the page's own words) and how to tell it is done.
- **internal-links:** reads each page's links from its own copy (the menu,
  header, footer and links on nearly every page are left out), lists the
  orphans (a money page or post nothing links to), and plans new links: at most
  3 on one page and 8 to one page, each on 2 to 6 words copied exactly from a
  real sentence, never in a paragraph's first words. A person places each one.
- **cannibal:** for each search two or three of your pages split (a page counts
  at 3 impressions, a search at 15), one decision: leave both (two results on
  page one, or a search for your own name), merge two pages on one topic, pick
  one page and link to it from the other, or make them different. A sure
  decision says what to do; an unsure one names the numbers for a person to
  decide. Search Console's plain Queries.csv cannot show a split: export query
  and page together (the API, Looker Studio or a Sheets add-on).

Method and the rules behind each check: `references/business-profile.md`,
`references/reviews.md`, `references/site-and-citations.md`,
`references/ai-answers.md`, `references/link-building.md`.

## Guardrails

- **Nothing public without a person.** Every post, reply, listing edit and
  review request is a draft for a person to read and send.
- **Business Profile posts:** no phone number, link, email or social handle in
  the post text (use the call and website buttons), no price, no promise to
  stop or delay a foreclosure, nothing that identifies a seller.
- **The profile itself:** the real name with nothing added (no city, no "We
  Buy Houses"), true categories, real hours when a person answers, and one
  change at a time.
- **Reviews:** ask every seller who closed, with the same words, with no
  incentive, no screening first, no stars asked for and no request to mention a
  staff member or keyword. Replies use the reviewer's first name only and never
  confirm anything private about the seller: not the price, the street, a
  death, a divorce, a foreclosure or a debt.
- **Fair housing:** never describe who you buy from or a neighborhood by who
  lives there.
- **Forms:** consent to calls and texts is its own optional checkbox beside the
  phone field, naming your business. Counsel reviews the wording.
- **No scraping Google.** Search results come through SerpApi's API; the
  crawler reads only your own site and obeys robots.txt.
- **Links are earned, never bought.** Offer one real, live page that helps the
  other site's readers. Never money, a product, a service or a swap for a link,
  never "dofollow", never a chosen anchor text, never a guest post for a link
  (Google's spam policies). Every email is signed by a real person with the
  business, site, phone and a postal address, and carries a way to opt out
  that you honor for good (the CAN-SPAM Act covers business email too). Send
  from inboxes kept apart from any homeowner campaign, text only, one
  follow-up.

## When something looks wrong

- **"no business profile".** Pass `--profile` (or set `INBOUND_PROFILE` to the
  file), or `--example` to try the invented business.
- **Every citation reads "not found".** Check the business name in the profile
  is exactly the public name, then look for the listing by hand: some
  directories hide listings from Google.
- **The audit stops at a few pages.** robots.txt may block the crawler, or the
  site may load its pages with script. Raise `--max-pages`, or check saved
  pages with `audit --file`.
- **AI answers never name you.** Normal at first. Work the cited sources the
  report lists, then measure again monthly; one run is noise.
- **401 or "invalid key" from SerpApi.** `SERPAPI_KEY` is wrong or not exported
  in this shell.
- **Most link prospects "wait for a page to offer".** Normal before you have
  published guides. Each one names the page that would unlock it; write that
  page, add it to `links.assets`, and run `links prospects` again (cached
  searches cost nothing).
- **cannibal says "no page column".** The file is Search Console's plain
  Queries.csv. Export the query and page dimensions together instead.
- **tuneup calls a page the wrong type.** The evidence line says what it went
  on (the address, the H1, the markup). If those would mislead a visitor too,
  fix them on the page; if not, read the findings knowing the type is wrong.
  The main keyword is separate: `--keyword` sets it whatever the type.

## More

The same engine runs SiftStack's inbound team in Slack. Full guides:
https://github.com/DataSift-Ty-Personal/SiftStack/blob/main/docs/inbound-team.md
and the local SEO playbook,
https://github.com/DataSift-Ty-Personal/SiftStack/blob/main/docs/inbound/local-seo-playbook.md
The page tune-up, internal links and split searches, rule by rule:
https://github.com/DataSift-Ty-Personal/SiftStack/blob/main/docs/inbound/page-tuneup.md
