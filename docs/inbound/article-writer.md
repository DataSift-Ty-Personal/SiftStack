# The article writer

How Remy writes a full article with a model, checks it in code and stages it for a person: a blog post for the
business's own site, or a contributor article for another site that said yes to a pitch. This is the operator's
guide to the `article_writer` workflow and the weekly `inbound_article_writer` stage (`src/inbound/articles.py`,
`src/agents/workflows/article_writer.py`, `src/agents/autopilot/inbound_articles.py`).

Nothing here publishes or sends. Every article is staged as a batch a named person releases, and the release only
writes local files: it never posts to a site, never emails an editor and never runs git.

## Asking for one

In Slack, to Remy:

- `write a blog post` writes the next topic the plan holds (below).
- `write a blog post about what a title company does at closing` writes that topic, unless a post already covers it.
- `write the contributor article for blog.example.com` with the site's guidelines pasted after `Guidelines:` writes
  the article that site agreed to. The idea comes from the pitch Scout sent; add `about <the idea>` when the pitch
  was sent by hand.
- `Fact: ...` lines add facts a person stands behind (a local deadline, a fee); `Story: ...` gives the owner's real
  story. Nothing else of that kind is ever stated.

## How the blog topic is picked

First found wins, unless the ask names a topic:

1. A question AI answers leave the business out of (the content gaps the AI answer check hands on).
2. A keyword map row for a post (`page_type` post) whose status is `missing` or `weak`, highest priority first.
3. The SEO plan's next missing spoke, then the content calendar's week.
4. A seller avatar's topic nobody has written yet.

A topic an existing post already covers is passed over, with the post to improve named instead; an asked topic is
refused the same way. "Covers" means most of the topic's own words (three quarters of them, and at least two) are
in a post's title or address, and at least half of the post's own words are in the topic, so a narrower post
("who buys a house two owners want to sell as is") never covers a broader topic ("who buys houses as is").
Question words (who, what, why) count for nothing.

The posts read are the site's own (the SEO stages' kept crawl, else a fresh crawl, plus every post URL in the
sitemap that robots.txt names, sitemap indexes included), the post record (drafts and published) and every earlier
article draft.

After writing, the article itself is held against all of those: a draft that is not at least 50% different from
any of them (five-word shingles, places and numbers masked) is refused, naming the post it reads like. Improve
that post instead of publishing a second one on the same search.

## Research before writing

Research is paid, so it runs only on a live box, on a free box where a live stage queued the work, or with
`INBOUND_SPEND_WHEN_DRY=1`. Without it the article is written from the keyword map, the business brief and the
seller avatar notes alone, and the answer says what was not researched.

With it, inside the article's own cap (`INBOUND_ARTICLE_MAX_USD`, default $0.50 for research and model together;
research may take $0.05 of it) and the inbound team's day caps:

| Step | Through | About |
|---|---|---|
| The main search's results page and its People Also Ask questions (2 expansions) | DataForSEO, the location set to the home city | $0.003 |
| The top three pages' own addresses, when Google hides them (below) | One SerpApi search | $0.01 |
| The top three pages' headings (headings only, never their words) | A plain read, robots.txt obeyed | free |
| One or two government, court or school pages a local fact may come from | A plain read; one more search for `<topic> <state> site:gov` when the results hold none | free to $0.01 |

Google now hides most result addresses behind its own redirect links. DataForSEO then knows only the site, not the
page, and marks the result `url_exact: false`. Such a result is never read: its address is only the site's home
page. Its title and site are still research, and when the top pages are hidden, one SerpApi search (whose results
still carry each page's own address) gives the pages to read. With no SerpApi key the pack says the top pages were
hidden and only their titles were used.

Only an authority page (a `.gov`, `.us`, `.edu` or `.mil` site, a county or court site on `.org`, or a domain the
owner lists in `blog.source_domains`) is given to the model as a source. A rival's page gives its headings and
nothing else, so the article covers the same ground in its own words.

## The writing

One model call (the model file's `inbound_articles` job, Claude Sonnet 5.5 by default, `INBOUND_ARTICLE_MODEL`
overrides it; until that job exists the drafts model writes, and the pack says so). The prompt carries the inbound
team's house rules and the business brief. The model writes the whole post:

- a title (aiming at 60 characters), a meta description and a slug (cut at a hyphen to 60 characters), each holding
  the main search; the prompt lists the main search's own words, because a long one (a content gap question) is
  where first drafts dropped one;
- an opening that answers the question and says the main search once inside the first 100 words;
- five to seven sections whose headings are questions a homeowner asks, each answered in its first sentence and
  about 180 to 250 words long;
- exactly one comparison table;
- a Frequently asked questions section;
- a short close with one first-person line that leads to the button (`Get my offer`, the avatar's landing page
  tagged with the post's slug);
- a Sources list of the pages it used.

Anything the model was not given stays a visible slot for a person: `[Story: what the owner should write here]` for
an anecdote, `[Fact needed: what to look up and where]` for a court, an office, a deadline, a law or a fee no
source page states.

## The checks, in code

| Check | Refused when |
|---|---|
| Dashes | An em or en dash, or an ellipsis character (the cleanup turns a dash into a comma first) |
| Compliance | Any blocking finding from `inbound/compliance.py`: a price claim, a foreclosure rescue claim, manufactured urgency, a bot claim, machine words, shouting, emoji |
| Promises | A guaranteed price, date or timeline, or a sale that "avoids probate" |
| Questions | Fewer than three question headings, or a question whose first sentence does not answer it |
| Table | Not exactly one table |
| The main search | Missing from the title, the first 100 words or the slug, or over 2% of the words |
| Reading grade | Flesch-Kincaid grade over 8, computed in code (the longest sentences are named) |
| Length | Outside 1,200 to 2,200 words (a contributor article: the host's band, else 800 to 1,400) |
| Numbers | Any number, spelled number, law, county or city that no source page, the brief, the profile or the notes give |
| Offices | A court or office no source page names |
| Stories | An anecdote, a client or a review nobody gave |
| The business | A number, a claim word (licensed, trusted, years, reviews) or a superlative about the business that the brief does not hold |
| Copying | Twelve or more words in a row from a source page |
| Sources | A source that is not one of the pages read |
| Links | A body link to an outside page; no link to the matching service or situation page; not exactly one button |
| Siblings | Not at least 50% different from an existing post or an earlier draft |
| Equal Housing | Added at the end when the site's own pages carry the line; otherwise the pack notes it |

The prompt asks for 1,450 to 2,150 words, a little inside the 1,200 to 2,200 the check holds a post to, because a
first draft lands right at the floor it is given (real drafts came back at 1,122, 1,175 and 1,199 words against
1,200).

A failing article goes back to the model once with every problem named. One that still fails ships as a draft
marked **needs a person**, with the list at the top of its pack. It is staged all the same, because the person
fixes it from there. The pack also says what sent the first draft back.

Internal links: a link from the new post to the matching service or situation page is required (placed by the
internal link rules on the post's own words when the model leaves it out), and the pack lists the links worth
adding TO the new post from existing posts, each with its sentence and anchor, once it is live.

## What a run leaves

In the run folder (`files/`, linked in Slack):

| File | What it is |
|---|---|
| `<slug>.md` (astro or markdown) or `<slug>.html` | The post |
| `article_pack.md` | Status, topic and why, the checks, what to fill in, the research, the internal links, the hero image brief, the cost |
| `article_check.json` | Every check result, for a person or a tool |

The post is also kept in the inbound history (an `article` draft) and in the post record, so the next topic pick
and the next sibling check see it.

### Formats (`blog.format` in the profile)

| Format | The post | The release |
|---|---|---|
| `markdown` (default) | Markdown with the title as `#` | Marks it released; the file is the deliverable to paste |
| `html` | HTML | The same |
| `astro` | Markdown with exactly the Astro blog collection's frontmatter (below) | With `blog.repo_path` set, copies the post to `<repo_path>/src/content/blog/<slug>.md`; never over an existing file, never git |
| `wordpress` | HTML, staged as a WordPress draft batch (`blog_draft`) | Made a WordPress draft on a live box only, never published |

The Astro frontmatter, in this order: `title`, `description` (the meta description), `pubDate` (the day it was
written, `YYYY-MM-DD`), `heroImage` (`blog.image_dir`, default `/images/blog/`, plus `<slug>.webp`: a placeholder
path, with an image brief in the pack), `tags` (the cluster, the main search's words, the place), `author`
(`blog.author`, else the business name). `updatedDate` is left out on a new post. The release checks the file
against that schema again before it copies it.

## Contributor articles

A contributor article is written for the host site's readers, as a useful guide on its own. It carries:

- no link and no web address in its body, and no anchor text chosen by us;
- no pitch: it never names the business, never says it buys houses, never asks the reader to call or write;
- never a price or a dollar figure;
- at most the author line the host's guidelines allow: the business name and site, the name alone when the host
  allows no links in a bio, and nothing when it allows no bio.

The reason is Google's link spam policy: an article written to place links on another site counts as link spam,
and a link the host did not choose freely is worth nothing and can hurt the site. The article earns the mention;
the host decides whether the author line links.

The pack holds the article (its Sources in a separate file), `bio_line.txt`, a cover note to the editor and
`reply_draft.txt`, a reply for the link thread kept as a `link_reply` draft. Nothing is sent: a person pastes the
reply into the thread in Instantly's Unibox and sends the article.

When a reply to a contributor pitch is a yes, the link reply pass (`cold_email/linkreplies.py`) keeps a
`contributor_accepted` draft for that site (one open draft a site). The weekly stage writes those first. A yes
whose pitch idea is not on file is said for a person and never guessed at.

## The weekly stage

`inbound_article_writer`, kind `articles`, Wednesdays by default, reports to marketing. Settings:

| Setting | Default | What it does |
|---|---|---|
| `per_run` | 1 | Articles a run writes (0 to 3) |
| `max_usd` | `INBOUND_ARTICLE_MAX_USD` ($0.50) | One article's cap, research and model together |
| `research` | true | Whether a live run pays for research |
| `kinds` | contributor, blog | Which kinds it writes, contributor yeses first |
| `format` | the profile's `blog.format` | The blog post's format |

In plan mode it reads only the kept crawl, the sitemap and the inbound history, says which topic it would write
next, why, and what it would cost, and spends nothing. Live, it writes and stages each article, inside the stage's
own day cap and the autopilot's.

## Releasing

`release batch N`, then `confirm N`, by a named releaser. The batch kind is `article`. The release writes only local
files, so it is allowed on a dry box (an astro post into the repo folder, a markdown, html or contributor pack
marked released); a WordPress draft is a different batch and waits for a live box. After an astro release, read the
post in the repo, add its hero image, then commit and push it yourself.

## Costs

| Piece | About |
|---|---|
| Research | About $0.002 (DataForSEO) plus $0.01 (one SerpApi search when the top pages are hidden); up to $0.03 with a second search for a government page |
| The model (Sonnet 5.5) | About $0.035 to $0.04 a call; $0.07 to $0.08 with the one retry |
| A typical post | About $0.09: all seven real runs on a live business profile (2026-12-08) took the one retry and came in at $0.087 to $0.101; never more than $0.50 |

## Settings

| Setting | Default | What it does |
|---|---|---|
| `INBOUND_ARTICLE_MAX_USD` | 0.50 | One article's cap |
| `INBOUND_ARTICLE_MODEL` | (the model file's `inbound_articles` job) | Overrides the writing model |
| `INBOUND_SPEND_WHEN_DRY` | off | Lets a dry box pay for research (a test run) |
| `INBOUND_DAILY_USD` | 10 | The inbound team's day cap, shared |
| `INBOUND_DATAFORSEO_DAILY_USD` | 5 | The team's DataForSEO day cap, shared |
| Profile `blog.format`, `blog.author`, `blog.repo_path`, `blog.image_dir`, `blog.source_domains` | | Above |
| Profile `blog.posts_from` | any | `video`: the business's blog posts come from its own videos (`video_blog`), so the stage writes contributor articles only and an asked-for blog post is refused with the video route named |
