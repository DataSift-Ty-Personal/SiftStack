# Getting started

Install the library, find out what you can already run, then add credentials
only for the things you actually want.

18 work on install, out of 41 current packages. You do not need an API key,
a developer account, or a credit card to get value out of this on day one.

## 1. Install

In Claude Code:

```
/plugin marketplace add DataSift-Ty-Personal/SiftStack
/plugin install siftstack-all@siftstack
```

Then turn on updates once: `/plugin`, **Marketplaces**, **siftstack**, **Enable
auto-update**. Claude Code leaves that off for any marketplace that is not
Anthropic's, so without it you stay on the version you installed.

In Claude Cowork: **Customize**, **Plugins**, **Add marketplace**, enter
`DataSift-Ty-Personal/SiftStack`, and install `siftstack-all`.

You do not invoke skills by name: describe the task and the right one triggers.

If the install fails with `Unrecognized key: "dependencies"`, run `claude update`
first. No plugins at all? The one-line installer still works and needs only
Python 3.9 or newer:

```bash
# macOS / Linux
curl -fsSL https://raw.githubusercontent.com/DataSift-Ty-Personal/SiftStack/main/install.py | python3 -

# Windows PowerShell
irm https://raw.githubusercontent.com/DataSift-Ty-Personal/SiftStack/main/install.py | python -
```

For a claude.ai chat or Project, download the package you want from
[`dist/`](../../dist/) and upload it.

## 2. Find out where you stand

Ask Claude to **run the SiftStack doctor**. From a terminal the same check is:

```bash
python3 install.py --doctor
```

It reads your environment and a `.env` if you have one, then prints three
groups: what works right now, what needs you signed in somewhere, and what
needs a credential. Every blocked skill prints its no-API alternative on the
same line, so you never get told no without being told what to do instead.

It sends no requests and spends nothing. It never prints a credential value,
only whether a name is set.

## 3. Choose your path

There are three tiers, and most people should stop after tier 1 for a while.

### Tier 1: no credentials

18 work on install.

| Skill | What you get |
|---|---|
| `rehab-estimator` | Room-by-room rehab costs across 4 tiers, with a real material list |
| `real-estate-comping` | Full comping method by browser. Zillow, Redfin, Realtor, by hand |
| `first-market-county-data` | Where to pull county distress lists for any US county |
| `probate-property-finder` | Find the property behind a probate filing, using free portals |
| `buyer-prospector` | Cash buyer list for any county, ships its own data |
| `team-hiring` | Who to hire, what to pay, where to post, how to interview |
| `playbook-creator` | Turn a recording or transcript into a real SOP |
| `text-touch-builder` | Four-touch pre-call SMS sequence per record |
| `sift-operations` | The CRM operations encyclopedia |
| `candidate-intake` | One scored master list of every job applicant, from any channel |
| `vendor-directory-builder` | A vetted contractor directory for any market |
| `contractor-call-sheet` | A printable call sheet and first-contact drafts from that directory |
| `dispo-deal-blast` | The method and guards for texting a deal to a vetted buyer list |
| `seller-google-ads` | Seller keywords, negatives and checked search ads as a paused Google Ads Editor file |
| `seller-meta-ads` | A Facebook and Instagram lead ad plan inside the Housing special ad category |
| `seller-content-engine` | A content calendar, video plans, Shorts from captions, local pages, landing page scores |
| `inbound-attribution` | Each lead's channel and consent, and cost per lead, contract and deal by channel |
| `siftstack-core` | The doctor and the guided setup |

In the SiftStack folder (a clone, or the bootcamp starter folder) one more needs nothing at all:
`python src/county_playbook.py save --county "Knox, TN"` saves your county's Doors per Deal ladder
and the offices where its first-to-market records publish first. A copy of every U.S. county ships
in the folder. See `docs/county-playbook.md`.

### Tier 2: an account you already have

No metered keys. The DataSift skills run on your own DataSift Open API key;
the coaching skills use your dialer session and a transcription model.

| Skill | Needs | Set |
|---|---|---|
| `sift-market-research` | DataSift Open API key | `REISIFT_API_KEY` |
| `sequential-presets` | DataSift Open API key | `REISIFT_API_KEY` |
| `sift-sequences` | Nothing (a click-through guide for the Sequence Builder) | `REISIFT_API_KEY` optional, to read what already exists |
| `kpi-engine` | DataSift Open API key | `REISIFT_API_KEY` |
| `account-blueprint` | DataSift Open API key | `REISIFT_API_KEY` |
| `cold-call-coach` | SmrtPhone session, a transcription model | Browser session, `OPENROUTER_API_KEY` |
| `lead-manager-coach` | same | same |
| `closer-coach` | same | same |
| `candidate-intake` | Google account, Claude in Chrome | Nothing to set, it runs in the browser |
| `mls-offer-engine` | DataSift Open API key | `REISIFT_API_KEY` (`OPENWEBNINJA_API_KEY` optional, for the Zillow check) |

The DataSift skills work through DataSift's API on your Open API key. An
account admin creates the key in DataSift (developers.datasift.ai explains it),
and it never expires. Whatever the published API cannot do (building
sequences, adding custom statuses, boards and board columns) comes out as a
click-through in the app, written step by step.

### Tier 3: a metered API key

Faster and more thorough, and every one of them has a no-API alternative.

| Skill | Key | Cost | Without it |
|---|---|---|---|
| `comp-package` | `OPENWEBNINJA_API_KEY` | 100 free/month | Use `real-estate-comping` |
| `deal-analyzer` | `OPENWEBNINJA_API_KEY` | 100 free/month | Use `real-estate-comping` |
| `phone-validator` | `TRESTLE_API_KEY` | $0.015 per number | [Phone scoring by hand](no-api-playbook.md#phone-scoring-without-trestle) |
| `deep-prospecting-v5` | SmartSkip, Trestle | about $0.24 per record | [Heir research by hand](no-api-playbook.md#heir-research-by-hand) |
| `caller-reputation-monitor` | `TELNYX_API_KEY` | included with Telnyx | [Spam checks by hand](no-api-playbook.md#spam-flag-checks-by-hand) |
| `playbook-creator` (optional) | `OPENROUTER_API_KEY` | ~$0.002 per audio minute | Paste your recorder's free transcript (Loom, Zoom, Fireflies) |
| `local-seo-engine` | `SERPAPI_KEY` | ~$0.01 a search, only for citations, public reviews and AI answers | [Local SEO by hand](no-api-playbook.md#local-seo-by-hand) (the audit, schema and page checks need no key) |
| `local-rank-grid` | `SERPAPI_KEY` | ~$0.01 a search, 49 a keyword on a 7 by 7 grid | [Rank tracking by hand](no-api-playbook.md#rank-tracking-by-hand) |

## 4. Add credentials

Copy the example and fill in only what you want. Everything is optional.

```bash
curl -fsSL -o .env.skills.example https://raw.githubusercontent.com/DataSift-Ty-Personal/SiftStack/main/.env.skills.example
cp .env.skills.example .env
```

Skills read from your environment. Either export the variables in your shell
profile, or keep a `.env` in the folder you work from.

**Every skill degrades rather than failing.** A missing key means that step is
skipped and the run says so. Nothing hard-fails because you did not sign up
for something.

Re-run `python3 install.py --doctor` and the skill moves out of the blocked
list.

## 5. Use them

Describe the task. Do not name the skill.

- "Run comps on 123 Example St, Knoxville TN 37914" triggers the comping stack.
- "Estimate the rehab on this, three bed one bath, 1,100 square feet, full gut"
  triggers `rehab-estimator`.
- "Who should I hire next and what do I pay them" triggers `team-hiring`.
- "Grade yesterday's cold calls" triggers `cold-call-coach`.

If nothing triggers, the skill either is not installed or its description does
not match how you phrased it. `python3 install.py --list` shows every
description, and those are what Claude matches against.

## Keeping up to date

```bash
python3 install.py            # re-run any time, skips what is current
python3 install.py --force    # reinstall everything
```

Each installed package carries a `.siftstack-version` file holding the SHA-256
of the archive it came from. That is how the installer knows what is current,
and it is why re-running is cheap and safe.

## Where things are

| | |
|---|---|
| No-API routes for every paid step | [`no-api-playbook.md`](no-api-playbook.md) |
| API contracts and their gotchas | [`../api/`](../api/) |
| The agent system these skills drive | [`../AGENT-MAP.md`](../AGENT-MAP.md) |
| Interactive map | [learn.datasift.ai/agent-org-chart](https://learn.datasift.ai/agent-org-chart) |

## When something does not work

Run the doctor first. It answers most of it.

**A skill never triggers.** Check it is installed and read its description with
`--list`. Describe your task in those words.

**TLS or certificate errors during install.** Usually a corporate proxy
intercepting HTTPS. Clone the repo and run `install.py` from inside it.

**GitHub rate limits partway through.** Installing everything is one request per package plus one for the list.
The installer backs off and retries, and if it still gives up, wait a few
minutes and re-run: finished packages are skipped and it resumes.

**A paid step returns nothing.** Check the balance on that account before
assuming the skill is broken. Most of these APIs return an empty result rather
than an error when you are out of credit.
