# Page tune-up, internal links and split searches

How Scout, the local SEO employee, checks the pages of a home buying company's own website: one page against the rules for its type and its main keyword, the links between pages, the searches two pages split, Google's own view of each page, and a check of every money page and post twice a year. Setup is in [docs/inbound-team.md](../inbound-team.md); the wider method is the [local SEO playbook](local-seo-playbook.md).

- **Nothing on the site changes on its own.** Every finding is a change for a person to make in the site's editor; every link is placed by a person.
- **Free.** Plain page reads (robots.txt obeyed, one request every 0.6 seconds), Search Console and URL Inspection. No search API, no model.
- **Only the business's own site is held to its profile.** On anyone else's page the phone and service area are not checked.

## What runs where

| Where | Trigger | What it does |
|---|---|---|
| `page_tuneup` | Ask Scout in Slack with a page address, or a keyword the keyword map has a page for | One page: its type with the evidence, its main keyword with the source, the fixes in order with the exact current text, a suggested change and how to tell it is done. A markdown report and a CSV |
| `internal_links` | Ask Scout in Slack (a web address in the ask plans that site) | The site crawled, the orphan pages, and the links worth adding with the real sentence and the exact words to link. `internal_links.csv` and `orphans.csv` |
| `gsc_report` and `inbound_search_console` | Ask, or Mondays | Search Console for the period, with each search two pages split turned into a decision. `split_searches.csv` |
| `seo_audit` and `inbound_site_health` | Ask, or weekly | The site audit, plus each money page's kind and first fix and the three links to add first. `page_fixes.csv` and `internal_links.csv`; the crawl of the business's own site is kept for the checks below |
| `inbound_page_checks` | Wednesdays 09:30, plan mode | Every money page and post whose last check is six months old, oldest first, four a week. See below |
| `inbound_gbp_posts` | Weekly | A published article's own Business Profile post goes first, before the weekly topics |
| `local_seo.py tuneup`, `internal-links`, `cannibal` | A terminal, from the `local-seo-engine` skill | The same checks on a community member's own site and Search Console export |

## The page's type

Each page is one of: home, service, area (a city or neighborhood page), situation (a seller's situation, such as an inherited house or tenants), post, about, contact or other. It is read from the address, the title, the H1 and the structured data, in a fixed order, and the answer always names the one signal that decided it ("its address names a place it serves (Maryville)"). Home, service, area and situation are the money pages; posts are the other pages meant to rank. About, contact and legal pages are never judged on a keyword and never called orphans: they live in the menu by design.

## The main keyword

In this order, and the answer says which: the keyword given with the ask; the keyword map's main keyword for the page (`keyword_map`); the page's top Search Console search by clicks, then impressions; the H1; the title's lead. A "near me" search is never a page's target (it is a national total), and a search for the business's own name never counts.

The match is close form: the keyword's words in order with up to three other words between them, plurals and singulars alike, short filler words and a trailing state optional. "Sell my house fast in Knoxville" holds "sell my house fast knoxville".

## The rules

Severity is **fix first** (the page cannot rank or misleads), **fix**, or **consider**. Findings come in that order.

| Rule | Pages | Fails when |
|---|---|---|
| Loads, indexable | all meant to rank | the page answers an error; a noindex in the HTML or an X-Robots-Tag header; a canonical naming another address |
| Title | all | missing; more than one title tag; over 60 characters; the main keyword missing or starting in the second half |
| Meta description | meant to rank | missing; under 70 or over 160 characters; the keyword missing or said more than once (consider) |
| H1 | meant to rank | missing; more than one; the keyword missing |
| Links in | meant to rank, not home | no other page links to it from its own copy (the menu and footer do not count) |
| Link caps | all | over 15 links in or 8 out from the copy (consider) |
| Post shape | posts | no H2; fewer than half the H2s are seller questions (consider); fewer than 2 links out from the copy; a comparison with no table (consider); under 900 words |
| Local substance | service, area, situation | fewer than 5 local facts (numbers, places, county offices) the sibling pages do not share |
| Another city | service, area, situation | half or more of the wording matches a sibling or a rival page once place names and numbers are masked: it would read the same for a business in another city |
| Word floor | service, area, situation | under 300 words, or under the shortest rival page given, less 5% |
| Reach | money pages | no tap-to-call link; no phone, form, email or contact link at all |
| Business phone | all, own site | a printed phone that is not the business phone (fix first); another number beside it (consider) |
| Structured data | all | a block that does not read; no LocalBusiness on the home page; a markup phone that is not the business phone; rating or review markup on the business's own testimonials; FAQ markup for questions the page does not show |
| Images | all | images without alt text (consider) |
| Keyword use | meant to rank | "near me" as the main keyword; the keyword over 3% of the words (pages of 100 words or more); "near me" more than once on the page |
| Google's view | when signed in | robots.txt blocks Google; not indexed (the fix depends on why: discovered, crawled, or a duplicate); Google chose another canonical; Google's last fetch failed; rich result errors |

What could not be checked is said under **Not checked** (no crawl to count links in from, no sign-in for Google's view, a page from an older crawl).

### Suggested changes

A suggested title is built only from the title's own parts, the main keyword and the business name: the keyword first, the brand kept, cut at a word boundary to 60 characters, and offered only when the keyword survives the cut. A suggested description is built only from the description and the page's own sentences, the one holding the keyword first, 70 to 160 characters. Nothing is invented: a page with no usable sentences gets the rule instead of a rewrite.

## Internal links

The graph counts a link only when it sits in a page's own copy. Links in the menu, header, footer and sidebar are left out, and so is a link 80% or more of the pages carry (a button every page repeats), so a site where every page is "linked" from the menu still shows its orphans: the money pages and posts no copy links to.

The plan suggests links to every money page and every orphan, money pages first. Each suggestion names the source page, the sentence as written and the anchor: 2 to 6 words copied exactly from that sentence, never starting with a weak word ("the", "click", "read"), never in the paragraph's first four words, never in a short caption or a cookie or newsletter line. The words come from the keyword map's searches for the target page, said the way a paragraph says them (no town name: "sell house as is knoxville" is looked for as "sell house as is"), else its main keyword, a short H1, its title without the town, and its address ("/tired-landlord/" is "tired landlord"). An anchor keeps every word of its phrase but the small ones, and "as" and "is" are never small: "sell your house as is" links to an as-is page, plain "sell your house" does not. It must also be about the target: at least two of its real words are the target's topic and at most one is not, or it says the page's own name and nothing more ("how it works" for How It Works; never "how much work"). Each candidate is scored on how many of the target's title, H1 and keyword words the paragraph says, plus a bonus for an orphan and for a paragraph about selling that points at a money page, less a penalty for a sales-pitch anchor ("best", "cheapest").

Never a source: a listing page (a blog's front page, a category, tag, author or paged archive), whose words are other pages' cards; a paragraph that repeats any page's meta description, which the site's template fills in as a post's lead or its card and nobody edits there; and a phrase right after "not", "never" or a word like "isn't", which is a figure of speech ("That's not how it works.") rather than a mention of the page.

Caps: at most 3 new links on one page, at most 8 to one page, one link per pair of pages, new links at least 2 paragraphs apart on a page, and each further link to the same page worth 0.75 of the one before. A page that already links to the target from its copy is passed over. The caps count what is already there: a page linked from 15 or more pages' copy gets no new links, and a page that already links out to 8 or more pages from its copy gives none (one with 7 can take one more).

## Split searches as decisions

A page counts for a search at 3 impressions; a search counts at 15 impressions across its pages; the top three pages are compared. Each search gets one decision:

- **Leave both** when the two leading pages rank in the top 5 (two results on page one), or for a search for the business's own name.
- **Merge** two pages of one kind whose titles and H1s share half their words: the weaker one's unique sections move to the stronger, then it redirects. Said as sure only at 0.80 confidence, because a redirect is hard to undo.
- **Pick one and link** when one page fits the search clearly better (by its kind against the search's intent: a question, a situation, a place, a money search, the brand): the other page links to it with the search's words.
- **Make them different** when both are fair fits: retitle each around its own keyword.

At 0.70 confidence or more the decision says what to do. Below it a person decides, with the numbers (each page's share of impressions, its position and its kind). Pages a searcher would be as happy on (0.60 or more) are marked as splitting.

Search Console's own Performance export keeps queries and pages in separate files and cannot show a split. Export the query and page dimensions together (the API, Looker Studio or a Sheets add-on) for `local_seo.py cannibal`.

## Google's view of a page

URL Inspection reads, for one page: indexed or not and why, robots.txt, the last crawl, the page fetch, the canonical Google chose against the page's own, and rich result issues. It is free (2,000 a day per property). A refused sign-in or an error comes back as a row that says so, never a stopped run. The tune-up reads it for its page; the six-month checks read it for each page they check; the weekly report leaves it out.

## The six-month page checks

`inbound_page_checks` takes the money pages and posts from the site's newest crawl (crawling again when it is more than 14 days old), and checks the ones whose last check is 182 days old or more, or never checked: never checked first, then oldest first, money pages before posts, four a run. Each page is read fresh, checked with the rules above and the links in from the crawl, its Search Console searches and URL Inspection when signed in. Each result and its date go in the inbound history (`page_check`); the failed items are posted worst first, each as the team's work. A week with nothing due posts nothing.

In plan mode it does the checks too, because every read is free and nothing is written but the team's own history and the run's file. A plan check carries a plan mark, and a live run counts only live checks, so going live checks every page again.

| Setting | Default | |
|---|---|---|
| `per_run` | 4 | pages checked a run (1 to 25) |
| `days` | 182 | how old a check gets before the page is due again (30 to 730) |
| `inspect` | true | read URL Inspection when signed in |
| `max_pages` | 60 | the crawl's limit when it crawls again |
| `crawl_days` | 14 | how old the kept crawl may be before it crawls again |
| `delay_s` | 0.6 | seconds between page reads |
| `site` | the profile's | another start address |

## An article's Business Profile post

When a post is marked published, its pack leaves one Business Profile post waiting. The weekly post stage takes it first: the text is checked again against the post rules, its button opens the article tagged `utm_source=gbp&utm_medium=organic&utm_content=article`, and it is staged as a batch for a person to release. It is marked used only when a live run stages it; a plan run shows it and leaves it waiting. A post that breaks the rules is refused and said, and the weekly topics fill the slot.
