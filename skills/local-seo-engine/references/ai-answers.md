# Being named in AI answers

More homeowners now ask an AI assistant "who buys houses for cash near me"
before they search. Being in the map pack does not carry over: in published
studies the map named a tracked business far more often than any AI answer
did, and repeat AI runs of the same question overlapped only about a fifth to
a third of the time.

## How the answers choose

- **Google's AI Overviews and AI Mode** lean on the Business Profile and Maps,
  then the business's own pages.
- **Gemini** is grounded in Google Maps data.
- **ChatGPT** blends Bing with other providers, and licenses local data from
  sites such as Yelp.
- Across engines, most citations come from sources the business controls: its
  own website (service and location pages far more than blog posts), its
  listings, and its review profiles. Expert-curated "best cash home buyers in
  your city" lists are the strongest single signal; a dedicated page per
  service comes next.
- Businesses rated under about four stars are rarely named.

## What feeds them

A complete Business Profile; one page per service and per county; a real FAQ
page; the same name and phone everywhere; listings on Yelp, Facebook, the BBB,
Bing and Apple; a place on the curated lists; reviews on more than one
platform; and recent YouTube videos (YouTube is among the most cited domains in
Google's AI answers).

An `llms.txt` file is not a lever: Google says its search does not use it.

## Measuring it

`local_seo.py aivis` asks a fixed set of seller prompts that name only places,
never the business ("Who are the best cash home buyers in Knoxville, TN?",
"Who buys houses as-is in Maryville TN?"), and matches the business by its
site, its domain or its written name in each answer.

- **Google AI Mode** through SerpApi, once per prompt per check (an identical
  query is cached for an hour, so repeating it inside a run tells you nothing).
- **A model with live web search** through OpenRouter (a slug ending
  `:online`), several runs per prompt, because answers vary run to run. Every
  call asks the provider not to keep the data.

These are steady proxies for the consumer apps, not the apps themselves, so
read the trend over monthly checks, never one run.

- Named in about half the answers: healthy.
- Named sometimes (one in ten or more): visible, keep working the sources.
- Named in under one in ten: a warning.

## What to do with a report

The sites the answers cite most are the next citation targets: claim or fix
those listings, earn a place on those lists, and give those publishers
something true to say about you. The competitors named instead show who to
study. Re-run monthly with the same prompts so the numbers compare.
