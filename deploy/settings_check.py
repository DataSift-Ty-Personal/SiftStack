"""Which settings your team has, without ever printing one. Read-only unless --create.

    python deploy/settings_check.py            # every setting: set (masked), empty, or still the example text
    python deploy/settings_check.py --create   # make .env from .env.example when there is none (never overwrites)
    python deploy/settings_check.py --json     # the same, for a script

The settings file is .env in this folder. It never goes to GitHub (.gitignore keeps it out) and this check
says so. Your team reaches DataSift with the Open API key only: no DataSift email or password is ever needed,
and this check tells you to delete them if your file has them.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from sync_ftm_secrets import load_env, mask  # noqa: E402

# (group, [(name, what it is for)]). "start" keys are needed before the team can be deployed.
GROUPS = [
    ("To start your team", [
        ("ANTHROPIC_API_KEY", "your Claude API key: every employee runs on it"),
    ]),
    ("Slack, where you talk to your team", [
        ("SLACK_BOT_TOKEN", "the Slack app's Bot User OAuth Token (xoxb-...)"),
        ("SLACK_APP_TOKEN", "the app-level token for Socket Mode (xapp-...); or the signing secret below"),
        ("SLACK_SIGNING_SECRET", "only if your Slack app uses a web address instead of Socket Mode"),
        ("AGENTS_SLACK_CHANNEL", "optional: one channel's ID (C0...) for the whole team"),
    ]),
    ("DataSift, your records", [
        ("REISIFT_API_KEY", "your DataSift Open API key: the team reads and writes your records with it"),
    ]),
    ("Made for you", [
        ("AGENTS_FLY_APP", "your team's Fly app name (the starter prompt saves it)"),
        ("AGENTS_WEBHOOK_SECRET", "the private path DataSift's webhook uses (made on the first key sync)"),
    ]),
    ("Optional: research, skip trace and phone scoring", [
        ("OPENROUTER_API_KEY", "low-cost research models and call transcription"),
        ("SERPAPI_KEY", "web search for research"),
        ("SERPER_API_KEY", "web search for research, the cheaper route"),
        ("FIRECRAWL_API_KEY", "opens web pages a plain request cannot"),
        ("SCRAPFLY_KEY", "opens bot-protected county and obituary pages"),
        ("SMARTSKIP_EMAIL", "SmartSkip: relatives and their phones"),
        ("SMARTSKIP_PASSWORD", "SmartSkip: relatives and their phones"),
        ("TRACERFY_API_KEY", "a second skip trace source"),
        ("TRESTLE_API_KEY", "phone scoring (which numbers to dial first)"),
        ("ENFORMION_AP_NAME", "person and business search"),
        ("ENFORMION_AP_PASSWORD", "person and business search"),
        ("OPENWEBNINJA_API_KEY", "Zillow data for comps and property facts"),
        ("GOOGLE_STREETVIEW_API_KEY", "the house photo on a property file"),
    ]),
    ("Optional: the softphone, your own dialer (docs/dialer.md)", [
        ("TWILIO_ACCOUNT_SID", "your Twilio account (the console's front page)"),
        ("TWILIO_AUTH_TOKEN", "your Twilio account (the console's front page)"),
        ("DIALER_FLY_APP", "your dialer's Fly app name (the dialer setup saves it)"),
        ("DIALER_NUMBERS", "the Twilio numbers your callers call from"),
        ("DIALER_TEST_NUMBERS", "your own cell: in test mode the only number the dialer dials"),
        ("DIALER_CALLERS", "who signs in to the phone page (one entry per caller)"),
    ]),
]
START = ("ANTHROPIC_API_KEY",)
NEVER = ("DATASIFT_EMAIL", "DATASIFT_PASSWORD")
# Example text left in place reads as set to a script, so it is called out instead.
PLACEHOLDER = re.compile(r"your[_-]|_here\b|example\.com|YOUR/|^sk-ant-api03-your|^fc-your|^scp-live-your|"
                         r"^apify_api_your|generate_a_long_random_string", re.I)


def state(value: str) -> str:
    if not value:
        return "empty"
    if PLACEHOLDER.search(value):
        return "example text"
    return "set"


def git_state(path: Path) -> tuple[bool | None, bool | None]:
    """(ignored by .gitignore, tracked by git); None when git cannot tell (no git, not a checkout)."""
    def run(*args: str) -> int | None:
        try:
            return subprocess.run(["git", *args], cwd=REPO, capture_output=True, timeout=20).returncode
        except (OSError, subprocess.SubprocessError):
            return None
    ignored = run("check-ignore", "-q", str(path.name))
    tracked = run("ls-files", "--error-unmatch", str(path.name))
    return (None if ignored is None or ignored > 1 else ignored == 0), (None if tracked is None else tracked == 0)


def report(env_path: Path) -> dict:
    env = load_env(env_path)
    known = {name for _, rows in GROUPS for name, _ in rows}
    groups = []
    for title, rows in GROUPS:
        groups.append({"group": title, "settings": [
            {"name": n, "for": why, "state": state(env.get(n, "")),
             "shown": mask(env[n]) if state(env.get(n, "")) == "set" else ""} for n, why in rows]})
    other = sorted(k for k, v in env.items() if k not in known and k not in NEVER and v)
    ignored, tracked = git_state(env_path)
    slack_hears = bool(env.get("SLACK_APP_TOKEN") or env.get("SLACK_SIGNING_SECRET"))
    return {
        "file": str(env_path), "exists": env_path.exists(), "groups": groups,
        "missing_to_start": [n for n in START if state(env.get(n, "")) != "set"],
        "slack_ready": bool(env.get("SLACK_BOT_TOKEN")) and slack_hears,
        "datasift_connected": state(env.get("REISIFT_API_KEY", "")) == "set",
        "remove": [n for n in NEVER if env.get(n)],
        "other_set": other, "git_ignored": ignored, "git_tracked": tracked,
    }


def create(env_path: Path, example: Path) -> str:
    if env_path.exists():
        return "kept: %s already exists, nothing overwritten" % env_path.name
    if not example.exists():
        return "no %s to copy from" % example.name
    shutil.copyfile(example, env_path)
    return "made %s from %s: put your keys in it (never in a chat)" % (env_path.name, example.name)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Which settings your team has, without printing any")
    ap.add_argument("--create", action="store_true", help="make .env from .env.example if it does not exist")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--env-file", default=str(REPO / ".env"))
    a = ap.parse_args(argv)
    env_path = Path(a.env_file)
    made = create(env_path, REPO / ".env.example") if a.create else ""
    r = report(env_path)
    if a.json:
        print(json.dumps({**r, "created": made}, indent=1))
        return 0
    if made:
        print(made + "\n")
    if not r["exists"]:
        print("No settings file yet (%s). Make one with: python deploy/settings_check.py --create\n" % env_path.name)
        return 0
    for g in r["groups"]:
        print(g["group"])
        for s in g["settings"]:
            print("  %-26s %-13s %-14s %s" % (s["name"], s["state"], s["shown"], s["for"]))
        print()
    if r["other_set"]:
        print("Also set in your file: %s\n" % ", ".join(r["other_set"]))
    if r["remove"]:
        print("Delete these lines from your settings file: %s. Your team never needs a DataSift email or\n"
              "password; it reaches DataSift with your Open API key only.\n" % ", ".join(r["remove"]))
    print("Ready to start your team: %s" % ("yes" if not r["missing_to_start"] else
                                           "not yet, missing " + ", ".join(r["missing_to_start"])))
    print("Slack: %s" % ("ready" if r["slack_ready"] else "not yet (the bot token, plus the app-level token or signing secret)"))
    print("DataSift: %s" % ("connected" if r["datasift_connected"] else "not yet (your team runs without your records until then)"))
    if r["git_tracked"]:
        print("WARNING: %s is tracked by git and could reach GitHub. Untrack it: git rm --cached %s" % (
            env_path.name, env_path.name))
    elif r["git_ignored"] is True:
        print("GitHub: %s stays on this computer (.gitignore keeps it out)" % env_path.name)
    elif r["git_ignored"] is False:
        print("WARNING: %s is not in .gitignore. Add a line reading .env to .gitignore" % env_path.name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
