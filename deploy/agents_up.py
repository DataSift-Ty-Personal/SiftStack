"""One command from an account to a working AI team on Fly. Dry by default: the plan changes nothing.

    python deploy/agents_up.py --app acme-team               # preflight + the plan
    python deploy/agents_up.py --app acme-team --commit      # create, sync, deploy, wire, verify
    python deploy/agents_up.py --app acme-team --region iad --commit

Fly app names are shared by everyone on Fly, so a new install names its own (--app); the name is saved
to .env as AGENTS_FLY_APP, and later runs (and deploy/sync_agents_secrets.py) read it from there.

Every step checks first and skips itself when it is already done, so a rerun picks up exactly where
the last one stopped (the Slack step deliberately stops the first run: see step 7).

  1 preflight  the team's packages installed, roster valid and TEAM.md current, selftest green,
               the Claude key present, flyctl signed in
  2 app        fly apps create <app>
  3 volume     fly volumes create agents_data (the queue, the ledger, sessions, workspaces)
  4 secrets    deploy/sync_agents_secrets.py --commit (+ AGENTS_PUBLIC_URL for your app name)
  5 deploy     fly deploy -c fly.agents.toml -a <app>
  6 health     GET /health until the worker reports alive (a new install reports demo mode)
  7 slack      no Slack app yet: prints the one-click create link (Socket Mode, so no web address
               to check); put the bot token and the app-level token in .env and rerun. A signing
               secret instead of the app-level token works too.
  8 datasift   setup-datasift: the webhook is made in the DataSift app (an app-only operation per
               developers.datasift.ai), so this prints the URL and steps and waits for DataSift's
               own Test delivery to reach the brain; --staff-api wires our own accounts by API
  9 inbound    only once a business profile is set up (config/inbound_profile.json): the secret sync
               carries it to the box and makes INBOUND_HOOK_SECRET (the lead hook's path), and
               src/inbound_team.py setup makes the list Inbound, its tags and the lead fields on your
               DataSift key (reads only in a plan; --commit makes what is missing)
 10 hello      POST /team/hello/<secret>: the team introduces itself in #<team channel>

Keys: an Anthropic key to start. The DataSift Open API key connects your records whenever you add
it (the team runs without it until then). No DataSift password is ever read or sent. The .env
FLY_API_TOKEN, if you have one, is scoped to one app and cannot create apps; sign in with `fly auth login`.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO / "deploy"))

from sync_ftm_secrets import load_env, mask  # noqa: E402

DEFAULT_APP = "siftstack-agents"     # SiftStack's own app: another install names its own (resolve_app)
VOLUME = "agents_data"
REQUIRED_KEYS = ("ANTHROPIC_API_KEY",)
DATASIFT_KEY = "REISIFT_API_KEY"     # connects the records; the team starts without it
APP_RX = re.compile(r"^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$")
# What the brain and its selftest import; deploy/requirements-agents.txt installs them all.
PACKAGES = (("fastapi", "fastapi"), ("yaml", "pyyaml"), ("requests", "requests"), ("anthropic", "anthropic"),
            ("cryptography", "cryptography"))


def resolve_app(arg: str, env: dict) -> tuple[str, str]:
    """(app name, problem in words). --app wins, then AGENTS_FLY_APP in .env. No name is a problem to
    put to the person, never a guess: Fly app names are global and ours is taken."""
    name = (arg or env.get("AGENTS_FLY_APP") or "").strip().lower()
    if not name:
        return "", ("pick a name for your team's app and pass it as --app, for example --app yourcompany-ai-team "
                    "(everyone on Fly shares one list of names, so make it yours)")
    if not APP_RX.match(name):
        return name, "an app name is 3 to 63 lowercase letters, numbers and dashes, starting and ending with a letter or number"
    return name, ""


def slack_ready(env: dict) -> bool:
    """The brain can post with the bot token and hear with either the app-level token (Socket Mode)
    or the signing secret (the request URL)."""
    return bool(env.get("SLACK_BOT_TOKEN") and (env.get("SLACK_APP_TOKEN") or env.get("SLACK_SIGNING_SECRET")))


def roster_line(roster) -> str:
    """The team in one line, the way a person reads it: workflows they can ask for, and the scheduled jobs by
    their playbook mode (every stage counts as a live workflow on the roster, which reads as "running")."""
    from collections import Counter
    wfs = list(roster.workflows.values())
    asks = [w for w in wfs if not getattr(w, "autopilot", False)]
    try:
        from agents.autopilot import policy as ap
        stages = ap.raw_stages(REPO / "team" / "autopilot.yaml")
        modes = Counter(ap.mode_of(s.get("mode")) for s in stages.values() if isinstance(s, dict))
        jobs = "%d scheduled jobs (%s)" % (sum(modes.values()), ", ".join(
            "%d %s" % (modes[m], m) for m in ("live", "plan", "off") if modes.get(m)))
    except Exception:  # noqa: BLE001  (the line is a summary; the playbook's own check reports problems)
        jobs = "%d scheduled jobs" % (len(wfs) - len(asks))
    return "%d employees, %d workflows you can ask for (%d ready), %s" % (
        len(roster.employees), len(asks), sum(w.live for w in asks), jobs)


def missing_packages() -> list[str]:
    import importlib.util
    return [pip for mod, pip in PACKAGES if importlib.util.find_spec(mod) is None]


def set_env_value(path: Path, key: str, value: str) -> bool:
    """Write KEY=value into the settings file: replace the line if it is there, else add it. Every other
    line stays exactly as it was. True when the file changed."""
    raw = path.read_bytes().decode("utf-8") if path.exists() else ""
    lines = raw.splitlines()
    new = "%s=%s" % (key, value)
    for i, line in enumerate(lines):
        if line.strip().split("=", 1)[0].strip() == key and not line.lstrip().startswith("#"):
            if line.strip() == new:
                return False
            lines[i] = new
            break
    else:
        lines.append(new)
    path.write_bytes(("\n".join(lines) + "\n").encode("utf-8"))
    return True


def sh(cmd: list[str], timeout: int = 180, env: dict | None = None) -> tuple[int, str]:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=REPO,
                           env={**os.environ, **(env or {})})
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except FileNotFoundError:
        return 127, "%s not found on PATH" % cmd[0]
    except subprocess.TimeoutExpired:
        return 124, "timed out after %ds" % timeout


class Plan:
    def __init__(self, commit: bool):
        self.commit, self.blocked, self.rows = commit, "", []

    def say(self, step: str, state: str, detail: str = "") -> None:
        self.rows.append((step, state))
        print("  %-10s %-9s %s" % (step, state, detail))

    def block(self, step: str, why: str) -> None:
        self.blocked = self.blocked or "%s: %s" % (step, why)
        self.say(step, "BLOCKED", why)


def preflight(p: Plan, env: dict, fly: str, skip_selftest: bool = False) -> None:
    lacking = missing_packages()
    if lacking:
        p.block("packages", "the team's Python packages are not installed (%s); run: python -m pip install -r "
                "deploy/requirements-agents.txt" % ", ".join(lacking))
        return
    p.say("packages", "ok", "the team's Python packages are installed")
    if not (REPO / ".env").exists():
        p.block("settings", "no settings file yet; run: python deploy/settings_check.py --create, then add your keys")
        return
    from agents import team
    try:
        roster = team.load()
        md = (REPO / "team" / "TEAM.md").read_text(encoding="utf-8")
        fresh = md.endswith(team.render_team_md(roster))
        p.say("roster", "ok" if fresh else "BLOCKED", roster_line(roster)
              + ("" if fresh else "; TEAM.md is stale, run: python src/agents/cli.py team"))
        if not fresh:
            p.blocked = p.blocked or "roster: TEAM.md is stale"
    except Exception as exc:  # noqa: BLE001
        p.block("roster", str(exc).splitlines()[0])
    if skip_selftest:
        p.say("selftest", "skipped", "--skip-selftest (the same code runs on Fly)")
    else:
        code, out = sh([sys.executable, "src/agents/cli.py", "selftest"], timeout=900, env={"AGENTS_USE_LLM": "0"})
        m = re.search(r"(\d+) passed, (\d+) failed", out)
        if code == 0 and m:
            p.say("selftest", "ok", "%s checks, zero network" % m.group(1))
        else:
            p.block("selftest", m.group(0) if m else out.strip().splitlines()[-1][:160] if out.strip() else "did not run")
    missing = [k for k in REQUIRED_KEYS if not env.get(k)]
    if missing:
        p.block("keys", "missing in .env: %s" % ", ".join(missing))
    else:
        p.say("keys", "ok", ", ".join("%s %s" % (k, mask(env[k])) for k in REQUIRED_KEYS))
    if env.get(DATASIFT_KEY):
        p.say("datasift", "ok", "%s %s" % (DATASIFT_KEY, mask(env[DATASIFT_KEY])))
    else:
        p.say("datasift", "later", "no DataSift Open API key yet: the team runs without your records until you add it")
    if not fly:
        p.block("flyctl", "install it: https://fly.io/docs/flyctl/install/")
        return
    code, out = sh([fly, "auth", "whoami"], timeout=30, env={"FLY_API_TOKEN": ""})
    if code != 0:
        p.block("flyctl", "not signed in; run: fly auth login")
    else:
        p.say("flyctl", "ok", "signed in as %s" % out.strip().splitlines()[-1])


def inbound_step(p: "Plan", env: dict, url: str, commit: bool) -> None:
    """The inbound team, only when the install has a business profile. Never blocks the rest of the install."""
    from sync_agents_secrets import inbound_profile
    prof, where = inbound_profile(env)
    if not prof:
        p.say("inbound", "skipped", "the inbound team waits for a business profile: %s" % where)
        return
    name = (json.loads(prof).get("business") or {}).get("name") or "your business"
    p.say("inbound", "ok", "profile for %s, from %s (the secret sync sends it to the box)" % (name, where))
    if env.get("INBOUND_HOOK_SECRET"):
        p.say("leads", "ok", "lead hook ready: each source posts to %s/hooks/inbound/<INBOUND_HOOK_SECRET from .env>/"
              "<source> (docs/inbound-team.md, step 5)" % url)
    else:
        p.say("leads", "would", "the secret sync makes INBOUND_HOOK_SECRET, the lead hook's secret path")
    if not env.get(DATASIFT_KEY):
        p.say("crm", "later", "add the DataSift key, then: python src/inbound_team.py setup --commit")
        return
    code, out = sh([sys.executable, "src/inbound_team.py", "setup"] + (["--commit"] if commit else []), timeout=600)
    lines = [x.strip() for x in out.strip().splitlines() if x.strip()]
    last = next((x for x in reversed(lines) if x.startswith(("Read back", "Nothing", "Inbound setup"))), lines[-1] if lines else "")
    if code == 0 and ("Nothing to make" in out or "Read back: the list" in out):
        p.say("crm", "done", "the list Inbound, its tags and the lead fields are in your DataSift account")
    elif code == 0:
        p.say("crm", "would", "%s (python src/inbound_team.py setup shows the list)" % last[:160])
    else:
        p.say("crm", "FAILED", last[:200] or "python src/inbound_team.py setup did not finish")


def fly_json(fly: str, args: list[str]):
    code, out = sh([fly] + args + ["--json"], timeout=60, env={"FLY_API_TOKEN": ""})
    if code != 0:
        return None
    try:
        return json.loads(out[out.find("[") if out.find("[") >= 0 else out.find("{"):])
    except ValueError:
        return None


def get(url: str, timeout: int = 15) -> dict:
    import requests
    try:
        return requests.get(url, timeout=timeout).json()
    except Exception:  # noqa: BLE001
        return {}


def main() -> int:
    ap = argparse.ArgumentParser(description="Stand up the AI team on Fly, end to end")
    ap.add_argument("--app", default="", help="your team's Fly app name (saved to .env as AGENTS_FLY_APP)")
    ap.add_argument("--region", default="iad")
    ap.add_argument("--commit", action="store_true", help="do it (default: plan only, changes nothing)")
    ap.add_argument("--skip-selftest", action="store_true",
                    help="skip the local selftest (only when it cannot run on this computer; Fly runs the same code)")
    ap.add_argument("--staff-api", action="store_true",
                    help="our own accounts: wire the DataSift webhook + sequence by API instead of the app steps")
    a = ap.parse_args()

    env = load_env(REPO / ".env")
    env.update({k: v for k, v in os.environ.items()
                if k in REQUIRED_KEYS or k == DATASIFT_KEY or k.startswith(("SLACK_", "AGENTS_"))})
    a.app, problem = resolve_app(a.app, env)
    if problem:
        print("\nAI team -> Fly app: not named yet.\n  app        BLOCKED   %s\n" % problem)
        return 2
    fly = shutil.which("fly") or shutil.which("flyctl") or ""
    url = "https://%s.fly.dev" % a.app
    p = Plan(a.commit)
    print("\nAI team -> Fly app %s (%s)%s\n" % (a.app, url, "" if a.commit else "  [PLAN ONLY, nothing changes]"))
    preflight(p, env, fly, skip_selftest=a.skip_selftest)
    if p.blocked:
        print("\nStopped before touching anything. %s" % p.blocked)
        print("Once that is fixed, the same command creates the app and its volume if missing, syncs the secrets,\n"
              "deploys, waits for health, gives you the one-click Slack app link, wires the DataSift sequence,\n"
              "and has the team introduce itself in Slack.\n")
        return 2

    from agents import team
    roster = team.load()
    apps = fly_json(fly, ["apps", "list"]) or []
    exists = any((x.get("Name") or x.get("name")) == a.app for x in apps if isinstance(x, dict))
    if a.app == DEFAULT_APP and not exists:
        p.block("app", "%s is SiftStack's own app; name yours with --app, for example --app yourcompany-ai-team" % a.app)
        print("\nStopped before touching anything. %s\n" % p.blocked)
        return 2
    if exists:
        p.say("app", "done", "exists")
    elif not a.commit:
        p.say("app", "would", "fly apps create %s" % a.app)
    else:
        code, out = sh([fly, "apps", "create", a.app], env={"FLY_API_TOKEN": ""})
        p.say("app", "created" if code == 0 else "FAILED", out.strip().splitlines()[-1][:160] if out.strip() else "")
        if code:
            if "taken" in out.lower():
                print("\nThat name belongs to someone else on Fly. Pick another one with --app and run this again.\n")
            return 1
    if a.commit and a.app != DEFAULT_APP and set_env_value(REPO / ".env", "AGENTS_FLY_APP", a.app):
        p.say("settings", "saved", "AGENTS_FLY_APP=%s in .env, so the next run and the key sync know your app" % a.app)

    vols = fly_json(fly, ["volumes", "list", "-a", a.app]) if exists or a.commit else []
    if any((v.get("Name") or v.get("name")) == VOLUME for v in vols or [] if isinstance(v, dict)):
        p.say("volume", "done", VOLUME)
    elif not a.commit:
        p.say("volume", "would", "fly volumes create %s --size 1 --region %s -a %s" % (VOLUME, a.region, a.app))
    else:
        code, out = sh([fly, "volumes", "create", VOLUME, "--size", "1", "--region", a.region, "-a", a.app, "--yes"],
                       env={"FLY_API_TOKEN": ""})
        p.say("volume", "created" if code == 0 else "FAILED", "" if code == 0 else out.strip()[-160:])
        if code:
            return 1

    slack_ok = slack_ready(env)
    if not a.commit:
        p.say("secrets", "would", "python deploy/sync_agents_secrets.py --app %s --commit%s" % (
            a.app, "" if a.app == DEFAULT_APP else " (+ AGENTS_PUBLIC_URL=%s)" % url))
        p.say("deploy", "would", "fly deploy -c fly.agents.toml -a %s --remote-only" % a.app)
    else:
        code, out = sh([sys.executable, "deploy/sync_agents_secrets.py", "--app", a.app, "--commit"],
                       env={"FLY_API_TOKEN": ""})
        p.say("secrets", "staged" if code == 0 else "FAILED", "" if code == 0 else out.strip()[-200:])
        if code:
            return 1
        env = load_env(REPO / ".env")     # the sync may have just generated AGENTS_WEBHOOK_SECRET
        if a.app != DEFAULT_APP:
            sh([fly, "secrets", "set", "-a", a.app, "--stage", "AGENTS_PUBLIC_URL=%s" % url], env={"FLY_API_TOKEN": ""})
        code, out = sh([fly, "deploy", "-c", "fly.agents.toml", "-a", a.app, "--remote-only"], timeout=1800,
                       env={"FLY_API_TOKEN": ""})
        p.say("deploy", "done" if code == 0 else "FAILED", "" if code == 0 else out.strip()[-240:])
        if code:
            return 1
        health = {}
        for _ in range(18):
            health = get(url + "/health")
            if health.get("worker_alive"):
                break
            time.sleep(10)
        p.say("health", "ok" if health.get("worker_alive") else "FAILED",
              "mode %s, slack %s, claude %s, team %s" % (health.get("mode"), health.get("slack"), health.get("claude"),
                                                         ", ".join((health.get("team") or {}).values())))
        if not health.get("worker_alive"):
            return 1

    if not slack_ok:
        p.say("slack", "YOUR TURN", "one click creates the Slack app with every scope and event filled in:")
        print("\n    %s\n" % team.manifest_url(team.slack_manifest("", socket=True)))
        print("    It is a Socket Mode app, so there is no web address to check. Install it to your workspace,\n"
              "    then put these two values in your settings file (never in a chat) and rerun this command:\n"
              "      SLACK_BOT_TOKEN=xoxb-...      (OAuth & Permissions: Bot User OAuth Token)\n"
              "      SLACK_APP_TOKEN=xapp-...      (Basic Information: App-Level Tokens, scope connections:write)")
        if env.get("AGENTS_SLACK_CHANNEL"):
            print("    AGENTS_SLACK_CHANNEL is set: the whole team posts in that one channel. The app joins a\n"
                  "    public channel by itself; in a private one, invite it (/invite @SiftStack Team).\n")
        else:
            print("    Create #%s plus each employee's channel (%s) and invite the app, or set\n"
                  "    AGENTS_SLACK_CHANNEL to one channel's ID (C0...) and the whole team posts there.\n" % (
                      roster.team_channel, ", ".join("#" + e.slack_channel for e in roster.employees.values())))
    else:
        p.say("slack", "ok", "app keys present (synced with the secrets)")

    # Webhooks are created in the DataSift app (developers.datasift.ai: an app-only operation), so
    # this step hands the person the exact URL and steps, then confirms through DataSift's own Test
    # delivery reaching the brain. --staff-api keeps the old API route for our own accounts.
    ds_env = {"AGENTS_PUBLIC_URL": url, "AGENTS_WEBHOOK_SECRET": env.get("AGENTS_WEBHOOK_SECRET", "")}
    if not ds_env["AGENTS_WEBHOOK_SECRET"]:
        p.say("datasift", "would", "python src/agents/cli.py setup-datasift (app steps, then DataSift's Test)")
    else:
        cmd = [sys.executable, "src/agents/cli.py", "setup-datasift"]
        if a.staff_api:
            cmd += ["--staff-api"] + (["--commit"] if a.commit else [])
        code, out = sh(cmd, timeout=300, env=ds_env)
        if code == 0:
            p.say("datasift", "wired", "DataSift's Test delivery reached the brain" if not a.staff_api else "")
        elif code == 2:
            p.say("datasift", "YOUR TURN", "in the DataSift app (steps below), then rerun this command")
            try:
                for i, step in enumerate(json.loads(out).get("steps") or [], 1):
                    print("    %d. %s" % (i, step))
                print("    Webhook URL: %s\n" % json.loads(out).get("webhook_url", ""))
            except ValueError:
                print(out.strip()[-600:])
        else:
            p.say("datasift", "FAILED", out.strip()[-240:])

    inbound_step(p, env, url, a.commit)

    if a.commit and slack_ok:
        import requests
        where = "your one team channel" if env.get("AGENTS_SLACK_CHANNEL") else "#%s" % roster.team_channel
        try:
            said = requests.get("%s/health" % url, timeout=20).json().get("slack_first_hello")
        except Exception:  # noqa: BLE001
            said = ""
        if said:
            # The brain introduces the team by itself on its first boot with the app's keys.
            p.say("hello", "sent", "the team introduced itself in %s at %s" % (where, said))
        else:
            try:
                r = requests.post("%s/team/hello/%s" % (url, env.get("AGENTS_WEBHOOK_SECRET", "")), timeout=20).json()
            except Exception as exc:  # noqa: BLE001
                r = {"error": str(exc)}
            p.say("hello", "sent" if r.get("ok") else "FAILED", "watch %s: everyone introduces themselves" % where)
    else:
        p.say("hello", "would" if not a.commit else "waiting", "POST /team/hello/<secret> once Slack is set")

    done = sum(1 for _, s in p.rows if s in ("ok", "done", "created", "staged", "wired", "sent", "saved", "skipped"))
    print("\n%d steps done, %d waiting%s.\n" % (done, len(p.rows) - done,
                                                "" if a.commit else "; rerun with --commit to do it"))
    if a.commit:
        print("Your team starts in demo mode: it answers you in Slack, spends nothing on its own and changes nothing\n"
              "in DataSift. Plan mode comes next (fly secrets set AGENTS_MODE=dry -a %s), then one job at a time\n"
              "goes live. CLAUDE.md, \"Demo, plan, live\", has the steps.\n" % a.app)
    return 0


if __name__ == "__main__":
    sys.exit(main())
