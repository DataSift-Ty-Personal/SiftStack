"""Remy's article writer (round 5): the topic pick, the research, the code checks, the retry, the formats and the
release into a local Astro repo (src/inbound/articles.py), the contributor yes handed over by the link replies
(src/cold_email/linkreplies.py), and the whole selftest section (the workflow article_writer and the stage
inbound_article_writer).

Zero network: the model, DataForSEO, SerpApi and every page are fakes. Every business, person, street, domain and
number is invented (phones on 865-555-01xx).

    .venv/Scripts/python.exe -m pytest tests/test_inbound_articles.py -q -p no:cacheprovider
"""
from __future__ import annotations

import sys
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src" / "cold_email"))
sys.path.insert(0, str(ROOT / "src"))

import coldstate  # noqa: E402
import linkreplies  # noqa: E402
from inbound import articles, drafts, history  # noqa: E402
from inbound import linkoutreach as lo  # noqa: E402

SITE = "https://sample-home-buyers.example"
PROFILE = {"business": {"name": "Sample Home Buyers", "site": SITE, "phone": "865-555-0123",
                        "address": {"city": "Knoxville", "state": "TN"},
                        "description": "A local home buyer for houses in any condition."},
           "service_area": {"state": "TN", "counties": ["Knox"], "cities": ["Knoxville", "Farragut"]},
           "voice": {"sender_first_name": "Pat", "brand_line": "a local home buyer"},
           "blog": {"base_url": SITE + "/blog/", "landing_url": SITE + "/get-offer/", "format": "astro",
                    "author": "Sample Home Buyers"}}
KW = "sell inherited house knoxville"
MONEY = {"url": SITE + "/sell-inherited-house/", "title": "Sell an inherited house",
         "phrases": ["sell an inherited house"]}
CTA = SITE + "/get-offer/?utm_source=blog&utm_medium=organic&utm_campaign=sell-inherited-house-knoxville"
POST_URL = SITE + "/blog/sell-inherited-house-knoxville/"
NOW = datetime(2026, 12, 8, 15, 0, tzinfo=timezone.utc)
MINE = ["src/inbound/articles.py", "src/agents/workflows/article_writer.py", "src/agents/autopilot/inbound_articles.py",
        "src/agents/selftest_inbound_articles.py", "tests/test_inbound_articles.py", "docs/inbound/article-writer.md"]


@pytest.fixture(autouse=True)
def _sealed(tmp_path, monkeypatch):
    """No history, brief, profile or model from the real box."""
    monkeypatch.setenv("INBOUND_DATA_DIR", str(tmp_path / "inbound"))
    for k in ("INBOUND_PROFILE_JSON", "INBOUND_PROFILE", "ANTHROPIC_API_KEY", "INBOUND_ARTICLE_MAX_USD"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("INBOUND_DRAFTS", "off")
    saved = (articles.ASK, drafts.ASK)
    yield
    articles.ASK, drafts.ASK = saved


# ---------------------------------------------------------------------- an article a model might write
POOL = [
    "Start by finding the papers that show who owns the house now.",
    "Look for the deed, the will and any letters from the court.",
    "Keep the power and the water on while you decide what to do.",
    "Walk through each room and write down what needs work.",
    "Talk with the family before anyone signs a paper.",
    "Ask the estate's lawyer what the sale needs before you list it.",
    "A title company checks the deed before the sale can close.",
    "Take the photos and the keepsakes out of the house first.",
    "You can sell the house as it is, or you can fix it up first.",
    "Fixing it up takes time, and it can cost more than you think.",
    "Selling it as it is can save you the work and the wait.",
    "Get more than one offer so you can compare them side by side.",
    "Read each offer slowly and ask what every line means.",
    "Write down the date each step should be done.",
    "Keep the house locked and check on it each week.",
    "Tell the insurance company that nobody lives in the house now.",
    "Pay the bills that keep the house safe and dry.",
    "Keep every receipt in one folder so the family can see it.",
    "Ask the family who will sign the papers at the closing.",
    "Plan how the money will be shared before the sale.",
    "A clear plan keeps the family on the same page.",
    "Some houses need a new roof, and some need only paint.",
    "A buyer who pays cash does not need a bank to say yes.",
    "A sale with a bank loan can take longer to close.",
    "Be careful with any buyer who asks you for money up front.",
    "A fair buyer explains the offer in plain words.",
    "Take your time, and ask for help when you need it.",
    "Your lawyer can tell you what the court still needs.",
    "The closing is the day the deed changes hands and the money moves.",
    "Clean out what you want to keep, and leave the rest if the buyer allows it.",
]
QUESTIONS = [
    ("What should you do first with an inherited house?", "Start with the papers that show who owns the house now."),
    ("Do you have to fix the house before you sell it?", "No, you can sell the house as it is."),
    ("How do you choose between selling and fixing it up?", "Compare the work, the time and the money each path takes."),
    ("Who signs the papers when the house is sold?", "The person the court names for the estate signs for it."),
    ("What happens on the day of the closing?", "The deed changes hands and the money moves to the estate."),
]
TABLE = ["| Choice | What you do | What to watch |", "| --- | --- | --- |",
         "| Sell it as it is | Sign and close | The offer you take |",
         "| Fix it up and list it | Repair it, then list it | The cost of the repairs |",
         "| Keep it for now | Pay the bills each month | The upkeep and the taxes |"]


def paragraphs(start: int, n: int, size: int = 5) -> list[str]:
    out = []
    for p in range(n):
        out.append(" ".join(POOL[(start + p * size + i) % len(POOL)] for i in range(size)))
    return out


def good_post(*, tables: int = 1, extra: str = "", money_link: bool = True, cta: bool = True,
              title: str = "How to Sell an Inherited House in Knoxville") -> str:
    lines = ["TITLE: %s" % title,
             "META: Learn how to sell an inherited house in Knoxville: the papers to find, who signs, and how to "
             "choose between selling as it is and fixing it up.",
             "SLUG: sell-inherited-house-knoxville", "---",
             "This guide shows how to sell an inherited house in Knoxville, one step at a time. "
             "It covers the papers, the people who sign and the choices you have.", ""]
    for i, (q, a) in enumerate(QUESTIONS):
        lines += ["## %s" % q, "", a + " " + POOL[(i * 3) % len(POOL)], ""]
        for para in paragraphs(i * 7, 4):
            lines += [para, ""]
        if i == 0 and money_link:
            lines += ["Our page on how to [sell an inherited house](%s) walks through the steps." % MONEY["url"], ""]
        if i == 2:
            for _t in range(tables):
                lines += TABLE + [""]
    if extra:
        lines += [extra, ""]
    lines += ["## Frequently asked questions", "",
              "### Can you sell the house before the estate is closed?", "",
              "Often you can, once the court names the person who signs. Ask the lawyer first.", "",
              "### Do you need to clean out the house?", "",
              "No, you can take what you want and leave the rest if the buyer allows it.", "",
              "## Your next step", "",
              "Take your time and gather the papers. When you are ready, I can walk you through a plain offer.", ""]
    if cta:
        lines += [articles.CTA_MARK, ""]
    lines += ["## Sources", "", "None"]
    return "\n".join(lines)


def contributor_post(*, extra: str = "") -> str:
    lines = ["TITLE: What to Know Before You Sell a Family House", "---",
             "Selling a house that came to you from family takes a few clear steps. This guide walks through them.", ""]
    for i, (q, a) in enumerate(QUESTIONS[:4]):
        lines += ["## %s" % q, "", a, ""]
        for para in paragraphs(i * 5, 4):
            lines += [para, ""]
    if extra:
        lines += [extra, ""]
    lines += ["Gather the papers first, talk with the family, and take each step in order.", "", "## Sources", "", "None"]
    return "\n".join(lines)


def topic(**over) -> dict:
    t = articles._cand(KW, PROFILE, source="keyword_map", why="the keyword map has no post for it")
    t.update(over)
    return t


def ask_with(*answers):
    """A fake model: each call returns the next answer (the last one repeats) and records the prompts."""
    calls = []

    def ask(system, user):
        calls.append((system, user))
        return answers[min(len(calls), len(answers)) - 1], 4000, 2500
    ask.calls = calls
    return ask


def write_blog(raw_answers, **kw) -> dict:
    articles.ASK = ask_with(*raw_answers)
    res = kw.pop("res", {"sources": [], "paa": [], "rivals": [], "notes": []})
    return articles.write("blog", kw.pop("topic", topic()), PROFILE, res, money=MONEY, cta_url=CTA,
                          post_url=POST_URL, **kw)


def blog_checks(raw: str, *, res=None, others=None, tidy=True) -> dict:
    res = res or {"sources": [], "paa": [], "rivals": [], "notes": []}
    t = topic()
    art = articles.parse(raw)
    if tidy:
        art, _ = articles.tidy(art, kind="blog", keyword=KW, cta_md="[Get my offer](%s)" % CTA, money=MONEY,
                               post_url=POST_URL)
    ctx = articles.check_context("blog", t, PROFILE, res, money=MONEY, cta_url=CTA, others=others or {})
    return articles.check(art, ctx)


# ---------------------------------------------------------------------- a good post passes
def test_a_good_post_passes_every_check_on_the_first_call():
    out = write_blog([good_post()])
    assert out["ok"] and not out["needs_person"], out["checks"]["block"]
    assert out["attempts"] == 1
    st = out["checks"]["stats"]
    assert 1200 <= st["words"] <= 2200 and st["grade"] <= articles.GRADE_MAX
    assert st["questions"] >= 3 and st["tables"] == 1
    body = out["article"]["body"]
    assert "[Get my offer](%s)" % CTA in body and articles.CTA_MARK not in body, "the button line replaces the marker"
    assert MONEY["url"] in body
    assert out["article"]["slug"] == "sell-inherited-house-knoxville"


def test_the_prompt_carries_the_rules_the_research_and_the_house_rules():
    res = {"sources": [{"id": "S1", "url": "https://www.sample-county.gov/estates", "title": "Estates",
                        "text": "The clerk keeps estate files. " * 30}],
           "paa": [{"question": "How long does it take to sell an inherited house?"}],
           "rivals": [{"url": "https://rival.example/guide", "h2": ["Step one: the deed"], "h3": []}],
           "hidden": [{"title": "Selling a family home, a guide", "domain": "hidden.example"}], "notes": []}
    out = write_blog([good_post()], res=res)
    system, user = articles.ASK.calls[0]
    assert "Never use the em dash" in system, "the inbound house rules lead the prompt"
    assert "[Fact needed:" in system and "[Story:" in system and "1,450 to 2,150 words" in system, (
        "the prompt asks a little inside the 1,200 to 2,200 the check holds it to")
    assert articles.ask_band((1200, 2200)) == (1450, 2150) and articles.ask_band((800, 1400)) == (950, 1350)
    assert MONEY["url"] in system, "the page to link to is named"
    assert "How long does it take to sell an inherited house?" in user and "Step one: the deed" in user
    assert "Selling a family home, a guide" in user, "a hidden result gives its title"
    assert "[S1] Estates, https://www.sample-county.gov/estates" in user
    assert out["ok"]


def test_the_prompt_names_every_word_the_title_slug_and_opening_must_hold():
    long_kw = "who buys a house that two owners want to sell as is in knox county, tn"
    assert articles.need_words(long_kw) == ["who", "buys", "house", "two", "owners", "want", "sell", "knox", "county"]
    assert articles.need_words("sell houses selling house") == ["sell", "houses"], "one form of each word"
    write_blog([good_post()])
    system, user = articles.ASK.calls[0]
    assert "every one of these words of the main search" in user and "sell, inherited, house, knoxville" in user
    assert "5 to 7 question sections before the FAQ, never more" in system


# ---------------------------------------------------------------------- each check refuses a bad article
@pytest.mark.parametrize("raw, tidy, why", [
    (good_post(extra="The sale moves fast " + chr(0x2014) + " often faster than a listing."), False, "em or en dash"),
    (good_post(tables=2), True, "it has 2 tables"),
    (good_post(extra="Most estates take 90 days to settle the bills."), True, "which no source page, the brief or the notes give"),
    (good_post(extra="We guarantee a closing date that works for you."), True, "GUARANTEE"),
    (good_post(extra="We are the most trusted buyer in the area."), True, "claims something about the business"),
    (good_post(extra="A family we worked with sold their house in a week."), True, "tells a story nobody gave"),
    (good_post(extra="File the papers with the Chancery Court first."), True, "names a local office no source page names"),
    (good_post(extra="Read more at [the state guide](https://other-site.example/guide)."), True, "links to an outside page"),
    (good_post(money_link=False), False, "does not link to %s" % MONEY["url"]),
    (good_post(title="Your Questions About Family Houses"), True, "the title does not hold the main search"),
    (good_post(extra="We can help you stop the foreclosure on your home."), True, "BLOCK G-RESCUE"),
])
def test_each_check_refuses_a_bad_post(raw, tidy, why):
    out = blog_checks(raw, tidy=tidy)
    assert any(why in b for b in out["block"]), (why, out["block"])


def test_grade_eleven_prose_is_refused():
    hard = ("Administratively, beneficiaries frequently underestimate the considerable documentation obligations "
            "associated with transferring residential property, particularly when testamentary instructions remain "
            "ambiguous, incomplete or contradictory.")
    raw = good_post()
    for s in POOL:
        raw = raw.replace(s, hard)
    out = blog_checks(raw)
    assert any("it reads at grade" in b for b in out["block"]), out["block"]
    assert out["stats"]["grade"] > 11


def test_tidy_takes_out_a_dash_so_the_shipped_post_never_carries_one():
    raw = good_post(extra="The sale moves fast " + chr(0x2014) + " often faster than a listing.")
    art, notes = articles.tidy(articles.parse(raw), kind="blog", keyword=KW, cta_md="[Get my offer](%s)" % CTA,
                               money=MONEY, post_url=POST_URL)
    assert chr(0x2014) not in art["body"] and "fast, often faster" in art["body"]


def test_a_missing_money_link_is_placed_by_the_internal_link_rules():
    out = blog_checks(good_post(money_link=False), tidy=True)
    assert not any("does not link to" in b for b in out["block"]), out["block"]


def test_a_post_with_two_calls_to_action_is_refused():
    raw = good_post().replace("## Your next step", "[Get my offer](%s)\n\n## Your next step" % CTA)
    out = blog_checks(raw)
    assert any("calls to action" in b for b in out["block"]), out["block"]


def test_too_short_and_too_few_questions_are_refused():
    raw = "\n".join(["TITLE: How to Sell an Inherited House in Knoxville", "SLUG: sell-inherited-house-knoxville",
                     "---", "This guide shows how to sell an inherited house in Knoxville.", "",
                     "## Your next step", "", "Gather the papers.", "", articles.CTA_MARK])
    out = blog_checks(raw)
    text = " | ".join(out["block"])
    assert "words before the Sources list" in text and "question heading" in text and "no FAQ" in text


def test_a_source_page_copied_word_for_word_and_an_unread_source_are_refused():
    src_text = ("Keep the power and the water on while you decide what to do. Walk through each room and write down "
                "what needs work. ") * 4
    res = {"sources": [{"id": "S1", "url": "https://www.sample-county.gov/estates", "title": "Estates", "text": src_text}],
           "paa": [], "rivals": [], "notes": []}
    out = blog_checks(good_post(), res=res)
    assert any("copies 12 or more words in a row from https://www.sample-county.gov/estates" in b for b in out["block"])
    raw = good_post().replace("## Sources\n\nNone", "## Sources\n\n- [A page](https://never-read.example/page)")
    out = blog_checks(raw)
    assert any("not one of the source pages read" in b for b in out["block"]), out["block"]


def test_a_number_from_a_source_page_is_grounded():
    src_text = "An estate files an inventory within 60 days of the letters. " * 12
    res = {"sources": [{"id": "S1", "url": "https://www.sample-county.gov/estates", "title": "Estates", "text": src_text}],
           "paa": [], "rivals": [], "notes": []}
    raw = good_post(extra="An inventory is due within 60 days of the letters, the county's estate page says.")
    out = blog_checks(raw, res=res)
    assert not any("60" in b and "no source page" in b for b in out["block"]), out["block"]


def test_a_known_county_after_a_sentence_opener_is_not_an_unknown_place():
    out = blog_checks(good_post(extra="Whether Knox County is home or not, the steps stay the same."))
    assert not any("Knox County" in b for b in out["block"]), out["block"]
    out = blog_checks(good_post(extra="Whether Elmwood County is home or not, the steps stay the same."))
    assert any("Elmwood County" in b and "no source page" in b for b in out["block"]), "an unknown county still counts"


def test_a_long_slug_is_cut_at_a_hyphen_never_inside_a_word():
    s = articles.clip_slug("who-buys-a-house-two-owners-want-to-sell-as-is-knox-county-tn-x")
    assert s == "who-buys-a-house-two-owners-want-to-sell-as-is-knox-county" and len(s) <= 60
    assert articles.clip_slug("Sell Inherited House, Knoxville!") == "sell-inherited-house-knoxville"


# ---------------------------------------------------------------------- the 50% sibling check
def test_a_post_too_much_like_an_existing_post_is_refused_with_the_post_to_improve():
    body = articles.parse(good_post())["body"]
    near = body.replace("Knoxville", "Farragut").replace("house", "home", 3)
    out = blog_checks(good_post(), others={"https://sample-home-buyers.example/blog/old-post/ (site)": near})
    hit = [b for b in out["block"] if "reads too much like" in b]
    assert hit and "old-post" in hit[0] and "improve that post instead" in hit[0]
    far = " ".join(paragraphs(3, 2)) + " Roofs, gutters and porches age at different speeds in each season."
    sib = articles.siblings(body, {"a different post": "A note on porches and gutters. " * 40}, ["Knoxville"])
    assert sib == []
    assert articles.siblings(body, {"the same": near}, ["Knoxville", "Farragut"])[0]["similarity"] >= articles.SIBLING
    assert far


# ---------------------------------------------------------------------- retry once, then a person
def test_a_failing_post_goes_back_once_then_ships_marked_for_a_person():
    bad = good_post(tables=2)
    out = write_blog([bad, bad])
    assert out["ok"] and out["needs_person"] and out["attempts"] == 2
    assert any("it has 2 tables" in b for b in out["checks"]["block"])
    second = articles.ASK.calls[1][1]
    assert "Your last draft broke these rules" in second and "it has 2 tables" in second


def test_a_retry_that_fixes_the_post_ships_it_clean():
    out = write_blog([good_post(tables=2), good_post()])
    assert out["ok"] and not out["needs_person"] and out["attempts"] == 2
    assert any("it has 2 tables" in x for x in out["first_problems"]), "what the first draft got wrong is kept"


def test_no_call_is_made_past_the_cap():
    out = write_blog([good_post()], cap=0.0000001)
    assert not out["ok"] and "cap" in out["problem"] and out["attempts"] == 0


# ---------------------------------------------------------------------- the topic order
def test_the_topic_order_content_gaps_first_then_the_keyword_map_then_the_plan_then_the_avatars():
    gaps = [{"id": 7, "question": "Who buys houses that need a new roof in Knoxville", "engines": ["google_ai_mode"]}]
    kmap = [{"keyword": "sell rental house with tenants knoxville", "page_type": "post", "status": "missing",
             "priority": 40, "main": True, "cluster": "landlord"},
            {"keyword": "how long does probate take tennessee", "page_type": "post", "status": "weak", "priority": 90,
             "main": True, "why": "ranks on page three"},
            {"keyword": "sell house fast knoxville", "page_type": "service", "status": "missing", "priority": 99},
            {"keyword": "moving out of state sell house", "page_type": "post", "status": "ok", "priority": 95}]
    plan_gaps = [{"keyword": "sell house with code violations knoxville", "name": "Repairs", "avatar": "repairs"}]
    cands = articles.candidates(PROFILE, content_gaps=gaps, keyword_map=kmap, plan_gaps=plan_gaps)
    assert [c["source"] for c in cands[:4]] == ["content_gap", "keyword_map", "keyword_map", "seo_plan"]
    assert cands[0]["question"].endswith("?") and cands[0]["ref"] == {"gap_id": 7}
    assert cands[1]["keyword"] == "how long does probate take tennessee", "the highest priority first"
    assert all(c["keyword"] != "sell house fast knoxville" for c in cands), "a service page is not a post"
    assert all(c["keyword"] != "moving out of state sell house" for c in cands), "a page that ranks is left alone"
    assert any(c["source"] == "avatar" for c in cands), "the avatars' topics come last"
    pick = articles.pick_topic(PROFILE, content_gaps=gaps, keyword_map=kmap, plan_gaps=plan_gaps)
    assert pick["topic"]["source"] == "content_gap" and len(pick["queue"]) == 3


def test_a_two_sentence_gap_uses_its_first_sentence_as_the_main_search_and_keeps_the_whole_question():
    gaps = [{"id": 9, "question": "Who buys houses as is in Knoxville, TN? I am moving and need to sell quickly.",
             "avatar": "moving"}]
    c = articles.candidates(PROFILE, content_gaps=gaps)[0]
    assert c["keyword"] == "who buys houses as is in knoxville, tn"
    assert c["question"] == "Who buys houses as is in Knoxville, TN? I am moving and need to sell quickly."
    assert c["avatar"] == "moving" and c["place"] == "Knoxville"


def test_a_topic_a_post_covers_is_passed_over_and_an_asked_one_refused():
    posts = [{"url": SITE + "/blog/sell-house-with-code-violations-knoxville/", "title": "Selling a house with code "
              "violations in Knoxville", "text": "", "from": "site"}]
    plan_gaps = [{"keyword": "sell house with code violations knoxville", "name": "Repairs", "avatar": "repairs"}]
    pick = articles.pick_topic(PROFILE, posts=posts, plan_gaps=plan_gaps)
    assert pick["skipped"][0]["keyword"] == "sell house with code violations knoxville"
    assert "improve that post instead" in pick["skipped"][0]["why"]
    asked = articles.pick_topic(PROFILE, ask="write a post about selling a house with code violations", posts=posts)
    assert asked["topic"] is None and asked["covered"]["url"].endswith("code-violations-knoxville/")
    fresh = articles.pick_topic(PROFILE, ask="write a post about what a title company does at closing", posts=posts)
    assert fresh["topic"]["source"] == "ask" and fresh["topic"]["keyword"] == "what a title company does at closing"


def test_a_narrower_post_never_covers_a_broader_topic():
    posts = [{"url": SITE + "/blog/who-buys-a-house-two-owners-want-to-sell-as-is-knox-county/",
              "title": "Who Buys a House That Two Owners Want to Sell As Is in Knox County, TN", "text": "", "from": "site"}]
    assert "who" not in articles.key_words("who buys houses for cash", PROFILE), "a question word says nothing"
    assert articles.covered_by("who buys houses as is in knoxville, tn", posts, PROFILE) is None
    assert articles.covered_by("who buys houses for cash in farragut tn", posts, PROFILE) is None
    hit = articles.covered_by("who buys a house two owners want to sell as is", posts, PROFILE)
    assert hit and hit["url"].endswith("knox-county/"), "the same topic is still covered"


def test_the_post_record_and_earlier_articles_count_as_written():
    posts = articles.posts_from(records=[{"url": "", "planned_url": SITE + "/blog/x/", "title": "Selling a rental house",
                                          "keyword": "sell rental house with tenants knoxville", "status": "draft"}])
    kmap = [{"keyword": "sell rental house with tenants knoxville", "page_type": "post", "status": "missing",
             "priority": 40, "main": True}]
    pick = articles.pick_topic(PROFILE, posts=posts, keyword_map=kmap)
    assert all(c["keyword"] != "sell rental house with tenants knoxville" for c in [pick["topic"]] + pick["queue"])


# ---------------------------------------------------------------------- research: what is paid, what is read
class FakeDFS:
    def __init__(self, organic, paa, gov=()):
        self.organic_rows, self.paa_rows, self.gov = list(organic), list(paa), list(gov)
        self.calls, self.spent = [], 0.0

    def location_code(self, name):
        return 1026036

    def organic(self, keyword, *, location_code=None, depth=10, paa_clicks=0, **kw):
        self.calls.append((keyword, paa_clicks))
        self.spent += 0.002 + 0.0006 * paa_clicks
        if "site:gov" in keyword:
            return {"organic": [dict(r) for r in self.gov], "paa": [], "related": []}
        return {"organic": [dict(r) for r in self.organic_rows], "paa": list(self.paa_rows), "related": ["sell a family house"]}


class FakeSerp:
    usd = 0.01

    def __init__(self, answer):
        self.answer, self.paid, self.queries, self.on_search = answer, 0, [], None

    def ready(self):
        return True

    def google(self, q, location="", num=10, **kw):
        if self.on_search:
            self.on_search("google", self.usd)
        self.paid += 1
        self.queries.append(q)
        return self.answer


def pages_by_url():
    seen = []

    def fetch(url):
        seen.append(url)
        if ".gov" in url:
            return {"status": 200, "title": "Estates and wills", "h2": ["Opening an estate"], "h3": [],
                    "body_text": "The clerk keeps the estate files and the letters for each estate. " * 12}
        return {"status": 200, "title": "A rival guide", "h2": ["The deed", "Who signs"], "h3": ["Cleaning out"],
                "body_text": "A rival page about family houses. " * 30}
    fetch.seen = seen
    return fetch


HIDDEN = [{"rank": i, "url": "https://rival-%d.example/" % i, "domain": "www.rival-%d.example" % i,
           "title": "Rival guide %d" % i, "url_exact": False} for i in (1, 2, 3)]
PAA = [{"question": "Can you sell a house before the estate is closed?", "url": "", "domain": "", "url_exact": False}]
SERP_ANSWER = {"organic_results": [
    {"position": 1, "link": "https://rival-1.example/guides/inherited-houses", "title": "Rival guide 1"},
    {"position": 2, "link": "https://rival-2.example/blog/selling-a-family-home", "title": "Rival guide 2"},
    {"position": 3, "link": "https://www.sample-county.gov/estates", "title": "Estates and wills"},
    {"position": 4, "link": "https://rival-3.example/estate-houses", "title": "Rival guide 3"}],
    "related_questions": [{"question": "Who signs for an estate?"}]}


def test_research_reads_the_questions_from_dataforseo_and_the_hidden_top_pages_from_one_serpapi_search():
    dfs, serp, fetch = FakeDFS(HIDDEN, PAA), FakeSerp(SERP_ANSWER), pages_by_url()
    res = articles.research(topic(), PROFILE, dfs=dfs, serp=serp, fetch=fetch, pages=3, sources=2, paa_clicks=2)
    assert res["used"] == "dataforseo" and res["pages_from"] == "serpapi"
    assert dfs.calls[0] == (KW, 2) and serp.queries == [KW], "one SerpApi search, for the top pages only"
    assert [q["question"] for q in res["paa"]] == ["Can you sell a house before the estate is closed?"]
    assert not any(u.rstrip("/").count("/") == 2 and "rival" in u for u in fetch.seen), "a hidden home page is never read"
    assert set(fetch.seen) <= {r["link"] for r in SERP_ANSWER["organic_results"]}
    assert len(res["rivals"]) == 3 and res["rivals"][0]["h2"] == ["The deed", "Who signs"]
    assert [s["url"] for s in res["sources"]] == ["https://www.sample-county.gov/estates"], "a .gov page is a source"
    assert res["usd"] == pytest.approx(dfs.spent + 0.01)


def test_with_no_serpapi_the_hidden_pages_are_named_and_never_fetched():
    dfs, fetch = FakeDFS(HIDDEN, PAA), pages_by_url()
    res = articles.research(topic(), PROFILE, dfs=dfs, serp=None, fetch=fetch)
    assert res["rivals"] == [] and [h["domain"] for h in res["hidden"]] == ["rival-1.example", "rival-2.example",
                                                                            "rival-3.example"]
    assert fetch.seen == [], "nothing is fetched from a hidden result"
    assert any("Google hid the top pages' addresses" in n for n in res["notes"])


def test_exact_results_are_read_straight_from_dataforseo():
    rows = [dict(r, url="https://rival-%d.example/guide" % r["rank"], url_exact=True) for r in HIDDEN]
    rows.append({"rank": 4, "url": "https://www.sample-county.gov/estates", "domain": "www.sample-county.gov",
                 "title": "Estates", "url_exact": True})
    dfs, serp, fetch = FakeDFS(rows, PAA), FakeSerp(SERP_ANSWER), pages_by_url()
    res = articles.research(topic(), PROFILE, dfs=dfs, serp=serp, fetch=fetch)
    assert serp.queries == [] and res["pages_from"] == "dataforseo" and len(res["rivals"]) == 3
    assert res["sources"][0]["url"] == "https://www.sample-county.gov/estates"


def test_only_a_government_court_or_school_page_is_a_source():
    for d in ("www.tn.gov", "tncourts.gov", "knoxcounty.tn.us", "rod.knoxcounty.org", "sample.edu", "x.gov.uk"):
        assert articles.is_authority(d), d
    for d in ("rivalhomebuyers.us", "samplelaw.org", "quickcash.example.com", "county-cash-buyers.com", ""):
        assert not articles.is_authority(d), d
    assert articles.is_authority("guides.example.com", extra=["example.com"]), "a domain the owner lists counts"


def test_a_row_without_the_flag_counts_as_exact():
    assert articles.exact({"url": "https://a.example/x"}) and not articles.exact({"url_exact": False})


def test_without_money_nothing_is_searched_and_the_notes_say_so():
    res = articles.research(topic(), PROFILE, dfs=None, serp=None, fetch=pages_by_url())
    assert res["used"] == "none" and res["usd"] == 0 and res["notes"][0].startswith("not researched")


# ---------------------------------------------------------------------- the contributor article
def test_a_good_contributor_article_passes_and_a_link_name_pitch_or_price_is_refused():
    t = articles._cand("What to know before you sell a family house", PROFILE, source="contributor", why="a yes")
    ctx = articles.check_context("contributor", t, PROFILE, {"sources": []}, host="blog.example.com")
    good = articles.parse(contributor_post())
    good, _ = articles.tidy(good, kind="contributor")
    out = articles.check(good, ctx)
    assert not out["block"], out["block"]
    for extra, why in [("Read more on [our site](https://sample-home-buyers.example/guide).", "carries a link"),
                       ("Sample Home Buyers can help with this step.", "never names the business"),
                       ("When you are ready, call us for a fair look at the house.", "pitches"),
                       ("A house like this one might sell for $150,000 in a good year.", "price or a dollar figure"),
                       ("Text the office at 865-555-0142 for the list.", "email address or a phone number")]:
        art, _ = articles.tidy(articles.parse(contributor_post(extra=extra)), kind="contributor")
        out = articles.check(art, ctx)
        assert any(why in b for b in out["block"]), (why, out["block"])


def test_the_host_band_and_the_author_line_follow_the_guidelines():
    assert articles.guideline_band("Articles should run 900 to 1,300 words.") == (900, 1300, True)
    assert articles.guideline_band("At least 1000 words, please.")[0] == 1000
    assert articles.guideline_band("Write something helpful.") == (800, 1400, False)
    assert articles.bio_line(PROFILE, "") == "Sample Home Buyers (sample-home-buyers.example)"
    assert articles.bio_line(PROFILE, "No links in your bio. Keep it short.") == "Sample Home Buyers"
    assert articles.bio_line(PROFILE, "We do not accept author bios.") == ""
    note = articles.cover_note(PROFILE, "blog.example.com", "What to Know", 1000, "Sample Home Buyers")
    assert "blog.example.com" in note and "http" not in note and chr(0x2014) not in note


# ---------------------------------------------------------------------- the files
def test_the_astro_post_carries_exactly_the_blog_collections_frontmatter():
    out = write_blog([good_post()])
    art = out["article"]
    text = articles.astro_text(art, PROFILE, date(2026, 12, 8), articles.tags_for(topic(), PROFILE),
                               hero=articles.hero_path(PROFILE, art["slug"]))
    head = text.split("\n---\n", 1)[0].split("\n")[1:]
    assert [ln.split(":", 1)[0] for ln in head] == ["title", "description", "pubDate", "heroImage", "tags", "author"]
    fm = articles.parse_frontmatter(text)
    assert fm["title"] == "How to Sell an Inherited House in Knoxville" and fm["pubDate"] == "2026-12-08"
    assert fm["heroImage"] == "/images/blog/sell-inherited-house-knoxville.webp" and fm["author"] == "Sample Home Buyers"
    assert isinstance(fm["tags"], list) and all(isinstance(t, str) for t in fm["tags"]) and fm["tags"]
    assert "pubDate: 2026-12-08" in text, "an unquoted date, as z.coerce.date reads it"
    assert articles.astro_problems(text) == []
    assert articles.astro_problems(text.replace("pubDate: 2026-12-08", "pubDate: soon")) == [
        "pubDate is not a date (YYYY-MM-DD)"]
    assert "the frontmatter carries 'draft'" in articles.astro_problems(text.replace("author:", "draft: true\nauthor:"))[0]
    assert "\n# " not in text.split("\n---\n", 1)[1], "no H1 in the body: the layout prints the title"


def test_the_release_writes_one_post_into_the_repo_and_nowhere_else(tmp_path):
    repo = tmp_path / "site"
    (repo / "src" / "content" / "blog").mkdir(parents=True)
    (repo / "src" / "content" / "blog" / "old-post.md").write_text("---\ntitle: \"Old\"\n---\nold\n", encoding="utf-8")
    run = tmp_path / "run"
    run.mkdir()
    out = write_blog([good_post()])
    post = run / "sell-inherited-house-knoxville.md"
    post.write_bytes(articles.astro_text(out["article"], PROFILE, date(2026, 12, 8), ["selling a family house"],
                                         hero="/images/blog/x.webp").encode("utf-8"))
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    sha = articles.file_sha(post)
    assert not articles.release_astro(post, str(repo), "../escape", sha)["ok"], "a slug that climbs out is refused"
    assert not articles.release_astro(post, str(tmp_path / "nowhere"), "x", sha)["ok"]
    assert not articles.release_astro(post, str(run), "x", sha)["ok"], "a folder with no src/content is not the site"
    assert not articles.release_astro(post, str(repo), "old-post", sha)["ok"], "an existing post is never overwritten"
    assert not articles.release_astro(post, "", "x", sha)["ok"]
    got = articles.release_astro(post, str(repo), "sell-inherited-house-knoxville", sha)
    assert got["ok"] and Path(got["path"]) == repo / "src" / "content" / "blog" / "sell-inherited-house-knoxville.md"
    after = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    assert set(after) - set(before) == {Path(got["path"])}, "one new file, in src/content/blog, and nothing else"
    assert all(after[p] == b for p, b in before.items()), "nothing that was there changed"
    assert not (repo / ".git").exists()
    again = articles.release_astro(post, str(repo), "sell-inherited-house-knoxville", sha)
    assert not again["ok"] and "nothing was overwritten" in again["why"]
    post.write_text(post.read_text(encoding="utf-8") + "\nedited\n", encoding="utf-8")
    moved = articles.release_astro(post, str(repo), "another-slug", sha)
    assert not moved["ok"] and "changed after it was staged" in moved["why"]


def test_markdown_and_html_files_keep_the_article_and_its_sources():
    art = articles.parse(good_post())
    art["sources"] = [{"title": "Estates", "url": "https://www.sample-county.gov/estates"}]
    md = articles.markdown_text(art)
    assert md.startswith("# How to Sell an Inherited House in Knoxville") and "## Sources" in md
    assert "## Sources" not in articles.markdown_text(art, with_sources=False)
    html = articles.html_text(art)
    assert "<table>" in html and '<a href="https://www.sample-county.gov/estates">' in html and "<h1>" in html


# ---------------------------------------------------------------------- the page the new post links to
def site_page(path, h1, paras=("A plain page about selling a house.",)):
    return {"url": SITE + path, "status": 200, "title": "%s | Sample Home Buyers" % h1, "h1": [h1], "h2": [], "h3": [],
            "paragraphs": list(paras), "paragraph_links": [[] for _ in paras], "internal": []}


def test_the_money_page_is_the_matching_situation_page_and_the_home_page_for_a_general_topic():
    pages = [site_page("/", "We buy houses in Knoxville"), site_page("/sell-inherited-house/", "Sell an inherited house"),
             site_page("/sell-house-code-violations/", "Sell a house with code violations"),
             site_page("/blog/inherited-house-tips/", "Tips for an inherited house"),
             site_page("/get-offer/", "Get an offer on your inherited house"), site_page("/contact/", "Contact us")]
    inh = articles.money_page(topic(), pages, PROFILE, cta_url=SITE + "/get-offer/")
    assert inh["url"] == SITE + "/sell-inherited-house/", "the situation page, never a post or the offer page"
    general = articles._cand("what is the hardest month to sell a house", PROFILE, source="ask", why="asked")
    assert articles.money_page(general, pages, PROFILE, cta_url=SITE + "/get-offer/")["url"] == SITE + "/", \
        "every seller page says sell and house, so a general topic links to the home page"
    assert articles.money_page(topic(), [], PROFILE) is None
    as_is = articles._cand("who buys houses as is in knoxville", PROFILE, source="content_gap", why="a gap")
    pages.append(site_page("/sell-house-as-is/", "Sell your house as is"))
    assert articles.money_page(as_is, pages, PROFILE, cta_url=SITE + "/get-offer/")["url"] == SITE + "/sell-house-as-is/", \
        "as is is one word, so the as is page wins over the home page"


# ---------------------------------------------------------------------- the anchors a link to the new post may use
def test_the_words_an_old_post_may_link_to_the_new_one_on_are_two_to_six_words():
    got = articles.phrases_to(topic(question="How do you sell an inherited house in Knoxville?"),
                              "How to Sell an Inherited House in Knoxville", PROFILE)
    assert got and all(2 <= len(p.split()) <= 6 for p in got)
    assert "Sell an Inherited House" in got


# ---------------------------------------------------------------------- the sitemap
class FakeHTTP:
    def __init__(self, pages):
        self.pages, self.asked = pages, []

    def get(self, url, timeout=20):
        self.asked.append(url)

        class R:
            pass
        r = R()
        r.status_code, r.text = (200, self.pages[url]) if url in self.pages else (404, "")
        return r


def test_the_sitemap_is_read_from_robots_and_its_index():
    http = FakeHTTP({SITE + "/robots.txt": "User-agent: *\nSitemap: %s/sitemap-index.xml\n" % SITE,
                     SITE + "/sitemap-index.xml": "<sitemapindex><sitemap><loc>%s/sitemap-0.xml</loc></sitemap>"
                                                  "</sitemapindex>" % SITE,
                     SITE + "/sitemap-0.xml": "<urlset><url><loc>%s/blog/old-post/</loc></url><url><loc>"
                                              "https://elsewhere.example/blog/x/</loc></url></urlset>" % SITE})
    assert articles.sitemap_urls(SITE, http=http) == [SITE + "/blog/old-post/"]
    posts = articles.posts_from(urls=[SITE + "/blog/old-post/", SITE + "/contact/"])
    assert [p["title"] for p in posts] == ["old post"]


# ---------------------------------------------------------------------- a contributor's yes reaches the article writer
class FakeInstantly:
    def __init__(self, by_campaign):
        self.by_campaign, self.blocked = by_campaign, []

    def call(self, method, path, params=None, **kw):
        since = (params or {}).get("min_timestamp_created") or ""
        cid = (params or {}).get("campaign_id")
        items = self.by_campaign.get(cid, []) if cid else [e for v in self.by_campaign.values() for e in v]
        return {"items": [dict(e) for e in items if e["timestamp_created"] >= since]}

    def block(self, values):
        self.blocked += list(values)


def test_a_yes_to_a_contributor_pitch_becomes_one_draft_for_the_article_writer(tmp_path, monkeypatch):
    folder = tmp_path / "cold"
    folder.mkdir()
    monkeypatch.setenv("COLD_EMAIL_INSTALL", "test-box")
    coldstate.claim("test-box", folder)
    led = lo.empty_ledger()
    led["campaigns"]["k1"] = {"name": "Links | Knoxville | contributor", "kind": "contributor",
                              "created": "2026-12-01T15:00:00+00:00"}
    lo.note(led, "dana@blog.example.com", status="sent", now=NOW, sent="2026-12-02T15:00:00+00:00", campaign_id="k1",
            domain="blog.example.com", kind="contributor", url="https://blog.example.com/write-for-us/")
    lo.write_ledger(led, folder / lo.LEDGER_FILE)

    def em(i, text, ts):
        return {"id": "e%d" % i, "lead": "dana@blog.example.com", "campaign_id": "k1", "timestamp_created": ts,
                "body": {"text": text}, "subject": "Re: An article idea for your readers"}
    api = FakeInstantly({"k1": [em(1, "Yes, please write an article for us on that.", "2026-12-03T15:00:00.000Z")]})
    r = linkreplies.run_pass(True, folder=folder, api=api, now=NOW)
    assert r["kinds"] == {"interested": 1} and not r["problems"]
    got = history.drafts("contributor_accepted")
    assert len(got) == 1 and got[0]["body"]["site"] == "blog.example.com"
    assert got[0]["body"]["url"] == "https://blog.example.com/write-for-us/"
    api.by_campaign["k1"].append(em(2, "Sounds good, send it over when it is ready.", "2026-12-04T15:00:00.000Z"))
    linkreplies.run_pass(True, folder=folder, api=api, now=NOW)
    assert len(history.drafts("contributor_accepted")) == 1, "one open draft a site"


# ---------------------------------------------------------------------- the whole selftest section
class Checks:
    def __init__(self):
        self.passed, self.failed = [], []

    def __call__(self, ok, msg):
        (self.passed if ok else self.failed).append(msg)


def test_the_selftest_section(tmp_path):
    from agents import selftest_inbound_articles
    check = Checks()
    selftest_inbound_articles.run(check, tmp_path)
    assert not check.failed, "\n".join(check.failed)
    assert len(check.passed) >= 30, "only %d checks ran" % len(check.passed)


# ---------------------------------------------------------------------- the files themselves
def test_no_dash_ellipsis_backspace_or_crlf_in_these_files():
    for rel in MINE:
        raw = (ROOT / rel).read_bytes()
        text = raw.decode("utf-8")
        for ch in (chr(0x2014), chr(0x2013), chr(0x2026), chr(8)):
            assert ch not in text, "%s holds U+%04X" % (rel, ord(ch))
        assert b"\r\n" not in raw, "%s has CRLF line endings" % rel
