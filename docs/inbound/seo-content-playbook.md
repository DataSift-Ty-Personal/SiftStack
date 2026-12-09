# The SEO content playbook: one video a week becomes a post that ranks

For an operator setting up the content side of a local home buying business. Remy (content and video) and Scout
(local SEO) run it in Slack; the same engine runs from the `seller-content-engine` skill on any computer. Nothing
in it publishes anything: every post is a file to paste, a WordPress draft a named person releases, or a file a
named person copies into an Astro site's folder.

## The idea in one paragraph

You film one YouTube video a week that answers one question a seller in your area asks. The same week, the words
of that video become a blog post on your own site that answers the same question in writing. Around the post come
six more pieces: a Business Profile post, three social captions (Facebook, Instagram, LinkedIn), a newsletter
paragraph for your own list, the Shorts cut from the video, a new first line for the video's description that
links the post, and the links to add from your older pages. Every post belongs to one seller avatar's cluster, so
over a quarter the site builds a complete answer for each kind of seller, and the best posts are the ones you
pitch for links.

## The weekly loop

1. **Monday.** Remy's blog watch reads your channel's public feed and names any video from the last 60 days that
   has no post yet, and any draft that was not marked published after 14 days. A week with nothing due posts
   nothing.
2. **Film.** The content calendar (`content_calendar`, or the Friday stage) names the week's video. Film it.
3. **Upload, then download the captions.** In YouTube Studio: Subtitles, the three dots beside the language,
   Download, `.vtt`. Post that file in Remy's thread with the video's link:
   `@Remy video_blog https://youtu.be/... ` (the brain cannot fetch YouTube captions itself, so the file is the
   reliable way). A video file posted in the thread works too: it is transcribed inside the video budget, on a
   live box. Give the video's length and chapters as YouTube shows them (`duration: 8:31`, `chapters: 0:00 Intro |
   1:35 Who signs | 4:10 Closing`): the post's player and its key moments use them. Add your own notes in the same message (`notes: Fact: we have bought houses here since 2019 |
   Story: ...`): a "Fact:" line is something the post may state in your words, and a "Story:" line is the
   first-hand story (with the seller's written permission for anything that could identify them).
4. **Read the post.** Remy answers with the post (markdown, HTML with the structured data, a preview page, the
   schema file) and the pack of six pieces. Fix anything under "Fix before it goes up".
5. **Put it up.** Paste the `.html` into your site's editor, release the WordPress draft, or release the Astro
   site file (all below). Add a
   featured image, read it once more on the page, publish it. The post leaves the Equal Housing Opportunity line
   to your site's footer, so check the footer carries it.
6. **Tell Remy the live link.** `@Remy video_blog published_url: https://www.yoursite.com/blog/...`. Only a post
   marked published counts as an asset the link builder may offer. Marking it published also hands its Business
   Profile post to Scout's weekly post stage, once: the text checked against the post rules, under 1,500
   characters, with no phone, email, link or social handle in it (the Learn more button carries the link, tagged
   `utm_source=gbp`). It is staged for a person to release like every other post.
7. **Post the pieces.** The three captions, the newsletter paragraph, the new first line of the video's
   description, and the Shorts. The Business Profile post waits in the post stage's batch.

## One cluster per seller avatar, with a pillar page each

The seven seller avatars (an inherited house, a house that needs work, a rental with tenants, an empty house, a
move, a co-owned house, a date to sell by) each get a cluster, ranked the way your market's seller seed ranks them
(Penn's `seller_seed`), else in the default launch order. A general cluster holds the questions every seller asks
(timelines, closing costs, how a cash offer is worked out).

- **The pillar page** is the avatar's main page: its landing page and its main search (for the inherited avatar,
  "sell inherited house" with your county). `content.pillars.<avatar>` in the inbound profile names it; without
  that, the situation page the keyword map found on your site is the pillar, and only with neither does the
  landing variant your ads use (`yoursite.com/?a=inherited`) stand in. A page with its own address earns more than
  a parameter.
- **What you already have counts.** The posts on your site, read from Scout's last site crawl, count as written:
  each is matched to its seller situation, and a spoke one of them covers is not planned again (the match leaves
  place names out, since a post may say "Knoxville" where the spoke says "Knox County"). They never become the
  month's link push or a refresh: that waits for a post you mark published here.
- **The spokes** are the questions that avatar asks, each one a video and the post made from it. With a keyword
  map (Scout's `keyword_map`, [keyword-map.md](keyword-map.md)), the spokes are its missing and weak post pages
  for that avatar, best priority first, each with the map's main keyword as its keyword; the questions AI answers
  leave you out of join their avatar's cluster, labelled "AI answers leave you out of this one"; and the avatar's
  usual topics fill what is left, still at most six to make. A weak spoke already has a page: its video goes on
  that page, and it is filmed after the missing ones. Without a map, the spokes are the avatar's own video topics,
  the seller topic bank, the avatar's keyword seeds and, when Search Console is connected, the searches your site
  already shows up for (those come first). The pillar's keyword comes from the map's situation page when there is
  one.

Ask Scout for `seo_plan`. Every spoke to make says when it is done and the number to watch, with today's value (a
weak page's position today; a new post's impressions, today none). The answer shows each cluster's spokes as have,
draft or missing, the gaps in order, the
next 90 days (one video a week, its post the same week, its Business Profile post and Shorts, one link push a
month for your best published post, a refresh of the top posts each quarter), the internal links each cluster
needs, and the posts due a refresh. The calendar's Slack answer carries the same blog step every week.

## What makes a local post rank and get quoted by AI answers

The checks in the post enforce each of these; a post that misses one says which.

- **The answer first.** The first 40 to 100 words answer the question plainly, no welcome and no throat clearing.
  AI answers lift a clear answer that sits at the top.
- **Question headings.** Each section heading is a question a seller asks, and the first two sentences under it
  answer it on their own, so an AI answer can lift them whole.
- **One table where the topic compares options** (a cash buyer or listing, timelines, closing costs), never more
  than one.
- **Real local facts.** Name the county, the court, the office, the process the way it works where you buy. A fact
  goes in only when it comes from somewhere: the video, your profile, the business brief (`site_brief`), your
  notes with the video, or a line you add in the ask (`Fact: ... (source)`). The post never states a number, a
  date, a law or a place nobody gave it.
- **A real story or a placeholder.** The first-hand story is yours ("Story:" in your notes or the brief) or a
  visible "[A real closing story from the owner goes here]" for you to fill. A story naming a street or a house
  number is left out.
- **A real author.** The author box names the owner (`business.owner_name`, with `owner_role` and `owner_bio` if
  you want them) and what the business does. No invented credentials.
- **The video embedded with its structured data.** The post embeds the video and carries BlogPosting, VideoObject
  (name, description, thumbnail, upload date, length, embed address), FAQPage and BreadcrumbList markup. Pass the
  video's upload date in the ask (`published: 2026-12-01`) so the VideoObject is complete.
- **Your keyword, used like a person would.** The search the post targets appears in the title, the H1, the first
  100 words and one heading, and stays under 2% of the words.
- **900 to 2,200 words.** Long enough to answer the question and the questions around it; a short video makes a
  short post, so add the local facts or answer more of the questions.

## Internal links

Every post links to its pillar page and to two sibling posts in the same cluster, and the pillar links to every
post in its cluster. A post needs at least three internal links; the first posts in a cluster lean on the pillar
and your home page until siblings exist. The pack lists the links to add from your older pages to the new post:
when the SEO stages have read your site, each one is a sentence already on one of your pages that mentions the
topic, with the words to link (nothing on the page is rewritten); otherwise the posts in the same cluster. Scout's
plan lists every link each cluster still needs. List pages your site already has (an about page, a
how it works page) under `content.pages` so posts can link to them.

## When to refresh

- A post sitting at position 8 to 20 for a real search (page two) with 100 or more impressions: add what the
  searcher still needs and update the date.
- A post over a year old: check every fact and the video, and say when it was updated.
- Your post with the most clicks, once it is 90 days old: keep it current so it holds its place.

The 90-day plan puts a refresh in the first week of each quarter.

## How links are earned for the best posts

A post marked published becomes an asset the link builder may offer: local resource pages, estate and probate
attorneys, senior move managers, property managers and local reporters link to a plain, useful local guide when
someone shows it to them. Each pack names the link angle (which kinds of prospects the post fits). The method, the
outreach rules and the hard lines are in [link-building.md](link-building.md). The calendar adds one link push a
month for your best published post when the link builder is installed.

## How it is measured

- **Search Console** (connect it with the inbound Google sign-in): impressions, clicks and position for each
  post's searches. `gsc_report` reads it weekly, and the plan uses it to pick spokes and refreshes.
- **The rank grid** (`rank_grid`): where the business shows on the map for its main searches, before and after a
  quarter of posts.
- **Leads with `utm_source=blog`**: every post's call to action links the avatar's landing page with
  `utm_source=blog&utm_medium=organic&utm_campaign=<the post>`, so a lead from a post is credited to it in the
  inbound report.

## The hard lines

These are never crossed, and the checks refuse a post that crosses them.

- **Doorway pages.** A post that reads as another post with the town swapped is refused: Google's spam policies
  treat a set of near-identical local pages as doorways and demote them. Give each post its own local facts, or
  add the town to the post that exists.
- **Scaled content made for rankings.** Google's spam policies call it scaled content abuse "when many pages are
  generated for the primary purpose of manipulating search rankings and not helping users", "no matter how it's
  created". One real video a week, answered in writing by the person who filmed it, is the opposite of that.
- **Keyword stuffing.** The keyword stays under 2% of the words; a post that repeats it more is refused.
- **Invented facts.** Every number, year, dollar figure, law reference and place name in a post must appear in the
  video, the profile or a fact you gave. A line that fails is sent back to the model once, then dropped.
- **Fake reviews.** A post never quotes a review or a past seller unless it is a real one with written permission,
  passed in on purpose (first name and town only). Federal rules on fake reviews and Google's review policy both
  forbid the rest.
- **Promises nobody can keep.** Never a promise to stop or delay a foreclosure, never "avoid probate", never a
  guaranteed price or timeline.

## Setup

In the inbound profile (`team/inbound_profile.example.json` shows every key):

| Key | What it does |
| --- | --- |
| `business.owner_name` | The author's full name on every post (a real person) |
| `business.owner_role`, `business.owner_bio` | Optional: what the author does, in their own words |
| `content.youtube_channel_id` | The channel the Monday watch reads (YouTube Studio, Settings, Channel, Advanced settings) |
| `content.pillars` | `{avatar: url}`: each avatar's own pillar page, once built |
| `content.pages` | `[{url, title}]`: pages posts may link to |
| `blog.base_url` | Where posts live (default `<site>/blog/`) |
| `blog.landing_url` | The landing page the call to action uses (default the site, with `?a=<avatar>`) |

Two asks make every post better: "Nova, build the site brief" (`site_brief`, with any "Fact:" and "Story:"
lines) so every draft knows the business, and "Scout, build the keyword map" (`keyword_map`) so the plan and the
calendar film what the map says is missing.

**WordPress, optional.** In WordPress: Users, Profile, Application Passwords; name it "SiftStack" and copy the
password once. Set `INBOUND_WP_URL` (https only), `INBOUND_WP_USER` and `INBOUND_WP_APP_PASSWORD` on the brain.
Then each post is staged as a batch; a named person releases it on a live box (`release batch N`, then
`confirm N`), and WordPress gets a draft, never a published or scheduled post. If the structured data is missing
from the draft, the WordPress user lacks permission to save raw HTML: paste the schema file into your SEO plugin
instead. Without the settings, paste the `.html` file into the editor yourself.

**An Astro site that plays the video.** With `blog.format` set to `astro`, Remy also writes `<slug>_site.md`: the
post with the video's own fields in its frontmatter (`video: {youtubeId, uploadDate, duration, chapters}`), so the
site's layout shows the player under the headline and writes the VideoObject markup and the chapters. The file has
no embed, no H1, no call to action and no author box (the layout prints those), and an owner's story still to come
is an HTML comment, never text on the page. It is staged as an article batch; the release copies it into
`blog.repo_path`'s `src/content/blog` (never over a file, never git), and a person reads it, commits and pushes.
The release reads the site's own `src/content/config.ts` first: a site whose blog collection has no `video` block
gets nothing copied, because Astro would drop the video without a word. The site side of the contract is
`docs/VIDEO-POSTS.md` in the site's repo.

**Drafting.** With drafting on, the model writes the post from the transcript and is held to every check above;
with it off, the post is assembled from the video's own chapters, so it works with no model at all. People Also
Ask questions are read through SerpApi only when its key and the day's budget allow, and only the ones the video
answers become questions in the post.
