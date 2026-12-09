# AI answers and the pages they cite

How Scout checks whether AI assistants name the business when a homeowner asks a seller question, what those
answers say about the business, and what the team does with what it finds. This is the operator's guide to the
`inbound_ai_visibility` stage and the `ai_visibility` workflow (`src/inbound/aivis.py`).

It only reads. It writes nothing to any account and never answers or corrects anything on its own. The business
name never goes into a question, so an answer is never steered toward it.

## What it asks

10 seller questions a week by default, up to 25, built for the service area:

- the first ten: two general questions ("Who are the best cash home buyers in Knoxville, TN?"), one question for
  each of the seven seller avatars (an inherited house, a house that needs repairs, a tired landlord, a vacant
  house, a move, a house owned with others, a deadline), and one from the keyword map's question rows (else a
  third general question);
- past ten: more of the keyword map's questions, each avatar's second and third question, and the last general
  question.

Each question goes to Google's AI Mode (through SerpApi, one search) and to a model that searches the web live
(through OpenRouter, the model file's `ai_visibility` job), each once a week. A key that is missing makes the
check smaller; with neither key it says it has no way to ask. Google's AI Mode cites each source through a Google redirect link: the check reads the redirect for the real page (one quick request, the page itself is never loaded) and leaves out Google's own business cards, so the cited sites are the sites and not google.com.

## What it reports

| What | How it is read |
|---|---|
| Named | The answer cites our site, prints our domain, or writes out the business name |
| Linked | The answer cites a page on our site. Counted apart from an answer that only names us |
| By engine | The same counts for Google's AI Mode and for the model |
| Wrong facts | What an answer that names us gets wrong about us, in the answer's own words (below) |
| Named instead | The rivals an answer names (the names the last rank grid saw on the map) |
| Cited pages | Every page the answers cite that is not ours, by URL, with the questions and engines |
| Content gaps | Every question that no engine named us in |

The week's result is kept in the inbound history, so each week reads against the last ("AI answers name us in 4
of 20 (20%) (was 10% on 2026-11-30): visible sometimes.").

## The facts it checks

Only the sentences about the business are read: a list line or a short line that names it, or in a paragraph the
sentence that names it and the next one when it points back ("They", "The company").

| Fact | Wrong when | Ours |
|---|---|---|
| Phone | It gives a phone that is not ours | The profile's phone, its tracking numbers, and any phone in the business brief's facts |
| Place | It says we are based in a place we do not serve, or puts us in a city in another state | The home city, the cities, neighborhoods and counties in the profile |
| What we do | It calls us a realtor, an agent, a broker or a lender, or says we list houses | A sentence that says we are NOT one ("unlike a realtor") is right, and is not a finding |

Each wrong fact is a finding on Scout's board, named by its fact and engine ("An AI answer states a wrong phone
about us (Google AI Mode); for a person to correct where the answers read it, if possible"). The answer's own
words are in the lines below it. Nothing is corrected automatically: a person fixes the place the answer most
likely read (the Google Business Profile, the site's contact page, the directories the citation audit checks) and
the next week's check says whether it changed.

## What it hands on

**To the content plan.** Every question no engine named us in becomes a content gap draft in the inbound history
(`content_gap`, the question as its subject, with the engines asked, the pages they cited instead and the
avatar). At most one open draft a question: a question already waiting is not drafted again until its draft is
used. Remy reads these as the next pages to write.

**To the link prospects.** The cited pages are kept in the week's snapshot. The link prospect sweep reads them
for free (`docs/inbound/link-building.md`, "Where the prospects come from"): a page AI answers lean on is worth
being on. Each one is read once, with robots.txt obeyed, and left out when it is more than 2 years old by the
newest date it states, a list that ranks its own author first, a rival's own page, or a page that already links to
us. A page that names us without linking is asked for the link, whatever its age (the email thanks them for the
mention, quotes their sentence back and offers the business's own site). The rest are written to by their route:

| Route | The page | The email |
|---|---|---|
| Ask for the link | A page that names us without linking | Thanks them for the mention and asks whether they would add the link |
| Get listed | A list or directory page | Asks to be considered for the list, offering the business's own site |
| Pitch an addition | A guide or resource page | Offers a guide that answers the question the page answers |
| Be quoted | A news story | Offers a local buyer's view if they cover it again |
| Contribute | A site that takes outside articles | One article idea, counted inside the 2 contributor sites a month |

A directory an answer cites is not an email: it goes to the citation audit.

## Settings

The `inbound_ai_visibility` block in `team/autopilot.yaml` (weekly):

| Setting | Default | What it does |
|---|---|---|
| `runs` | 1 | Answers per model per question, 1 to 5 (Google's AI Mode always once) |
| `prompts` | 10 | Questions, 1 to 25 |
| `keyword_questions` | true | Use the keyword map's question rows |
| `usd_per_answer` | 0.02 | The estimate for one model answer |
| `max_usd` | 1.5 times the estimate, at least $0.50 | Where a run stops |

Asked in Slack ("Scout, are we in the AI answers?"), the workflow takes `prompts` and `runs` for one run and keeps
every answer and every cited page in files.

## Costs

| What | About |
|---|---|
| A question in Google's AI Mode | 1 cent (one SerpApi search) |
| A model answer with web search | 2 cents |
| The weekly check, 10 questions, each engine once | 30 cents |
| 25 questions | 75 cents |

Inside the inbound team's own day cap (`INBOUND_DAILY_USD`), apart from the brain's.

## The owner's calls

- How many questions a week (10 by default; 25 reads more of the keyword map and every avatar three ways).
- Who corrects a wrong fact, and where (the business profile and the directories come first).
- Which content gaps get a page first.
