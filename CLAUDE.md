# CLAUDE.md: your AI team's folder

This folder is SiftStack: a four-person AI team that helps run a real estate investing business on DataSift.ai, and the library of skills it works from. It is the AI Operator Bootcamp's starter folder and the public GitHub repo at the same time. A copy made with `git clone` stays linked, so every fix we publish can be pulled in later.

The person you are working with is usually an operator, not a developer. Changing code? Read `docs/developer-guide.md` first. Everything below is about using the folder.

## How to work with the person here

- **Plain words.** No file names, code or commands in your answers unless they ask. Say what you will do, why, and which steps need them.
- **Plan first.** Show the plan and change nothing until they say go. In Plan mode, never change anything.
- **Ask before** anything that creates or deploys on Fly, sends keys anywhere, writes to DataSift, spends money, texts, mails or emails a person, or deletes a file.
- **Keys never go in a chat.** They live in `.env` on this computer and in the Fly app's secret store, nowhere else. Never print one. When a key is needed, open `.env` and let them paste it in themselves. `python deploy/settings_check.py` says which keys are set without printing any.
- **DataSift is reached with the Open API key only** (`REISIFT_API_KEY`). Never ask for, store or use a DataSift email, password, browser token or cookie. If `.env` holds `DATASIFT_EMAIL` or `DATASIFT_PASSWORD`, tell them to delete those lines.
- **One step at a time,** and say what changed in a sentence or two. When something fails, say what failed in plain words and what you need from them, all in one list.

## What is in the folder

| Part | Where | What it is |
| --- | --- | --- |
| The roster | `team/roster.yaml` | Who is on the team, the skills each one has, the workflows each one owns. `team/TEAM.md` is the readable copy, rebuilt with `python src/agents/cli.py team` after any edit |
| The briefs | `team/analysis/CLAUDE.md`, `research`, `sales`, `ops` | How each employee works and replies. Every rule came from a real mistake |
| The skills | `skills/` | The playbooks the team follows. An employee uses the ones its roster entry lists |
| The playbook | `team/autopilot.yaml` | The jobs the team runs on a schedule. Every job ships in plan mode |
| The settings file | `.env` (made from `.env.example`) | Your keys. It never goes to GitHub |

The team: **Atlas** (analysis) finds the data and the market, **Diggs** (research) finds the people and the numbers that reach them, **Roma** (sales) runs the numbers on a deal, **Quinn** (operations) keeps the machine honest: the morning readout, quality checks before anything goes out, KPIs, call coaching. Names can change; the jobs stay.

Also here: `src/agents/` (the team's code), `deploy/` (setup scripts), `docs/` (guides), `fly.agents.toml` (the team's Fly app) and `docs/lessons-learned.md` (what broke and how it was fixed).

## Demo, plan, live

The team lives on Fly, a computer in the cloud that never turns off. It is always in one of three modes; `https://<app>.fly.dev/health` shows which (`mode`).

1. **Demo** (`AGENTS_MODE=demo`, where every new install starts). The team answers in Slack and works dry: it writes nothing to DataSift, sends nothing, and spends only the Claude time a question costs. Nothing runs on its own.
2. **Plan** (`AGENTS_MODE=dry`). Every job in the playbook runs on its schedule and reports in Slack what it would do and what it would cost, without doing it. To move there: `fly secrets set AGENTS_MODE=dry -a <app>`.
3. **Live, one job at a time.** Set that job's `mode:` to `"live"` in `team/autopilot.yaml`, set `AGENTS_MODE=free` (a live job that spends nothing acts; everything else stays dry), then deploy: `fly deploy -c fly.agents.toml -a <app>`. A job that spends money also needs its id in `AGENTS_LIVE_STAGES` (a comma list, set with `fly secrets set`). `AGENTS_MODE=live` turns on everything marked live, the workflows included: only when they ask for it.

Free jobs first, then the ones that cost money, then outreach (texts and mail) last. Before anything spends, cap it: `AGENTS_DAILY_CAP_USD` (the team's own work, default $25 a day), `AGENTS_RESEARCH_DAILY_CAP_USD` (research), and a monthly limit on the Claude key at console.anthropic.com. Nothing that texts, mails or emails a homeowner goes out until a named person releases it.

## Setting up the team (the starter prompt)

When they ask you to set up their team on Fly, walk this order, showing the plan first:

1. **Packages:** `python -m pip install -r deploy/requirements-agents.txt` (Python 3.12).
2. **Settings:** `python deploy/settings_check.py --create` makes `.env`. They paste their Claude key (`ANTHROPIC_API_KEY`, needed). Slack's two values and the DataSift key can come later.
3. **Fly:** `flyctl` installed and signed in (`fly auth login` opens their browser).
4. **A name:** ask them for their team's app name: lowercase letters, numbers and dashes, and theirs (for example `smithhomes-ai-team`). Everyone on Fly shares one list of names; `siftstack-agents` is ours.
5. **The dry run:** `python deploy/agents_up.py --app <name>`. It changes nothing. Report what it found in plain words, everything missing in one list.
6. **Build, after their yes:** `python deploy/agents_up.py --app <name> --commit`. It creates the app and its storage, sends the keys, deploys, and waits until the team is alive (5 to 10 minutes). It saves the name to `.env`, so later runs need no `--app`.
7. **Their two clicks.** Slack: if there is no app yet, the run prints a one-click link; they install the app and put `SLACK_BOT_TOKEN` and `SLACK_APP_TOKEN` in `.env` themselves. DataSift: a Super Admin or Sensei adds the webhook in the DataSift app (Settings, Integrations, Webhooks, Add Webhook) with the name and address the run prints, then presses Test. Then run the same command again.
8. **Hello:** the rerun has all four introduce themselves in Slack. Every rerun picks up where the last one stopped.

The Slack app can be made before the team exists: `python src/agents/cli.py slack-manifest --socket` prints the link and where each value lives in Slack.

## Keys

- **Two homes:** `.env` here (`.gitignore` keeps it off GitHub) and the app's secret store on Fly. `python deploy/sync_agents_secrets.py --commit` sends what the team needs; a deploy applies it.
- **Swapping a key:** they put the new key in `.env`; you sync and deploy, check `/health` and ask the team one question in Slack; only then do they delete the old key.
- **Checking for leaks:** search the folder (never `.env` itself) for key-shaped text (`sk-ant-`, `xoxb-`, `xapp-`, long random strings) and report the file and line, never the value.

## Getting updates

"Pull the latest updates" means `git pull`. `.env` is never touched. If the pull stops on their own edits (a renamed employee, a job they turned on), keep their settings and take the update for everything else; ask when unsure. Then deploy so the team runs the new code, and summarize what changed from `docs/lessons-learned.md`.

## Common asks

- **Rename an employee:** `display_name` in `team/roster.yaml`, then `python src/agents/cli.py team`, then deploy.
- **Give an employee a skill:** add the skill's folder name to its `skills:` list, rebuild `TEAM.md`, deploy. "Which agent should own each skill?" means read every skill and sort them by job, flagging any no one owns.
- **Build a skill:** a folder `skills/<name>/` with a `SKILL.md` that says what goes in, the steps, what comes out and how to tell it worked. Test it on five real cases in a fresh chat, and every miss goes back into the skill.
- **Add a team member:** a roster entry (an id, a display name, a channel, skills, the workflows it owns), a brief at `team/<id>/CLAUDE.md`, its Slack channel, then rebuild and deploy.
- **Install every skill in Claude Code itself:** `/plugin marketplace add DataSift-Ty-Personal/SiftStack`, then `/plugin install siftstack-all@siftstack`; turn on auto-update under `/plugin`, Marketplaces.
- **Their county's best lists and first-to-market sources** (do this as soon as they name their counties, before any chain): `python src/county_playbook.py save --county "Knox, TN"` saves the County List Playbook for that county: the lists to pull in order (Doors per Deal), the record types only the county can give them, and the offices and links where each record publishes first. It needs no key: a copy of every U.S. county ships in `data/county_playbook/`, and the live page is read first when it can be. Then `python src/county_playbook.py check --county "Knox, TN"` opens each source link once. Read `playbook.md` back to them in plain words; `ftm_research.md` is the research list the first-to-market chain works through. A source marked "verify locally" is not confirmed until someone reads a recent record from it. Guide: `docs/county-playbook.md`.
- **Connect DataSift:** they paste the Open API key into `.env`; you sync and deploy. Prove it with one record: a dry run first, their yes, write one test record, read it back field by field, then delete it.
- **The account's structure** (presets, lists, tags, custom fields, sequences): the `account-blueprint` skill copies ours (`python src/clone_account.py`, plan first). The playbook's jobs find their presets by title, so `python src/agents/cli.py autopilot check --live` should pass before plan mode.
- **What is the team doing:** `/health`, or `fly ssh console -a <app> -C "python /app/src/agents/cli.py status"` for the mode, today's spend and the last ten tasks.
- **The softphone** (calling from DataSift through their own Twilio account): follow `docs/dialer.md`. Its own app name, plan first: `python deploy/dialer_up.py --app <name>` changes nothing; `--commit` after their yes. It starts in test mode, dialing only the numbers in `DIALER_TEST_NUMBERS`, and writes nothing to DataSift until they switch that on.

## Rules that keep an account safe

- One record first, then the batch, and read back what you wrote: a success status is not proof.
- A filter counts only when it changes the count; DataSift and SiftMap ignore keys they do not know.
- Zero results is a finding to explain, never a quiet success.
- Never invent a name, number or fact. A value with no source is Unknown, because a wrong name or number reaches a real person.
- No em dash or en dash characters anywhere; number ranges use a plain hyphen.
- This repo is public: never commit `.env`, `output/`, keys, recordings or seller data.
