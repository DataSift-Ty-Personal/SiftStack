"""Push the agents brain's secrets from .env into its Fly app. Masked plan by default.

    python deploy/sync_agents_secrets.py              # masked plan, sends nothing
    python deploy/sync_agents_secrets.py --commit     # stage on Fly (applied on next deploy)

DataSift access is the Open API key ONLY. DATASIFT_EMAIL / DATASIFT_PASSWORD are deliberately not
on either list: without them the uploader uses the key, which reaches every route the agents
write (verified 2026-11-03), and no install of this ever needs a person's password.

AGENTS_WEBHOOK_SECRET is generated on first run and appended to .env, because the DataSift
webhook URL embeds it and must not change between runs.

The inbound team (docs/inbound-team.md) rides along once a business profile is set up: a profile in
config/inbound_profile.json is sent as INBOUND_PROFILE_JSON (one line of JSON, which is how the box reads
it), and INBOUND_HOOK_SECRET, the secret path every lead source posts to, is generated and appended to
.env the same way the webhook secret is. The invented example profile is never sent.
"""
from __future__ import annotations

import argparse
import os
import secrets
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sync_ftm_secrets import REPO_ROOT, load_env, mask  # noqa: E402

DEFAULT_APP = "siftstack-agents"     # ours; another install's name comes from AGENTS_FLY_APP (deploy/agents_up.py)

REQUIRED = [
    ("ANTHROPIC_API_KEY", "the team itself: every employee and the Research agent run on Claude"),
    ("AGENTS_WEBHOOK_SECRET", "the secret path DataSift's webhook posts to"),
]
OPTIONAL = [
    # Optional to START (2026-11-29): a new install runs in demo mode without DataSift and connects its
    # records when the key is added; every CRM read and write needs it from then on.
    ("REISIFT_API_KEY", "DataSift Open API key: every CRM read and write (the team runs without your records until it is set)"),
    # 2026-11-23: the install's own company names, set aside in a buyer search (it buys houses too)
    ("AGENTS_OWN_BUYER_NAMES", "your own company names, comma separated, set aside as buyers in a buyer search"),
    # 2026-11-18: on a free box, the stages named here act and spend (the first-to-market texts and the
    # foreclosure research), and the texting app's route that loads a released text batch into Smarter Contact.
    ("AGENTS_LIVE_STAGES", "stage ids that act live on a free box, comma separated"),
    # 2026-11-23: the owner of record becomes the verified decision maker (research write-back and estate_owner_swap)
    ("AGENTS_DP_OWNER_SWAP", "1 lets the research write-back and estate_owner_swap change an owner of record, after the one-record proof"),
    # 2026-11-19: research (every deep prospect) has its own day cap; AGENTS_DAILY_CAP_USD is the team's own work.
    ("AGENTS_RESEARCH_DAILY_CAP_USD", "research's own daily cap, apart from the team's AGENTS_DAILY_CAP_USD (default 25)"),
    ("AGENTS_SC_LOAD_URL", "the texting app's Smarter Contact load route (https://<app>/hooks/scload)"),
    ("AGENTS_SC_LOAD_TOKEN", "the bearer token that route checks (the texting app's SMS_AGENT_SC_LOAD_SECRET)"),
    ("SMARTSKIP_EMAIL", "relatives + phones (live mode)"),
    ("SMARTSKIP_PASSWORD", "relatives + phones (live mode)"),
    ("TRESTLE_API_KEY", "phone scoring and Real Contact"),
    ("TRESTLE_PAID_API_KEY", "phone scoring, paid key"),
    ("TRESTLE_FREE_API_KEY", "phone scoring, free monthly allowance"),
    ("TRESTLE_FREE_LIMIT", "free key monthly cap"),
    ("TRESTLE_FREE_RESET", "free key reset day"),
    ("TRACERFY_API_KEY", "gap-fill for decision makers SmartSkip left phoneless; the autopilot's first retrace source"),
    ("ENFORMION_AP_NAME", "the autopilot's second retrace source (street-anchored person search)"),
    ("ENFORMION_AP_PASSWORD", "the autopilot's second retrace source"),
    ("AUTOPILOT_MAIL_FROM_NAME", "return name on autopilot mail pieces"),
    ("AUTOPILOT_MAIL_FROM_PHONE", "call-back number printed on autopilot mail pieces"),
    ("AUTOPILOT_MAIL_FROM_STREET", "return address on autopilot mail pieces"),
    ("AUTOPILOT_MAIL_FROM_CITY", "return address on autopilot mail pieces"),
    ("AUTOPILOT_MAIL_FROM_STATE", "return address on autopilot mail pieces"),
    ("AUTOPILOT_MAIL_FROM_ZIP", "return address on autopilot mail pieces"),
    ("GOOGLE_STREETVIEW_API_KEY", "the house photo on the property file"),
    ("OPENROUTER_API_KEY", "call recording transcription, and the low-cost research engine"),
    ("SCRAPFLY_KEY", "opens bot-protected obituary, county and court pages for the researcher"),
    # The low-cost research engine (src/agents/research/open_research.py). Off unless
    # AGENTS_RESEARCH_ENGINE=open; without these the Claude researcher runs exactly as before.
    ("AGENTS_RESEARCH_ENGINE", "open = two low-cost research models, cross-checked (default: claude)"),
    ("AGENTS_RESEARCH_MODEL", "low-cost engine: the first researcher"),
    ("AGENTS_RESEARCH_SECOND", "low-cost engine: the second opinion (off = none)"),
    ("AGENTS_RESEARCH_REFEREE", "low-cost engine: settles a disagreement (off = none)"),
    ("AGENTS_ANALYSIS_MODEL", "low-cost engine: the analysis passes (unset = Claude)"),
    ("SERPER_API_KEY", "low-cost engine: web search, about $1 per 1,000"),
    ("SERPAPI_KEY", "low-cost engine: web search fallback (the monthly plan)"),
    ("FIRECRAWL_API_KEY", "low-cost engine: opens pages a plain request cannot"),
    ("SLACK_BOT_TOKEN", "the team's Slack app: post as each employee, in threads"),
    ("SLACK_SIGNING_SECRET", "the team's Slack app: verify what Slack sends in (no secret, no listener)"),
    ("AGENTS_SLACK_CHANNEL", "one Slack channel (its ID, C0...) for the whole team instead of one per employee"),
    ("AGENTS_SLACK_PIPELINE_CHANNEL", "the pipeline channel id: morning digest, live stage results, leads to call now"),
    ("AGENTS_SLACK_ISSUES_CHANNEL", "the issues channel id: anything broken, once a day, in plain words"),
    ("AGENTS_SLACK_SALES_CHANNEL", "the sales channel id: leads to call now, callbacks, appointments, the sales board"),
    ("AGENTS_SLACK_MARKETING_CHANNEL", "the marketing channel id: texts, mail, the agency, the marketing board"),
    ("AGENTS_SLACK_OPS_CHANNEL", "the ops channel id: county data, research, scoring, setup to-dos, the ops board"),
    ("AGENTS_SLACK_DOORKNOCK_CHANNEL", "the door-knock channel id: the foreclosure door list, and every result logged there"),
    ("AGENTS_DOORKNOCK_START", "where door-knock routes start (a street address); `start ...` in the channel also sets it"),
    ("AGENTS_SLACK_LAYOUT", "boards: one edited message per department a day; classic (default): one post per stage run"),
    ("AGENTS_SLACK_VOICE", "ty (default): posts rewritten in Ty's voice; plain: free cleanup only"),
    ("AGENTS_RELAY_SECRET", "the secret path the first-to-market jobs post to instead of #first-to-market"),
    ("SLACK_APP_TOKEN", "the team's Slack app, Socket Mode (xapp-...): hear replies with no signing secret or URL check"),
    ("AGENTS_RELEASERS", "Slack user ids allowed to release a staged batch from the channel (empty: command line only)"),
    ("AGENTS_SLACK_WEBHOOK", "the agents' Slack channel (post-only fallback without the app)"),
    # The code sandbox (src/agents/sandbox.py)
    ("AGENTS_SANDBOX", "0 takes run_python and export_data off every employee (default on)"),
    ("AGENTS_SANDBOX_CPU_S", "code sandbox: CPU seconds one run may use (default 120)"),
    ("AGENTS_SANDBOX_WALL_S", "code sandbox: wall clock for one run, seconds (default 180)"),
    ("AGENTS_SANDBOX_MEM_MB", "code sandbox: memory for one run, MB (default 2048 = the whole machine)"),
    ("AGENTS_SANDBOX_FILE_MB", "code sandbox: largest file one run may write, MB (default 200)"),
    ("AGENTS_SANDBOX_PROCS", "code sandbox: processes one run may hold (default 64)"),
    ("AGENTS_SANDBOX_WORK_MB", "code sandbox: what one run may write in all, MB (default 1024)"),
    ("AGENTS_SANDBOX_OUT_FILES", "code sandbox: files kept from one run (default 20)"),
    ("AGENTS_SANDBOX_OUT_MB", "code sandbox: MB kept from one run (default 50)"),
    ("AGENTS_EXPORT_MAX_ROWS", "export_data: records written by one export (default 2000)"),
    ("AGENTS_EXPORT_DETAIL_MAX", "export_data: records whose list and tag titles one export reads (default 100)"),
    # Scripts from Slack (src/agents/commands.py, workflows/run_script.py)
    ("AGENTS_SCRIPT_TOOLS", "0 takes script_catalog and run_script off every employee (default on)"),
    ("AGENTS_SCRIPT_TIMEOUT_MIN", "run_script: one script's time limit; the brain's one worker waits on it (default 20)"),
    ("AGENTS_SCRIPT_SLACK_CHARS", "run_script: characters of output posted in the thread (default 2500)"),
    ("AGENTS_SCRIPT_LOG_MB", "run_script: full log kept per run, head and tail (default 5)"),
    ("AGENTS_SCRIPT_MAX_FILES", "run_script: files copied from output/ into the run folder (default 20)"),
    ("AGENTS_SCRIPT_FILE_MB", "run_script: largest file copied (default 25)"),
    # The query tools every employee carries (src/agents/query.py)
    ("AGENTS_QUERY_TOOLS", "0 takes the four read-only query tools off every employee (default on)"),
    ("AGENTS_QUERY_USERS", "teammates by first name for the assignee filter: Name=<user uuid>, comma separated"),
    ("AGENTS_QUERY_INDEX_TTL_S", "how long list, tag and preset titles are kept between questions (default 600)"),
    # Roma's comps (src/agents/workflows/quick_screen.py, underwrite.py)
    ("OPENWEBNINJA_API_KEY", "the Zillow sold pull for comp asks in Slack (paid, capped by AGENTS_COMPS_DAILY_USD)"),
    # Roma's MLS offers (src/agents/workflows/mls_offers.py; the engine is src/mls_offers_api.py)
    ("AGENTS_MLS_ADD_MAX", "MLS offers: most shortlisted listings one ask may add to the account (default 0: never adds)"),
    ("AGENTS_MLS_SHORTLIST", "MLS offers: listings read in full when the ask names no number (default 60, at most 150)"),
    ("AGENTS_MLS_ZILLOW_MAX", "MLS offers: Zillow calls an ask with zillow=yes may make (default 60; OPENWEBNINJA_API_KEY)"),
    ("AGENTS_MLS_RUN_CAP_USD", "MLS offers: dollars of Zillow calls one ask may spend (default 2.00)"),
    ("AGENTS_MLS_MONTHS", "MLS offers: how far back investor purchases price the cash offer (default 24)"),
    ("AGENTS_MLS_LIST", "MLS offers: the DataSift list added listings go on (default MLS Offers)"),
    ("AGENTS_MLS_TAG", "MLS offers: the tag added listings get (default MLS Listing)"),
    ("MLS_OFFERS_SENDER", "MLS offers: the name the listing-agent drafts are signed with (default none named)"),
    # Quinn's call coaching and batch QA (src/agents/workflows/call_coaching.py, qa_batch.py)
    ("AGENTS_COACH_RUN_CAP_USD", "call coaching: spend cap for one review pack (default 4.00)"),
    ("AGENTS_COACH_MAX_CALLS", "call coaching: calls graded in one pack (default 16)"),
    ("AGENTS_COACH_ROLES", "call coaching: Name=pipeline pins a caller to one rubric"),
    ("AGENTS_COACH_MODEL", "call coaching: the grading model (default the team model)"),
    ("AGENTS_COACH_EFFORT", "call coaching: grading effort (default high)"),
    ("AGENTS_COACH_GRADE_EST_USD", "call coaching: estimated cost of one grade, for the cap"),
    ("AGENTS_QA_MAX_READS", "batch QA: record reads in one check (default 60)"),
    ("AGENTS_VIDEO_DRY_PAID", "walkthrough video: 1 reads a video (paid) on a dry box too (default 0)"),
    ("AGENTS_MAX_VIDEO_MB", "walkthrough video: largest video taken from Slack (default 500)"),
    ("AGENTS_MAX_LINK_VIDEO_MB", "walkthrough video: largest video taken from a Drive or Dropbox link (default 2000)"),
    ("AGENTS_VIDEO_RUN_CAP_USD", "walkthrough video: dollars one ask may spend (default 1.00)"),
    ("AGENTS_VIDEO_DAILY_USD", "walkthrough video: dollars a day (default 3.00)"),
    ("AGENTS_VIDEO_PRIVATE_ROUTING", "walkthrough video: 1 asks OpenRouter for hosts that keep no data (default 1)"),
    ("AGENTS_KPI_HOOK_SECRET", "KPI sources: the secret in the webhook link a tool like Kixie or a Zap posts to"),
    ("AGENTS_KPI_TITLE", "KPI tracker: the page title and the optional Google Sheet's name (default KPI tracker)"),
    ("AGENTS_KPI_SLACK", "KPI tracker: edit (one Slack message a day, edited in place), posts, or off"),
    ("AGENTS_KPI_SHEET_ID", "KPI tracker, optional Google Sheet: write this sheet instead of making one"),
    ("AGENTS_KPI_SHEET_SHARE", "KPI tracker, optional Google Sheet: emails to share it with (email=writer for an editor)"),
    ("AGENTS_GOOGLE_SA_JSON", "KPI tracker, optional Google Sheet: a service account key, base64 of the JSON file"),
    ("AGENTS_GOOGLE_CLIENT_ID", "KPI tracker, optional Google Sheet: OAuth client id"),
    ("AGENTS_GOOGLE_CLIENT_SECRET", "KPI tracker, optional Google Sheet: OAuth client secret"),
    ("AGENTS_GOOGLE_REFRESH_TOKEN", "KPI tracker, optional Google Sheet: OAuth refresh token (kpisinks oauth prints it)"),
    ("AGENTS_DEALS_GOOGLE_CLIENT_ID", "deal sheets (publish_sheet): OAuth client id, its own so the KPI Sheet stays off"),
    ("AGENTS_DEALS_GOOGLE_CLIENT_SECRET", "deal sheets (publish_sheet): OAuth client secret"),
    ("AGENTS_DEALS_GOOGLE_REFRESH_TOKEN", "deal sheets (publish_sheet): OAuth refresh token, spreadsheets + drive.file"),
    ("AGENTS_DEALS_SHEET_SHARE", "deal sheets: emails each new Sheet is shared with (email=writer for an editor)"),
    ("AGENTS_DEALS_SHEET_FOLDER", "deal sheets: the Drive folder name (default SiftStack Deals)"),
    # Cold email (src/cold_email), run by the brain's cold_email_* stages since 2026-11-20. Its hand raises go to
    # the TEXT LEADS channel, the same one the texting app's use (Ty, 2026-11-16), never the brain's channels.
    ("INSTANTLY_API_KEY", "cold email: the Instantly workspace (replies, the campaign, the inboxes)"),
    ("ZEROBOUNCE_API_KEY", "cold email: checks every address before it is loaded (Verify+), prepaid credits"),
    ("SMS_AGENT_SLACK_WEBHOOK", "cold email: the text leads channel a hand raise is posted to"),
    ("SMS_AGENT_HANDOFF_NAME", "cold email: who a hand raise is handed to (default Emerson)"),
    ("SMS_AGENT_HAND_RAISE_NEW_LEAD", "cold email: 1 sets New Lead on an interested reply, as the texting side does (default off)"),
    ("COLD_EMAIL_SLACK_WEBHOOK", "cold email: a channel of its own for hand raises instead of the text leads one"),
    ("COLD_EMAIL_HANDOFF_NAME", "cold email: who its hand raises go to, if not the texting side's person"),
    ("COLD_EMAIL_HAND_RAISE_NEW_LEAD", "cold email: its own New Lead switch, if not the texting side's"),
    ("COLD_EMAIL_ADDRESS", "cold email: the postal address line under the signature (a PO box)"),
    ("COLD_EMAIL_STATE_DIR", "cold email: its state folder (default /data/cold_email on the box)"),
    ("COLD_EMAIL_INSTALL", "cold email: this install's name in home.json (default the Fly app's name)"),
    # The inbound team (2026-12-04, docs/inbound-team.md). Every name is optional: a missing one is named
    # by inbound_doctor and the stage that needs it, and nothing is forced.
    ("INBOUND_PROFILE_JSON", "inbound: the business profile as JSON (else /data/inbound/profile.json on the box)"),
    ("INBOUND_HOOK_SECRET", "inbound: the secret path a site form, a Meta lead ad, a Google lead form or a call tracker posts to"),
    ("INBOUND_GOOGLE_FORM_KEY", "inbound: the key a Google Ads lead form sends with each lead; refused when it does not match"),
    ("INBOUND_HOOK_MAX_BYTES", "inbound: the largest lead delivery the hook takes (default 131072)"),
    ("INBOUND_GOOGLE_CLIENT_ID", "inbound: Google sign-in for Business Profile, Search Console and Ads (deploy/inbound_google_connect.py)"),
    ("INBOUND_GOOGLE_CLIENT_SECRET", "inbound: the Google sign-in's client secret"),
    ("INBOUND_GOOGLE_REFRESH_TOKEN", "inbound: the Google sign-in's refresh token"),
    ("INBOUND_GSC_SITE", "inbound: the Search Console property (else the profile's business.gsc_site)"),
    ("INBOUND_SERPAPI_DAILY", "inbound: SerpApi searches a day across the team (default 400)"),
    ("INBOUND_DAILY_USD", "inbound: the team's own spend cap a day (default 10)"),
    ("INBOUND_SEED_DAILY_USD", "inbound: the seller seed trace's own spend cap a day, apart from the team's (default 50)"),
    ("DATAFORSEO_LOGIN", "inbound: DataForSEO API login (map gap, keyword map, rivals' links, authority); without it each falls back to its free path"),
    ("DATAFORSEO_PASSWORD", "inbound: DataForSEO API password (the dashboard's API Access page, not the account's sign-in)"),
    ("INBOUND_DATAFORSEO_DAILY_USD", "inbound: DataForSEO dollars a day, inside INBOUND_DAILY_USD (default 5)"),
    ("KEYWORD_MAP_MAX_USD", "inbound: the keyword map's DataForSEO limit a run, in dollars (default 1.00)"),
    ("INBOUND_DRAFTS", "inbound: off turns model drafting off; every draft falls back to its template"),
    ("INBOUND_DRAFT_MODEL", "inbound: the drafting model (default from src/model_registry.py)"),
    ("INBOUND_AIVIS_MODEL", "inbound: the web-searching model the AI answers check asks (default from src/model_registry.py)"),
    ("INBOUND_ARTICLE_MAX_USD", "inbound: one article's cap in dollars, research and model together (default 0.50)"),
    ("INBOUND_ARTICLE_MODEL", "inbound: overrides the article writer's model (default the model file's inbound_articles job)"),
    ("INBOUND_SPEND_WHEN_DRY", "inbound: 1 lets the team search inside its own caps on a dry or free box (default off)"),
    ("INBOUND_PAGESPEED", "inbound: off skips PageSpeed in a landing page check (default on)"),
    ("INBOUND_PAGE_DRAFT_CRAWL", "inbound: place pages page_draft reads to hold a new draft against (default 15, 0 off)"),
    ("INBOUND_STORY_CONSENT_TAG", "inbound: the record tag for a seller's written permission for a story (default Story Permission)"),
    ("INBOUND_WP_URL", "inbound: the business's WordPress site; with the user and app password, video_blog stages a draft (never published) for a person to release"),
    ("INBOUND_WP_USER", "inbound: the WordPress user the drafts are saved as"),
    ("INBOUND_WP_APP_PASSWORD", "inbound: that user's WordPress application password (Users, Profile, Application Passwords)"),
    ("INBOUND_LINK_ACCOUNTS", "inbound: the Instantly inboxes link outreach sends from, comma list, kept apart from the homeowner campaign (else the profile's links.sending_accounts)"),
    ("INBOUND_LINK_SENDER", "inbound: the full name of the real person who signs link outreach (else the profile's links.sender_name)"),
    ("PAGESPEED_API_KEY", "inbound: PageSpeed Insights key (optional; keyless works at a low rate)"),
    ("GOOGLE_ADS_DEVELOPER_TOKEN", "inbound: Google Ads API developer token (required for Google Ads reads and the negative keyword release; conversions go through the Data Manager API and need none)"),
    ("INBOUND_GOOGLE_UPLOAD", "inbound: how conversions reach Google: data_manager (default) or ads_api (only an account on Google's allowlist)"),
    ("GOOGLE_ADS_LOGIN_CUSTOMER_ID", "inbound: Google Ads manager account id"),
    ("GOOGLE_ADS_CUSTOMER_ID", "inbound: the Google Ads account when the profile has no ads.google_customer_id"),
    ("GOOGLE_ADS_API_VERSION", "inbound: Google Ads API version (default v24)"),
    ("META_ACCESS_TOKEN", "inbound: Meta system user token (ads_read, leads_retrieval, ads_management)"),
    ("META_APP_ID", "inbound: Meta app id (the token's expiry check)"),
    ("META_APP_SECRET", "inbound: Meta app secret (appsecret_proof and the lead webhook's signature)"),
    ("META_VERIFY_TOKEN", "inbound: Meta's leadgen webhook subscription check (defaults to INBOUND_HOOK_SECRET)"),
    ("META_LEAD_EVENT_SOURCE", "inbound: the CRM's name in a Meta CRM event's lead_event_source (default SiftStack)"),
    ("META_GRAPH_VERSION", "inbound: Meta Graph API version (default v23.0)"),
    ("META_RETRIES", "inbound: Meta rate-limit retries (default 3)"),
    ("META_MAX_WAIT_S", "inbound: the longest Meta rate-limit wait (default 60)"),
    ("APIFY_TOKEN", "inbound: Meta Ad Library reads for competitor ads"),
    ("INBOUND_APIFY_USD_PER_AD", "inbound: spend estimate per Ad Library ad read (default 0.006)"),
    ("COMPETITOR_ADS_MAX_SEARCHES", "inbound: SerpApi searches a competitor ads run (default 8)"),
    ("COMPETITOR_ADS_MAP_SIZE", "inbound: map pack competitors read (default 5)"),
    ("COMPETITOR_ADS_META_MAX", "inbound: competitors read in the Ad Library (default 3)"),
    ("COMPETITOR_ADS_META_ADS", "inbound: ads read per competitor (default 30)"),
    ("SLACK_WEBHOOK_URL", "fallback Slack channel"),
]


def ensure_webhook_secret(env_file: Path, env: dict) -> None:
    if env.get("AGENTS_WEBHOOK_SECRET"):
        return
    value = secrets.token_urlsafe(24)
    with env_file.open("a", encoding="utf-8") as f:
        f.write("\n# agents brain: secret path for DataSift webhooks (generated)\nAGENTS_WEBHOOK_SECRET=%s\n" % value)
    env["AGENTS_WEBHOOK_SECRET"] = value
    print("generated AGENTS_WEBHOOK_SECRET and appended it to %s" % env_file)


def inbound_profile(env: dict, repo: Path = REPO_ROOT) -> tuple[str, str]:
    """(the profile as one line of JSON, where it came from), or ("", why there is none). INBOUND_PROFILE_JSON
    already in .env wins; then config/inbound_profile.json. A profile with no business name, the invented
    example, or JSON that does not read is refused, with the reason."""
    import json
    raw, where = (env.get("INBOUND_PROFILE_JSON") or "").strip(), "INBOUND_PROFILE_JSON in .env"
    if not raw:
        f = repo / "config" / "inbound_profile.json"
        if not f.exists():
            return "", "no business profile (copy team/inbound_profile.example.json to config/inbound_profile.json)"
        raw, where = f.read_text(encoding="utf-8"), "config/inbound_profile.json"
    try:
        prof = json.loads(raw)
    except ValueError as exc:
        return "", "the profile in %s is not valid JSON (%s)" % (where, str(exc)[:80])
    b = (prof.get("business") or {}) if isinstance(prof, dict) else {}
    if b.get("example"):
        return "", "the profile in %s is the invented example business, so it is not sent" % where
    if not str(b.get("name") or "").strip():
        return "", "the profile in %s has no business.name" % where
    return json.dumps(prof, separators=(",", ":"), ensure_ascii=False), where


def ensure_inbound_hook_secret(env_file: Path, env: dict) -> bool:
    """Make the lead hook's secret path once, like AGENTS_WEBHOOK_SECRET: every lead source posts to
    /hooks/inbound/<it>/<source>, so it must not change between runs. True when it was just made."""
    if env.get("INBOUND_HOOK_SECRET"):
        return False
    value = secrets.token_urlsafe(24)
    with env_file.open("a", encoding="utf-8") as f:
        f.write("\n# inbound team: secret path every lead source posts to (generated)\nINBOUND_HOOK_SECRET=%s\n" % value)
    env["INBOUND_HOOK_SECRET"] = value
    print("generated INBOUND_HOOK_SECRET and appended it to %s" % env_file)
    return True


def main() -> int:
    ap = argparse.ArgumentParser(description="Sync agents secrets from .env into Fly")
    ap.add_argument("--app", default="", help="the Fly app (default: AGENTS_FLY_APP from .env, else %s)" % DEFAULT_APP)
    ap.add_argument("--env-file", default=str(REPO_ROOT / ".env"))
    ap.add_argument("--commit", action="store_true")
    ap.add_argument("--exclude", action="append", default=[],
                    help="an optional name NOT to send even though .env holds it (repeatable). The first deploy "
                         "leaves the Slack names out so a brain in plan mode posts nowhere until its own channel exists.")
    args = ap.parse_args()
    env_file = Path(args.env_file)
    env = load_env(env_file)
    args.app = (args.app or os.environ.get("AGENTS_FLY_APP") or env.get("AGENTS_FLY_APP") or DEFAULT_APP).strip()
    for key, _ in REQUIRED + OPTIONAL:
        if os.environ.get(key):
            env[key] = os.environ[key]
    required_names = {k for k, _ in REQUIRED}
    for key in args.exclude:
        if key in required_names:
            print("%s is required and cannot be excluded." % key)
            return 2
        if env.pop(key, None) is not None:
            print("excluded (not sent): %s" % key)
    ensure_webhook_secret(env_file, env)
    if "INBOUND_PROFILE_JSON" not in args.exclude:
        prof, where = inbound_profile(env)
        if prof:
            if not env.get("INBOUND_PROFILE_JSON"):
                env["INBOUND_PROFILE_JSON"] = prof
                print("inbound team: the business profile in %s goes as INBOUND_PROFILE_JSON" % where)
            if "INBOUND_HOOK_SECRET" not in args.exclude:
                ensure_inbound_hook_secret(env_file, env)
        else:
            print("inbound team: not set up (%s)" % where)

    send, missing = {}, []
    print("\nagents secrets -> Fly app '%s'\n" % args.app)
    for title, rows, required in (("required", REQUIRED, True), ("optional", OPTIONAL, False)):
        print(title + ":")
        for key, why in rows:
            val = env.get(key, "")
            if val:
                send[key] = val
                print("  [OK  ] %-26s %-28s %s" % (key, mask(val), why))
            else:
                (missing.append(key) if required else None)
                print("  [%s] %-26s %-28s %s" % ("MISS" if required else " -  ", key, "", why))
    if missing:
        print("\nBLOCKED: missing %s. Nothing sent.\n" % ", ".join(missing))
        return 2
    if not args.commit:
        print("\nDRY RUN. %d secrets would be staged. Re-run with --commit.\n" % len(send))
        return 0
    cmd = ["fly", "secrets", "set", "-a", args.app, "--stage"] + ["%s=%s" % kv for kv in send.items()]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    except FileNotFoundError:
        print("flyctl not found on PATH.")
        return 1

    def scrub(text: str) -> str:
        for v in send.values():
            text = text.replace(v, "***") if v else text
        return text

    print(scrub(proc.stdout if proc.returncode == 0 else (proc.stderr or proc.stdout)))
    if proc.returncode == 0:
        print("Staged. Apply with:  fly deploy -c fly.agents.toml -a %s\n" % args.app)
    return proc.returncode


if __name__ == "__main__":
    sys.exit(main())
