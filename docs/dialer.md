# The softphone: your own dialer inside DataSift

A starting point for running your own phone system on Twilio, inside DataSift. It is tested end to end,
it starts safe, and it is yours to change.

- A **Call** button beside every phone number in DataSift (a Chrome extension).
- A **phone page** in the browser: no desk phone and no app to install. Mute, hold and warm transfer, and a
  manager can listen in, whisper to the caller or join the call.
- A **single-line power dialer** that works through any DataSift call preset, one record at a time, with
  the caller on the line before the homeowner's phone rings.
- **Every outcome writes back** to the record: the call counter, the phone's status, the record status,
  tags, a call-back task and a note with the recording.
- **Rules before anything rings**: calling hours in the homeowner's time zone, state rules, and your
  account's do-not-call and do-not-market marks.

Code: `src/dialer/` (the app), `extensions/sift-dialer/` (the Chrome extension), `deploy/dialer_up.py`
(the setup), `fly.dialer.toml` (its Fly app).

## What it does

| | smrtPhone / Kixie | This softphone |
|---|---|---|
| Click to call from DataSift | yes | yes: a Call button beside every number (extension) |
| Power dialer | yes (Kixie multi-line) | single line: one call at a time, the caller on the line first |
| Call list | their own lists | any DataSift call preset, every record checked before it rings |
| Outcomes to the CRM | phone status | phone status, record status, tags, lists, a call-back task, a note, the attempt counter |
| Recording | yes | yes, two channels, never in an all-party-consent state |
| Voicemail drop | yes | built, OFF (see Compliance) |
| Hold, warm transfer, listen / whisper / barge | yes | yes (a conference per call) |
| Call-backs ring the caller | yes | yes, then voicemail; missed calls wait on the phone page |
| Texts beside the call | smrtPhone only | with SiftStack's texting agent: the number's text thread, live |
| Hand raises | no | with the texting agent: a texted "interested" lands at the top of every caller's page |
| Calling hours, do-not-call | no | refused before anything rings |

## What you need

- **A Twilio account**, upgraded from trial (a trial account can only call numbers you have verified),
  and one local phone number per caller (Phone Numbers, Buy a number). In Trust Hub, set up your business
  profile and turn on SHAKEN/STIR and CNAM, so your calls show your business name and carry full
  attestation (free).
- **Your DataSift Open API key** (`REISIFT_API_KEY`). The dialer never asks for a DataSift password.
- **A Fly.io account** with `flyctl` signed in (`fly auth login`). The app is a few dollars a month. Any
  host that runs a Docker image with a small disk works; Fly is what the setup script uses.
- **Google Chrome** for each caller.
- **Python 3.12** on your computer, for the setup script.

## Launch it

1. **Get the code and the packages.**
   ```bash
   git clone https://github.com/DataSift-Ty-Personal/SiftStack.git
   cd SiftStack
   python -m pip install -r deploy/requirements-dialer.txt
   ```
2. **Add your settings to `.env`.** `python deploy/settings_check.py --create` makes the file if you do
   not have one yet; it never goes to GitHub. Add these lines with your own values:
   ```
   TWILIO_ACCOUNT_SID=
   TWILIO_AUTH_TOKEN=
   REISIFT_API_KEY=
   DIALER_NUMBERS=8655550100,8655550101
   DIALER_TEST_NUMBERS=8655550199
   DIALER_CALLERS=[{"identity":"casey","name":"Casey","number":"8655550100"},{"identity":"morgan","name":"Morgan","number":"8655550101","role":"manager"}]
   ```
   - The two Twilio values are on the Twilio console's front page.
   - `DIALER_NUMBERS`: the Twilio numbers your callers call from.
   - `DIALER_TEST_NUMBERS`: your own cell. While the dialer is in test mode, it is the only number it
     will dial.
   - `DIALER_CALLERS`: one entry per caller. `identity` is their sign-in name (letters, numbers and
     underscores), `number` is the Twilio number their calls show, and a `manager` can listen in.
   - Not on Eastern time? Add `DIALER_BUSINESS_TZ=America/Chicago` (any time zone name).
3. **Name your app and read the plan.** Everyone on Fly shares one list of app names, so pick your own:
   ```bash
   fly auth login
   python deploy/dialer_up.py --app yourcompany-dialer
   ```
   This changes nothing. It checks the packages, runs the dialer's own tests, checks your keys and the Fly
   sign-in, and lists what it would create.
4. **Build it.**
   ```bash
   python deploy/dialer_up.py --app yourcompany-dialer --commit
   ```
   In your Twilio account it makes a TwiML App and an API key, and points your numbers' incoming calls at
   the dialer, so a homeowner who calls back reaches the caller who dialed them. On Fly it creates the app
   and a 1 GB disk for the call log, sends your settings as secrets, deploys, and waits until the app
   answers. Then it adds your callers and prints each caller's sign-in link. It saves the app name to
   `.env` as `DIALER_FLY_APP`, so later runs need no `--app`, and every step checks first, so running it
   again picks up where it stopped.
5. **Each caller, once.**
   - Open your sign-in link in Chrome. It works once, on that browser. Allow the microphone when the phone
     page asks.
   - Install the extension: open `chrome://extensions`, switch on **Developer mode**, click **Load
     unpacked** and pick the `extensions/sift-dialer` folder.
   - The extension's settings open. Type your dialer's address, `https://yourcompany-dialer.fly.dev`, and
     press **Save** (Chrome asks once). There is no built-in address: until you save yours, a Call button
     opens the settings and sends nothing.
6. **Make a test call.** Open a record in DataSift that has your own cell on it, press its Call button,
   answer, hang up and pick an outcome.

## It starts safe

| Setting | Starts as | What it means |
|---|---|---|
| `DIALER_CALLS` | `test` | only the numbers in `DIALER_TEST_NUMBERS` can be dialed |
| `DIALER_WRITEBACK` | `dry` | outcomes are logged on the dialer; nothing is written to DataSift |
| `DIALER_VM_DROP` | `off` | no recorded voicemails (see Compliance) |
| `DIALER_AMD` | `off` | no answering machine detection |
| `DIALER_RECORD` | `one_party` | calls are recorded, never when the number or the owner is in an all-party-consent state |

Going live, one switch at a time. Each one is a Fly secret, and a secret beats the value in
`fly.dialer.toml`:

1. Make test calls from the phone page and from a Call button in DataSift, then read the call log:
   `fly ssh console -a yourcompany-dialer -C "python -m dialer.cli calls --today"`.
2. `fly secrets set DIALER_WRITEBACK=live -a yourcompany-dialer`. Make one call to a test record and read
   the record in DataSift.
3. `fly secrets set DIALER_CALLS=live -a yourcompany-dialer`. The calling hours and the do-not-call rules
   now decide who rings.

`https://yourcompany-dialer.fly.dev/health` says what the app is doing right now.

## Pairing with the texting agent (optional)

If you also run SiftStack's texting agent (`src/sms_agent`, the README's section 3), the two work as one:

- The phone page shows the number's text thread beside the call.
- A texted "interested" lands at the top of every caller's page, with a Call button.
- A call outcome such as "do not contact" or "wrong number" stops the texts the same way a texted one
  does, and a real conversation pauses the texting agent on that thread.

To connect them, put the texting agent's address in the dialer's `.env` as `DIALER_TEXTING_URL` and run
`python deploy/dialer_up.py --commit` again. On the texting agent, set `SMS_AGENT_DIALER_TOKEN` to the
dialer's `DIALER_TEXTING_TOKEN`, `SMS_AGENT_DIALER_HANDRAISE_TOKEN` to its `DIALER_HANDRAISE_TOKEN` (the
setup made both in `.env`) and `SMS_AGENT_DIALER_URL` to the dialer's address, then deploy it. Both
sides stay off until those are set.

## Making it yours

- **Calling hours**: `DIALER_CALL_HOURS` (default `09:00-19:00`) on `DIALER_BUSINESS_TZ` (default
  `America/New_York`). The legal 8am to 9pm window in the homeowner's own time zone always applies.
- **Dials per number a day**: `DIALER_NUMBER_DIALS_PER_DAY` (default 1).
- **Which presets the power dialer offers**: those whose names contain one of `DIALER_PRESET_WORDS`
  (default `CALL,CALLER QUEUE`).
- **The outcomes and what each one writes**: `src/dialer/dispositions.py`.
- **State rules**: `STATE_RULES` in `src/dialer/rules.py`.
- **The phone page**: `src/dialer/static/`.
- **Your own domain**: set `DIALER_PUBLIC_URL` as a Fly secret. Without it the dialer reads its own app
  name on Fly and answers at `https://<app>.fly.dev`.

After a change, run `python -m dialer.selftest` from `src/` (no network) before you deploy.

## How it is built (and why)

- **Twilio's own open-source SDKs do the hard parts**: the Voice JavaScript SDK (Apache-2.0) in the
  browser, twilio-python (MIT) on the server, libphonenumber (Apache-2.0) for numbers, time zones and
  states. No open-source dialer was mature enough to adopt (the review is below).
- **A conference per call.** The caller's browser joins a conference named for the call; the server
  dials the homeowner into it. That one choice is what makes voicemail drop, hold, transfer and a
  manager listening in possible.
- **The phone lives in a normal tab of the dialer's own site**, not inside the extension. Chrome does not
  show a microphone prompt in an extension side panel or offscreen document, and keeping the phone in the
  dialer's page means the extension holds no keys and never talks to the server: it only passes messages
  between the DataSift tab and the dialer tab, and draws a small call bar on the DataSift page.
- **Its own app.** A deploy of the dialer restarts nothing else, and the reverse. Deploy when nobody is on
  a call: a restart drops a live call's callbacks.

## Compliance (not legal advice; your counsel decides)

The defaults are the conservative ones. Change them only with your counsel's sign-off.

- **Hours**: the house hours (9am to 7pm) on the business clock AND in every time zone the number may be
  in (an area code that straddles a time zone line checks both). The legal 8am to 9pm never moves. A
  number that called in within two hours may be called back outside the house hours.
- **State rules** (`rules.STATE_RULES`): Florida, Oklahoma and Maryland cap an owner at 3 dials in 24
  hours and the power dialer waits for the caller's click there (their autodialer definitions can reach
  a dialer that moves on by itself); Pennsylvania: no Sunday calls; Washington: no recorded voicemail. A
  state reaches a call by the number's area code or the owner's mailing state.
- **Recording**: never when the number or the owner's mailing state requires every party's consent
  (`config.ALL_PARTY_STATES`). `DIALER_RECORD=off` stops it everywhere.
- **Voicemail drop is OFF** (`DIALER_VM_DROP`). A recorded voicemail is a "prerecorded voice" under the
  TCPA, and courts have let claims proceed over agent-triggered drops (2026) and over prerecorded
  house-buying calls (2023). A voicemail the caller speaks live is always fine.
- **The do-not-call registry flag** on a number is honored by default (the gate's `registry_flag`). Some
  2026 cases treat "we buy houses" outreach as telemarketing; `DIALER_GATE={"registry_flag": false}`
  lifts it, which is your counsel's call.
- **One line, the caller on it first**: no abandoned calls, which is what the 3% rule polices.

## Costs (Twilio, US, 2026)

About $0.024 a minute of conversation (outbound $0.014, the browser leg $0.004, the conference $0.0018 per
participant, recording $0.0025), about $0.003 for a dial nobody answers, $1.15 a month a number. One
caller making 300 dials a day, 15% answered at two minutes each, is about $3 a day; two callers over 22
working days come to about $130 a month. The Fly app adds a few dollars a month.

## The open-source review (2026-11-19)

| Piece | License | Verdict |
|---|---|---|
| Twilio Voice JavaScript SDK (@twilio/voice-sdk) | Apache-2.0 | Adopted. Pinned at 2.18.5, hash checked at build. |
| twilio-python | MIT | Adopted. Tokens, TwiML, the REST calls, the webhook signature. |
| libphonenumber (phonenumbers) | Apache-2.0 | Adopted. Numbers, time zones, states. |
| Twilio's own MV3 extension sample (twilio-voice.js /extension) | Apache-2.0 | Read, not used: it runs the phone in an offscreen document, where Chrome shows no microphone prompt. |
| twilio-labs function-templates | MIT | Patterns only (transfer, voicemail, conference). |
| Community Twilio dialers (OpenDialer, open-dialer and others) | MIT, mostly | Rejected: 1 to 16 stars, a few commits each. Their conference and disposition shape matches ours. |
| Frappe CRM telephony | AGPL-3.0 | Read only (AGPL): a real Voice SDK integration with call logs. |
| Chatwoot, Twenty, EspoCRM, SuiteCRM, Odoo | various | Rejected: voice is paid, absent, or needs SIP over WebSocket, which Twilio does not offer. |
| VICIdial, FreeSWITCH, Asterisk, jambonz, Fonoster, Wazo | GPL, MPL, MIT | Rejected for now: running your own phone switch, for multi-line predictive dialing this does not do. |
| Pipecat (voice AI on Twilio Media Streams) | BSD-2 | Later, for live call notes or an AI voicemail detector. |

## Commands

On Fly, run each one as `fly ssh console -a <app> -C "python -m dialer.cli <command>"`.

```
python -m dialer.cli doctor | callers | calls --today
python -m dialer.cli add-caller casey Casey --number 8655550100 [--role manager] [--user <DataSift user uuid>]
python -m dialer.cli link casey          # a new one-time sign-in link
python -m dialer.cli revoke casey        # signs them out everywhere
python -m dialer.cli undo <call id> [--commit]   # put back what a wrong outcome wrote
```

## Tests

`python -m dialer.selftest` (zero network, a fake Twilio and DataSift; also in `pytest tests/test_dialer.py`),
`python -m dialer.ui_check` (the page in a real browser, screenshots at 360 / 768 / 1280),
`python -m dialer.ext_check` (the extension loaded in Chromium against a stand-in DataSift page). The last
two need Playwright's Chromium (`playwright install chromium`). The texting side is in the texting
selftest's `_dialer` part.
