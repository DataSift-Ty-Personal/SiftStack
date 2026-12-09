"""The inbound team before its business profile exists: one shared line on the ops board, not eighteen, no
empty sections on marketing's, nothing in the morning update's plan lines, and alerts still go out.
Zero network: a temporary database and profile."""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from inbound import profile  # noqa: E402

PROFILE = {"business": {"name": "Sample Realty Group", "phone": "555-010-0100"}}


@pytest.fixture
def no_profile(monkeypatch, tmp_path):
    monkeypatch.delenv("INBOUND_PROFILE_JSON", raising=False)
    monkeypatch.delenv("INBOUND_PROFILE", raising=False)
    monkeypatch.setenv("AGENTS_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(profile, "DEFAULT_FILE", tmp_path / "no_profile_here.json")
    return tmp_path


def test_ready_needs_a_real_named_business(no_profile, monkeypatch):
    assert profile.ready() is False
    assert profile.ready({}) is False and profile.ready({"business": {"name": "  "}}) is False
    assert profile.ready({"business": {"name": "Demo Co", "example": True}}) is False
    assert profile.ready(PROFILE) is True
    monkeypatch.setenv("INBOUND_PROFILE_JSON", json.dumps(PROFILE))
    assert profile.ready() is True


def test_only_inbound_kinds_wait(no_profile, monkeypatch):
    from agents.autopilot import registry
    inbound = [k for k, row in registry.EXTRA.items() if str(row[0]).startswith("inbound_")]
    assert len(inbound) >= 20 and "rankgrid" in inbound
    assert all(registry.waits_for_profile(k) for k in inbound)
    assert not registry.waits_for_profile("laddercheck") and not registry.waits_for_profile("") \
        and not registry.waits_for_profile("no_such_kind")
    monkeypatch.setenv("INBOUND_PROFILE_JSON", json.dumps(PROFILE))
    assert not any(registry.waits_for_profile(k) for k in inbound)


def _result(stage, kind, problems, **extra):
    r = {"stage": stage, "kind": kind, "live": False, "problems": problems, "head": "No rank grid ran.",
         "lines": ["Nothing to compare yet."]}
    r.update(extra)
    return r


def test_a_waiting_stage_says_the_one_shared_line(no_profile, monkeypatch):
    from agents.autopilot import sweep
    said = "no rank grid: the inbound business profile has not been set up: copy team/inbound_profile.example.json"
    plan = sweep.board_plan({"workflow": "inbound_rank_grid"},
                            _result("inbound_rank_grid", "rankgrid", [said], alerts=["A walkthrough was just set."]))
    assert plan["setup"] == [profile.WAITING] and plan["section"] is None and plan["replies"] == []
    assert any(a["text"] == "A walkthrough was just set." for a in plan["alerts"]), "an alert still goes out"
    monkeypatch.setenv("INBOUND_PROFILE_JSON", json.dumps(PROFILE))
    plan = sweep.board_plan({"workflow": "inbound_rank_grid"}, _result("inbound_rank_grid", "rankgrid", [said]))
    assert plan["setup"] == [said], "with a profile the stage's own words stand"


def test_a_live_inbound_run_is_never_folded(no_profile):
    from agents.autopilot import sweep
    r = _result("inbound_rank_grid", "rankgrid", [], live=True, acted=3, head="Rank grid: 49 points read.")
    plan = sweep.board_plan({"workflow": "inbound_rank_grid"}, r)
    assert plan["setup"] != [profile.WAITING]


def test_other_stages_are_untouched(no_profile):
    from agents.autopilot import sweep
    said = "the custom field Motivation does not exist yet, so lead notes cannot write it"
    plan = sweep.board_plan({"workflow": "lead_notes"}, _result("lead_notes", "leadnotes", [said]))
    assert plan["setup"] == [said]


def test_the_ops_board_folds_the_same_to_do():
    from agents import board
    setup = {
        "inbound_rank_grid": {"title": "Rank grid", "items": {"k": {"text": profile.WAITING}}},
        "inbound_review_watch": {"title": "Review watch", "items": {"k": {"text": profile.WAITING}}},
        "inbound_map_gap": {"title": "Map gap", "items": {"k": {"text": profile.WAITING}}},
        "lead_notes": {"title": "Lead notes", "items": {"j": {"text": "the field Motivation does not exist yet"}}},
    }
    block = board._setup_block(setup)
    assert block[0].startswith("*Waiting on a setting* (2)")
    body = "\n".join(block[1:])
    assert body.count("The inbound team waits for its business profile") == 1 and "(3 stages ask)" in body
    assert "Lead notes: the field Motivation does not exist yet" in body


def test_the_morning_update_leaves_waiting_stages_out(no_profile, monkeypatch, tmp_path):
    from agents import config, store
    from agents.autopilot import stages
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "agents.db")
    store.init()
    now = datetime.now(timezone.utc)
    at = (now - timedelta(hours=1)).isoformat()
    store.kv_set("autopilot:last:inbound_rank_grid", json.dumps({"at": at, "problems": ["no rank grid"], "head": "No grid."}))
    store.kv_set("autopilot:last:ftm_score", json.dumps({"at": at, "problems": ["one"], "head": "Would score 12 numbers."}))
    pol = SimpleNamespace(stages={"inbound_rank_grid": SimpleNamespace(id="inbound_rank_grid", kind="rankgrid", mode="plan"),
                                  "ftm_score": SimpleNamespace(id="ftm_score", kind="score", mode="plan")})
    lines = stages.plan_lines(SimpleNamespace(now=now, policy=pol))
    text = "\n".join(lines)
    assert "ftm score: Would score 12 numbers." in text and "inbound rank grid" not in text
    monkeypatch.setenv("INBOUND_PROFILE_JSON", json.dumps(PROFILE))
    assert "inbound rank grid" in "\n".join(stages.plan_lines(SimpleNamespace(now=now, policy=pol)))
