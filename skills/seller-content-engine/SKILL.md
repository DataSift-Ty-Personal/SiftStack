---
name: seller-content-engine
description: >
  Content and video for a local home buyer, planned on paper. A month of YouTube videos, Shorts, Business Profile posts and page updates (picked from Search Console's near-miss searches when you export them), one video planned end to end (outline, run of show, shot list, titles, description, chapters, thumbnail brief), the Shorts in a finished video cut from its captions, YouTube packaging from a transcript, a blog post written from a finished video's captions (with its Business Profile post, social captions and Shorts), local pages refused when they are another page with the town swapped, and seller landing pages scored on a 100 point rubric or briefed. Every local figure is a slot to fill from a source. Trigger for: content calendar, YouTube video ideas for home sellers, video script outline, cut Shorts from a video, YouTube title and description, turn a video into a blog post, local landing page, city page, landing page review.
---

# Seller content engine

The content side of local marketing for a company that buys houses: what to
film and post each week, how each video is laid out, the Shorts hiding in a
long video, the packaging that gets it found, and the local pages and landing
page that turn a viewer into a lead.

Everything it makes is a plan or a draft. It never films, edits, uploads,
posts or publishes; a person does each of those, after reading the plan. Most
commands need no key, no model and no network. `brief` and `keywords` read your
own site, and `keywords` searches with your own SerpApi or DataForSEO account
when you give it one.

Use it when someone says "plan my content for the month", "what videos should a
home buyer make", "outline a video on probate in my county", "find the Shorts
in this video", "write the YouTube title and description", "draft a page for
selling an inherited house in my county", "score my landing page", "write up
what my business is so every draft sounds like us", or "which seller pages
should my site have".

## What you need

- Python 3.10 or newer. Nothing to install and no key, except that `brief` and
  `keywords` read your site and search with `requests` (`pip install requests`).
- A business profile: copy `data/example_profile.json` to your own file. The
  plans read `service_area` (counties, cities, neighborhoods, state: every
  title, page and chapter names the place), `business` (name, site, phone),
  `voice` (sender_first_name, brand_line) and, optionally, `facts`
  (houses_bought, years, reviews, days_to_close: the only numbers a page may
  state about the business). `--example` runs on the invented "Example Home
  Buyers".
- Optional: a Search Console export (Performance, Queries, Export as CSV) so the
  calendar starts from searches you already almost win.
- For `cuts` and chapters: the video's captions as SRT, VTT or SBV (YouTube
  Studio, Subtitles, Download). A plain transcript still gives titles and a
  description, but no times.
- Optional, for `keywords` only: `SERPAPI_KEY` (about $0.01 a search: People
  Also Ask, autocomplete and the results check) and `DATAFORSEO_LOGIN` with
  `DATAFORSEO_PASSWORD` (local search volumes and difficulty; about $0.30 a map
  at list prices, never past `--max-usd`, default $1.00). With neither, the map
  still lists your seed searches, each volume reading "no data".

Replace `SKILL_DIR` below with this skill's folder (for example
`~/.claude/skills/seller-content-engine`). Files go to
`~/SiftStack/inbound/content` unless you pass `--out` (or set `INBOUND_OUT`).

## Run it

```bash
# What the profile allows. Free.
python SKILL_DIR/scripts/content_engine.py doctor --profile me.json

# The next 4 weeks: a video a week and its blog post, its Shorts, a profile post, one page update.
python SKILL_DIR/scripts/content_engine.py calendar --profile me.json --gsc-csv Queries.csv --out content

# One video planned end to end (6 to 12 minutes).
python SKILL_DIR/scripts/content_engine.py video --profile me.json --topic "how probate works in Knox County"

# The Shorts in a finished video, with in and out times, a hook card and an SRT per clip.
python SKILL_DIR/scripts/content_engine.py cuts --profile me.json --captions talk.srt --top 6

# YouTube packaging from the captions: titles, description, chapters, tags, thumbnail brief.
python SKILL_DIR/scripts/content_engine.py metadata --profile me.json --captions talk.vtt

# A local page draft, compared with the pages your site already has.
python SKILL_DIR/scripts/content_engine.py page --profile me.json \
    --topic "sell an inherited house in Knox County" --existing site_pages/

# A blog post from a finished video's captions, plus the pieces around it.
python SKILL_DIR/scripts/content_engine.py blog --profile me.json --captions talk.vtt \
    --video https://youtu.be/VIDEOID --published 2026-12-01 --fact "the county's probate court is the Chancery Court (its web page)"

# The same post for an Astro blog that plays the video itself (a video block in its frontmatter).
python SKILL_DIR/scripts/content_engine.py blog --profile me.json --captions talk.vtt --astro     --video https://youtu.be/VIDEOID --published 2026-12-01 --duration 8:31 --chapters "0:00 Intro | 1:35 Who signs | 4:10 Closing"

# Score a landing page on the seller rubric, or plan a new one.
python SKILL_DIR/scripts/content_engine.py landing-score --profile me.json --file offer.html --ad-text "Sell your house as-is"
python SKILL_DIR/scripts/content_engine.py landing-brief --profile me.json --topic "sell a house as-is in Maryville"

# Any title, post or page copy against the seller copy rules.
python SKILL_DIR/scripts/content_engine.py check --profile me.json --channel video_title --text "..."

# The business brief: what the business is, where it works, its proof (each fact with its source),
# its voice and what it never says, plus the questions only you can answer. Reads your site; free.
python SKILL_DIR/scripts/content_engine.py brief --profile me.json \
    --fact "We have bought 40 houses since 2019." --fact "Story: ..." --out content

# The keyword map: which seller pages to build. --quote says the cost first and spends nothing.
python SKILL_DIR/scripts/content_engine.py keywords --profile me.json --quote
python SKILL_DIR/scripts/content_engine.py keywords --profile me.json --max-serp-checks 10 --max-usd 1.00 \
    --gsc-csv Queries.csv --out content

# A blog post grounded in your notes and the brief.
python SKILL_DIR/scripts/content_engine.py blog --profile me.json --captions talk.vtt \
    --notes my_notes.txt --brief content/brief.json
```

`video`, `metadata`, `page` and `blog` exit 1 when a line breaks a rule that
blocks publishing, and say which.

## What each plan contains

- **calendar:** one local YouTube video a week (from Search Console's page-two
  and place-named searches when given, else the seller topic bank: probate,
  as-is, how a cash offer is worked out, inherited houses, timelines, listing
  versus a cash sale, rentals, closing costs, liens, the process, moving,
  scams, divorce, foreclosure, belongings), the Shorts each video should yield,
  one Business Profile post topic, and one page to update, merge or draft.
  Written as markdown, CSV and JSON.
- **video:** a 6 to 12 minute outline (hook, promise, steps, local specifics,
  objections, one ask), every local figure a slot with its source, the run of
  show (each line on camera or on screen, and every asset it calls for), a
  shot list and b-roll, three place-led titles, a description led by a tracked
  link, chapters, 10 to 15 tags, a thumbnail brief, care notes for hard topics,
  and the privacy list.
- **cuts:** self-contained 25 to 60 second windows with a hook and a payoff,
  scored and never overlapping, each with a 6 to 12 word hook card, captions
  re-timed to the clip and checked, post copy whose every number the clip says,
  and the filler words an editor may cut.
- **metadata:** the packaging for a finished video, every line checked.
- **page:** a situation or area page where every heading is a seller's
  question with a two-sentence answer directly under it, local fact slots, one
  comparison table where the topic has one (listing versus a cash sale,
  timelines, closing costs), an honest "what is the catch", a FAQ and
  structured data (Service, FAQPage, BreadcrumbList). A first-hand story you
  have not given stays a visible placeholder ("[A real closing story from the
  owner goes here]"), never invented. Refused as a doorway when it reads as
  another page with the place swapped.
- **brief:** one place that holds what the business is: name, what it does,
  where it works, the offer and what it never promises, proof (only what your
  profile, your own `--fact` lines or a plain statement on your own site says,
  each with its source), the voice and the things it never says, and the
  seller situations it serves. A marketing claim ("best", "fastest") is left
  out and named; a number comes only from you or the profile; anything missing
  becomes a question for you. Written as `brief.md` and `brief.json`. Paste the
  part a job needs into any drafting prompt; `blog --brief` reads it directly.
- **keywords:** every seller search worth having in your area, with its local
  volume (or "no data", never 0), intent, the page type it needs (area,
  situation, service or post), its seller situation, one main keyword per page
  ("near me" is never one), the page on your site that already targets it or
  "missing", and a priority (volume, times intent value, times ease). A
  missing page is recommended only when four tests hold: real demand, results
  that show pages dedicated to the topic (not directories), a service you
  offer, and a page at least half different from the ones you have. Written as
  `keyword_map.csv`, `keyword_map.md` and `keyword_map.json`, with the run's
  cost.
- **landing-score / landing-brief:** the 100 point seller rubric with fixes in
  order, or a new page planned section by section with the form and consent.
- **blog:** the week's video as a post on your own site: the answer in the
  first 40 to 100 words, question headings, short paragraphs, the video embedded
  with its structured data (BlogPosting, VideoObject, FAQPage, BreadcrumbList),
  the author box, internal links and a call to action tagged
  `utm_source=blog`. Every number, year, dollar figure, law and place in it must
  appear in the captions, your profile or a `--fact` you gave, and a pulled
  quote must be a sentence the video says. With `--draft` (and your own
  `ANTHROPIC_API_KEY` and `ANTHROPIC_MODEL`) your model writes it and is held to
  the same checks; without it the post is assembled from the captions. The pack
  beside it holds a Business Profile post, three social captions, a newsletter
  paragraph, the Shorts and a new first line for the video's description. Set
  `business.owner_name` (the author) and, once built, `content.pillars` (each
  seller avatar's own page). `--notes` adds your own words about the video
  ("Fact: ..." lines the post may state, a "Story: ..." line for the
  first-hand story) and `--brief` the brief's facts; without a story the post
  carries the visible placeholder. Its headings are seller questions answered
  in their first two sentences, with one comparison table where the topic has
  one. `--astro` also writes the post for an Astro blog whose collection has a
  `video` block (`youtubeId`, `uploadDate`, `duration`, `chapters`): the layout
  plays the video under the headline and writes the VideoObject markup, so the
  file carries no embed, no H1 and no call to action, and an open story slot is
  an HTML comment. Give `--duration` (YouTube Studio) and `--chapters` (as in the
  video's description) so the site's chapters match YouTube's.

How a video is built: `references/video-method.md`. Local pages and the doorway
rule: `references/local-pages.md`. The seller copy rules and the landing page
rubric: `references/copy-and-landing-pages.md`.

## Guardrails

- **Nothing invents a number.** A local figure is a slot ("[local fact: ...;
  source: ...]") until a person fills it from the named source. A business
  number comes only from the profile's `facts`.
- **Name the place on purpose.** The viewer searched for it: the county and
  city go in titles, descriptions, chapters and spoken lines.
- **Hard topics are explained in neutral words,** never as the viewer's own
  situation. A foreclosure is explained, never promised to stop.
- **Privacy is stricter for homeowners:** blur house numbers, street signs,
  plates, documents, family photos and neighbors. A past seller's story needs
  written permission: first name and town only, never the street, the price or
  why they sold.
- **Real over drawn:** real places and real screens, a simple drawn card only
  where nothing real exists, never a generated face or a cloned voice.
- **No doorway pages.** A page that is another page with the town swapped is
  refused; add the town to the existing page instead.
- **Missing data is "no data", never 0,** and the map says what would measure
  it (DataForSEO, or a Search Console export). One main keyword per page, and
  "near me" is never the one a page is built for.
- **A story is the owner's or it is a placeholder.** Nothing writes a closing
  story, a review or a number the business did not give.
- **A person films, edits, approves and publishes,** and a named, real person
  signs every page.

## When something looks wrong

- **"has no timestamps".** Export the captions as SRT or VTT, not a plain
  transcript.
- **The calendar ignores Search Console.** The export had no page-two or
  place-named seller searches yet; the topic bank filled the weeks.
- **A page is refused.** Read the reason: it names the page it duplicates and
  how many words of real local facts it needs to stand on its own.
- **Titles name the wrong place.** Set `service_area` (counties first) or put
  the place in `--topic`.
- **A blog line was dropped.** It stated something the captions, the profile
  and your facts never say. Add the fact with `--fact` and its source, or leave
  it out.
- **Every volume in the keyword map reads "no data".** No DataForSEO login and
  no Search Console export were given. Set `DATAFORSEO_LOGIN` and
  `DATAFORSEO_PASSWORD`, or pass `--gsc-csv`. A blank is honest; a zero would
  not be.
- **The keyword map calls every page missing.** Your site was not read: pass
  `--site`, set `business.site`, or drop `--no-crawl`.
- **A fact you gave is not in the brief.** It read as a marketing claim, a
  dollar figure or contact details; the brief's "Left out" list names it and
  why.

## More

The same engine runs SiftStack's inbound team in Slack:
https://github.com/DataSift-Ty-Personal/SiftStack/blob/main/docs/inbound-team.md
and the content playbook,
https://github.com/DataSift-Ty-Personal/SiftStack/blob/main/docs/inbound/content-playbook.md
