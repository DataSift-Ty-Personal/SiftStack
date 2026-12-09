"""The starter folder: public SiftStack, cloned, is the AI Operator Bootcamp's starter folder (Ty, 2026-11-29).

What a cloned copy must do for someone who is not a developer:
  - a new install starts in demo mode: the team answers, works dry, and the clock fires nothing;
  - the playbook ships every job in plan mode, the do-not-call registry rule on, no automatic release;
  - the settings file asks for the team's keys and never for a DataSift email or password;
  - the setup script makes each install name its own Fly app and accepts the Slack app the lessons make;
  - the settings check says which keys are set without ever printing one;
  - Claude's own guide (CLAUDE.md in the public tree) stays short and covers the three modes.

These run in the private repo AND inside every public release (the release runs tests/test_*.py), so a test
that reads a file checks whichever copy is here. Zero network.

Run: python -m pytest tests/test_starter_folder.py
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "deploy"))

PRIVATE_RELEASE = ROOT / "private" / "public_release.json"
PUBLIC_GUIDE = ROOT / "public" / "CLAUDE.public.md"


def _guide() -> str:
    """The guide Claude reads first in a cloned copy: the overlay here, CLAUDE.md in the public tree."""
    p = PUBLIC_GUIDE if PUBLIC_GUIDE.exists() else ROOT / "CLAUDE.md"
    return p.read_text(encoding="utf-8")


def _public_playbook() -> str:
    """team/autopilot.yaml as a cloned copy gets it: the release's line rules applied when they are here (the
    private repo), the file as it is when they are not (a public release, where they were applied already)."""
    t = (ROOT / "team" / "autopilot.yaml").read_text(encoding="utf-8")
    if PRIVATE_RELEASE.exists():
        rules = json.loads(PRIVATE_RELEASE.read_text(encoding="utf-8")).get("playbook", {}).get("line_rules", [])
        for rx, rep in rules:
            t = re.sub(rx, rep, t, flags=re.M)
    return t


# ------------------------------------------------------------------------------------------- demo mode

class _Wf:
    def __init__(self, name: str, schedule: str):
        self.name, self.owner, self.live, self._s = name, "ops", True, schedule

    def trigger_values(self, kind: str):
        return [self._s] if kind == "schedule" else []


def _roster():
    return SimpleNamespace(workflows={"every_15": _Wf("every_15", "every 15 min")})


def test_demo_mode_fires_nothing(monkeypatch):
    from agents import config, scheduler, store
    monkeypatch.setattr(config, "MODE", "demo")
    touched = []
    monkeypatch.setattr(store, "kv_get", lambda k: touched.append(k))
    calls = []
    out = scheduler.tick(_roster(), enqueue=lambda *a, **k: calls.append(a) or (1, True))
    assert out == [] and calls == [] and touched == []
    assert config.demo() and not config.live() and not config.stage_live("free", "x")


def test_plan_mode_still_fires(monkeypatch):
    from datetime import datetime, timezone
    from agents import config, scheduler, store
    monkeypatch.setattr(config, "MODE", "dry")
    kv: dict = {}
    monkeypatch.setattr(store, "kv_get", lambda k: kv.get(k))
    monkeypatch.setattr(store, "kv_set", lambda k, v: kv.__setitem__(k, v))
    monkeypatch.setattr(store, "open_task", lambda name: False)
    seen: set = set()       # the slot's claim-once row, which tick takes before it fires (2026-12-08)
    monkeypatch.setattr(store, "seen_once", lambda k: not (k in seen or seen.add(k)))
    calls = []
    now = datetime(2026, 11, 30, 15, 1, tzinfo=timezone.utc)
    out = scheduler.tick(_roster(), now=now, enqueue=lambda *a, **k: calls.append(a) or (7, True))
    assert [o["action"] for o in out] == ["queued"] and len(calls) == 1


def test_release_says_demo(monkeypatch):
    from agents import config, release
    monkeypatch.setattr(config, "MODE", "demo")
    ok, code, why = release.rule({"kind": "text", "stage": "x"})
    assert not ok and code == "dry box" and "demo mode" in why


def test_checks_of_live_modes_read_plan_in_a_public_copy():
    from agents.autopilot import policy
    public = not (ROOT / "private").is_dir()
    assert policy.public_copy() is public
    assert policy.shipped_mode("live") == ("plan" if public else "live")
    assert policy.shipped_mode("off") == "off" and policy.shipped_mode("plan") == "plan"


def test_new_install_starts_in_demo():
    toml = (ROOT / "fly.agents.toml").read_text(encoding="utf-8")
    assert re.search(r'^\s*AGENTS_MODE = "demo"', toml, re.M)


# ------------------------------------------------------------------------------------------- the playbook

def test_public_playbook_ships_in_plan():
    t = _public_playbook()
    import yaml
    data = yaml.safe_load(t)
    stages = data.get("stages") or {}
    modes = {str(s.get("mode")) for s in stages.values() if isinstance(s, dict)}
    assert stages and "live" not in modes, modes
    assert (data.get("gate") or {}).get("registry_flag") is True
    assert not any(isinstance(s, dict) and s.get("auto_release") is True for s in stages.values())


# ------------------------------------------------------------------------------------------- settings

def test_settings_example_asks_for_the_team_keys_only():
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    names = set(re.findall(r"^#?\s*([A-Z][A-Z0-9_]+)=", text, re.M))
    for k in ("ANTHROPIC_API_KEY", "REISIFT_API_KEY", "SLACK_BOT_TOKEN", "SLACK_APP_TOKEN", "AGENTS_FLY_APP"):
        assert k in names, k
    for k in ("DATASIFT_EMAIL", "DATASIFT_PASSWORD", "TELNYX_API_KEY"):
        assert k not in names, k
    values = dict(re.findall(r"^([A-Z][A-Z0-9_]+)=(.*)$", text, re.M))
    for k in ("ANTHROPIC_API_KEY", "REISIFT_API_KEY", "SLACK_BOT_TOKEN", "SLACK_APP_TOKEN"):
        assert values.get(k, "x") == "", "%s must ship empty, never example text a script reads as set" % k


def test_settings_check_never_prints_a_key(tmp_path, capsys):
    import settings_check as S
    secret = "sk-ant-api03-" + "Z" * 40
    env = tmp_path / ".env"
    env.write_text("ANTHROPIC_API_KEY=%s\nREISIFT_API_KEY=your_datasift_open_api_key\n"
                   "DATASIFT_PASSWORD=hunter2hunter2\nSLACK_BOT_TOKEN=xoxb-1\n" % secret, encoding="utf-8")
    r = S.report(env)
    rows = {s["name"]: s for g in r["groups"] for s in g["settings"]}
    assert rows["ANTHROPIC_API_KEY"]["state"] == "set" and secret not in rows["ANTHROPIC_API_KEY"]["shown"]
    assert rows["REISIFT_API_KEY"]["state"] == "example text"
    assert r["missing_to_start"] == [] and r["remove"] == ["DATASIFT_PASSWORD"] and not r["slack_ready"]
    S.main(["--env-file", str(env)])
    out = capsys.readouterr().out
    assert secret not in out and "hunter2hunter2" not in out and "DATASIFT_PASSWORD" in out


def test_settings_check_creates_but_never_overwrites(tmp_path):
    import settings_check as S
    example = tmp_path / ".env.example"
    example.write_text("ANTHROPIC_API_KEY=\n", encoding="utf-8")
    env = tmp_path / ".env"
    assert "made" in S.create(env, example) and env.exists()
    env.write_text("ANTHROPIC_API_KEY=mine\n", encoding="utf-8")
    assert "kept" in S.create(env, example)
    assert env.read_text(encoding="utf-8") == "ANTHROPIC_API_KEY=mine\n"


# ------------------------------------------------------------------------------------------- setup script

def test_every_install_names_its_own_app():
    import agents_up as U
    assert U.resolve_app("", {})[1]                                    # no name: ask, never guess
    assert U.resolve_app("", {"AGENTS_FLY_APP": "smith-ai-team"}) == ("smith-ai-team", "")
    assert U.resolve_app("Acme-Team", {"AGENTS_FLY_APP": "x-team"}) == ("acme-team", "")
    assert U.resolve_app("a b", {})[1] and U.resolve_app("-bad-", {})[1]
    assert U.DATASIFT_KEY not in U.REQUIRED_KEYS                         # the team starts without DataSift


def test_slack_ready_takes_either_way_to_hear():
    import agents_up as U
    assert not U.slack_ready({"SLACK_BOT_TOKEN": "xoxb"})
    assert U.slack_ready({"SLACK_BOT_TOKEN": "xoxb", "SLACK_APP_TOKEN": "xapp"})
    assert U.slack_ready({"SLACK_BOT_TOKEN": "xoxb", "SLACK_SIGNING_SECRET": "s"})


def test_app_name_is_saved_without_touching_other_lines(tmp_path):
    import agents_up as U
    env = tmp_path / ".env"
    env.write_text("# my keys\nANTHROPIC_API_KEY=k\nAGENTS_FLY_APP=\n", encoding="utf-8")
    assert U.set_env_value(env, "AGENTS_FLY_APP", "smith-ai-team")
    assert env.read_text(encoding="utf-8") == "# my keys\nANTHROPIC_API_KEY=k\nAGENTS_FLY_APP=smith-ai-team\n"
    assert not U.set_env_value(env, "AGENTS_FLY_APP", "smith-ai-team")
    env.write_text("ANTHROPIC_API_KEY=k", encoding="utf-8")
    assert U.set_env_value(env, "AGENTS_FLY_APP", "b-team")
    assert env.read_text(encoding="utf-8") == "ANTHROPIC_API_KEY=k\nAGENTS_FLY_APP=b-team\n"


def test_secret_sync_needs_only_the_claude_key():
    import sync_agents_secrets as Y
    required = {k for k, _ in Y.REQUIRED}
    assert "ANTHROPIC_API_KEY" in required and "REISIFT_API_KEY" not in required
    optional = {k for k, _ in Y.OPTIONAL}
    assert {"REISIFT_API_KEY", "SLACK_BOT_TOKEN", "SLACK_APP_TOKEN"} <= optional
    assert not ({"DATASIFT_EMAIL", "DATASIFT_PASSWORD"} & (required | optional))


def test_slack_app_works_before_the_team_exists():
    from agents import team
    m = team.slack_manifest("", socket=True)
    assert m["settings"]["socket_mode_enabled"] is True and "request_url" not in m["settings"]["event_subscriptions"]
    assert m["settings"]["event_subscriptions"]["bot_events"] == team.BOT_EVENTS
    u = team.slack_manifest("https://my-team.fly.dev")
    assert u["settings"]["socket_mode_enabled"] is False
    assert u["settings"]["event_subscriptions"]["request_url"] == "https://my-team.fly.dev/slack/events"


# ------------------------------------------------------------------------------------------- Claude's guide

def test_claudes_guide_is_short_and_covers_the_folder():
    g = _guide()
    assert len(g.splitlines()) < 200, "Anthropic's target for CLAUDE.md is under 200 lines"
    for must in ("Demo, plan, live", "AGENTS_MODE=dry", "settings_check.py", "agents_up.py --app",
                 "Open API key", "docs/developer-guide.md", "git pull"):
        assert must in g, must
    assert not re.search("[" + chr(0x2013) + chr(0x2014) + "]", g)


def test_developer_guide_is_where_the_guide_points():
    assert (ROOT / "docs" / "developer-guide.md").exists()


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
