"""The business brief (inbound/brief.py) and the brief in every draft (inbound/drafts.py). Zero network: an invented
business, an invented site, a fake model. Every person, street and number is invented (Example and Sample streets,
the 865-555-01xx exchange)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from inbound import brief, drafts  # noqa: E402


def prof() -> dict:
    p = json.loads((ROOT / "team" / "inbound_profile.example.json").read_text(encoding="utf-8"))
    p["business"]["example"] = False
    p["business"]["name"] = "Sample Street Home Buyers"
    p["business"]["owner_name"] = "Sam Sample"
    return p


PAGES = [
    {"url": "https://sample-home-buyers.example/about/", "title": "About Sample Street Home Buyers",
     "h1": ["About us"],
     "paragraphs": ["We are a family-owned company based on Sample Rd.",
                    "We buy houses in Knoxville, Maryville and Loudon County.",
                    "We are the best home buyers in Tennessee and we pay the highest prices.",
                    "Since 2016 we have bought over 500 houses."]},
    {"url": "https://sample-home-buyers.example/", "title": "Sell your house as-is", "h1": ["We buy houses"],
     "paragraphs": ["Call 865-555-0100 for a fast cash offer.", "Locally owned and operated."]},
]


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("INBOUND_DATA_DIR", str(tmp_path / "inbound"))
    for k in ("INBOUND_PROFILE_JSON", "INBOUND_PROFILE", "AGENTS_DATA_DIR"):
        monkeypatch.delenv(k, raising=False)
    saved = drafts.ASK
    yield
    drafts.ASK = saved


# ---------------------------------------------------------------------- what may become a fact
def test_an_unsourced_claim_never_enters_the_brief():
    b = brief.build(prof(), answers="Fact: we are the best buyers in town\nFact: we paid $95,000 for a house\n"
                                    "Fact: call us at 865-555-0101\nthis line has no prefix and is ignored")
    texts = " ".join(f["text"] for f in b["proof"]).lower()
    assert "best" not in texts and "95,000" not in texts and "865-555" not in texts and "no prefix" not in texts
    assert any("best" in n for n in b["notes"]) and any("dollar" in n for n in b["notes"])
    assert all(f.get("source") for f in b["proof"]), "every fact carries its source"


def test_a_marketing_superlative_on_the_site_is_not_a_fact():
    b = brief.build(prof(), pages=PAGES)
    texts = [f["text"] for f in b["proof"]]
    assert "The business is family owned." in texts and "The business is locally owned and operated." in texts
    assert not any("best" in t.lower() or "highest" in t.lower() for t in texts)
    area = next(f for f in b["proof"] if f["kind"] == "area")
    assert "Loudon County" in area["text"] and area["source"].startswith("https://sample-home-buyers.example/about")
    assert any("marketing claim" in n for n in b["notes"])


def test_numbers_come_only_from_the_owner_or_the_profile():
    p = prof()
    p["business"].pop("founded")
    b = brief.build(p, pages=PAGES)
    joined = " ".join(brief.facts(b))
    assert "500" not in joined and "2016" not in joined, "a number a page states is never a fact a draft may state"
    assert any(m["key"] == "verify_founded" and "2016" in m["question"] for m in b["missing"])
    assert any(m["key"] == "founded" for m in b["missing"])
    owned = brief.build(p, pages=PAGES, answers=["We have bought 140 houses since 2016."])
    assert owned["business"]["founded"] == 2016 and owned["business"]["founded_source"].startswith("owner")
    assert "140" in " ".join(brief.facts(owned)) and not any(m["key"] in ("houses", "founded")
                                                             for m in owned["missing"])


def test_the_example_profile_builds_a_brief_with_questions_for_the_owner():
    p = json.loads((ROOT / "team" / "inbound_profile.example.json").read_text(encoding="utf-8"))
    b = brief.build(p)
    keys = {m["key"] for m in b["missing"]}
    assert {"houses", "story", "bio", "role"} <= keys
    assert b["business"]["name"] == "Example Home Buyers" and b["business"]["founded"] == 2019
    assert [a["id"] for a in b["audience"]] == ["inherited", "repairs", "landlord", "vacant", "moving", "coowned",
                                                 "deadline"]
    assert all(a["situation"] for a in b["audience"])
    assert any("foreclosure" in x.lower() for x in b["never"]) and any("price" in x.lower() for x in b["never"])


def test_text_for_stays_under_the_cap_for_every_purpose():
    p = prof()
    p["facts"] = {"houses_bought": 140, "years": 7, "reviews": 61, "days_to_close": 14}
    p["business"]["owner_bio"] = "Sam grew up on Example St and has bought houses here since 2019. " * 6
    many = ["Fact: we bought house number %d on Sample Rd" % i for i in range(30)]
    b = brief.build(p, pages=PAGES, answers=many)
    for purpose in brief.PURPOSES:
        t = brief.text_for(purpose, b)
        assert 0 < len(t) <= brief.CAP, (purpose, len(t))
        assert chr(0x2014) not in t and chr(0x2013) not in t
    review = brief.text_for("review", b)
    assert "private facts" in review and "Sam" in review and "140" not in review and "Fact:" not in review
    assert "Ads describe the house" in brief.text_for("ad", b)
    assert brief.STORY_PLACEHOLDER in brief.text_for("page", b), "no story given: the page block names the placeholder"
    told = brief.build(p, answers="Story: a family on Example St sold us a house they had not lived in for years.")
    assert brief.STORY_PLACEHOLDER not in brief.text_for("page", told) and brief.story(told).startswith("A family")


def test_no_business_means_no_block():
    assert brief.text_for("ad", brief.build({})) == "" and brief.facts(brief.build({})) == []


# ---------------------------------------------------------------------- the store
def test_save_and_load_keep_the_answers_and_read_the_profile_fresh(monkeypatch):
    p = prof()
    b = brief.build(p, pages=PAGES, answers="Fact: we have bought 140 houses since 2019")
    brief.save(b)
    p2 = prof()
    p2["business"]["name"] = "Sample Road Home Buyers"
    got = brief.load(profile=p2)
    assert got["business"]["name"] == "Sample Road Home Buyers", "the profile part is read fresh"
    assert any("140" in f["text"] for f in got["proof"]) and any(f["kind"] == "owned" for f in got["proof"])
    monkeypatch.setenv("INBOUND_PROFILE_JSON", json.dumps(p))
    assert brief.load()["business"]["name"] == "Sample Street Home Buyers"


def test_load_with_nothing_saved_builds_from_the_profile_and_creates_no_store(tmp_path, monkeypatch):
    monkeypatch.setenv("INBOUND_DATA_DIR", str(tmp_path / "fresh"))
    monkeypatch.setenv("INBOUND_PROFILE_JSON", json.dumps(prof()))
    got = brief.load()
    assert got["business"]["name"] == "Sample Street Home Buyers" and got["missing"]
    assert not (tmp_path / "fresh" / "inbound.db").exists(), "reading never creates the store"


def test_markdown_lists_sources_and_questions():
    md = brief.markdown(brief.build(prof(), pages=PAGES))
    assert md.startswith("# Business brief: Sample Street Home Buyers") and "| Fact | Source | State |" in md
    assert "What the brief still needs" in md and chr(0x2014) not in md and chr(0x2013) not in md


# ---------------------------------------------------------------------- the brief in every draft
def test_the_fake_model_receives_the_brief_between_the_house_rules_and_the_job(monkeypatch):
    monkeypatch.setenv("INBOUND_PROFILE_JSON", json.dumps(prof()))
    seen = []

    def ask(system, user):
        seen.append(system)
        return ("We buy houses in Knox County as they are, and you pick the closing date.", 10, 10)
    drafts.ASK = ask
    out = drafts.draft("Write one Business Profile post.", "topic: how a sale works", "gbp_post")
    assert out["source"] == "model"
    system = seen[0]
    assert system.startswith(drafts.HOUSE)
    assert "About the business" in system and "Sample Street Home Buyers" in system
    assert system.index("About the business") < system.index("Write one Business Profile post.")
    seen.clear()
    data, _ = drafts.draft_json("Return ad lines.", "angle: as-is", purpose="ad")
    assert "Ads describe the house" in seen[0]


def test_a_broken_brief_still_drafts(monkeypatch):
    monkeypatch.setenv("INBOUND_PROFILE_JSON", json.dumps(prof()))

    def boom(purpose="general", brief_=None):
        raise RuntimeError("the store is locked")
    monkeypatch.setattr(brief, "text_for", boom)
    seen = []
    drafts.ASK = lambda s, u: (seen.append(s) or ("We buy houses in Knox County as they are.", 5, 5))
    out = drafts.draft("Write a line.", "x", "meta_ad")
    assert out["source"] == "model" and "About the business" not in seen[0]
    assert drafts.brief_block("ad") == ""


def test_existing_callers_work_unchanged():
    drafts.ASK = lambda s, u: ('Here you go: {"headlines": ["Sell Your House As-Is"]} done', 5, 5)
    data, usd = drafts.draft_json("x", "y")
    assert data == {"headlines": ["Sell Your House As-Is"]}
    drafts.ASK = lambda s, u: ("We buy houses in Knox County as-is.", 5, 5)
    assert drafts.draft("write an ad", "angle", "meta_ad")["source"] == "model"
    assert drafts.purpose_of("review_reply") == "review" and drafts.purpose_of("landing_page") == "page"
    assert drafts.purpose_of("something_new") == "general"
