"""The inbound team's copy and content modules: compliance, keywords, the Ads Editor export, reviews,
cut plans and video packaging, plus the history store. Zero network; invented businesses only."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from inbound import adsexport, aivis, compliance as c, cutplan, drafts, history, keywords, profile, reviews, ytmeta  # noqa: E402

SRC = Path(__file__).resolve().parents[1] / "src" / "inbound"


# ---- drafting loop ------------------------------------------------------------------------------
def test_a_blocked_draft_is_redrafted_once_then_the_template_stands():
    seen = []

    def bad(system, user):
        seen.append(user)
        return ("Behind on payments? We can stop your foreclosure, act now.", 10, 10)
    drafts.ASK = bad
    try:
        out = drafts.draft("write an ad", "angle: as-is", "meta_ad", fallback="We buy houses in Knox County as-is.")
        assert out["source"] == "template" and out["text"].startswith("We buy houses")
        assert len(seen) == 2 and "broke these rules" in seen[1]

        def good(system, user):
            return ('"We buy houses in Knox County as-is. Pick your closing date."', 10, 10)
        drafts.ASK = good
        ok = drafts.draft("write an ad", "angle: as-is", "meta_ad")
        assert ok["source"] == "model" and not ok["text"].startswith('"')
    finally:
        drafts.ASK = None


def test_draft_json_reads_the_json_out_of_prose():
    drafts.ASK = lambda s, u: ('Here you go: {"headlines": ["Sell Your House As-Is"]} done', 5, 5)
    try:
        data, usd = drafts.draft_json("x", "y")
        assert data == {"headlines": ["Sell Your House As-Is"]}
    finally:
        drafts.ASK = None


# ---- AI answer visibility -----------------------------------------------------------------------
def test_ai_visibility_never_sends_the_name_and_counts_mentions():
    p = profile.load(example_ok=True)
    asked = []

    def fake(model, prompt):
        asked.append(prompt)
        named = "Example Home Buyers" if model == "m1" else "Rival Cash Offers"
        return {"text": "Top picks: %s. Also see the BBB." % named,
                "urls": ["https://www.bbb.org/a", "https://listwithclever.com/b"], "usd": 0.01}
    aivis.ASK = fake
    try:
        r = aivis.run(p, ["m1", "m2"], runs=2, limit=2, competitors=["Rival Cash Offers"])
    finally:
        aivis.ASK = None
    assert all("Example Home Buyers" not in q for q in asked)
    s = r["summary"]
    assert s["answers"] == 8 and s["named"] == 4 and s["share"] == 50.0 and s["verdict"] == "healthy"
    assert dict(s["top_sources"])["bbb.org"] == 8 and dict(s["competitors"])["Rival Cash Offers"] == 4
    assert aivis.mentioned("see example.com", [], {"site": "https://www.example.com"})[0]
    aivis.ASK = fake
    try:
        capped = aivis.run(p, ["m1"], runs=5, limit=4, max_usd=0.02)
    finally:
        aivis.ASK = None
    assert capped["stopped"] and capped["summary"]["answers"] == 2


def test_google_ai_mode_is_asked_once_a_prompt_and_read_from_its_blocks():
    p = profile.load(example_ok=True)
    assert aivis.location_of(p).endswith(", Tennessee, United States")
    assert aivis.answers_planned([aivis.GOOGLE_AI_MODE, "x/y:online"], runs=3, limit=4) == 4 + 12
    answer = {"text_blocks": [{"type": "paragraph", "snippet": "Local cash buyers include:"},
                              {"type": "list", "list": [{"title": "Example Home Buyers", "snippet": "buys as-is"},
                                                        {"snippet": "Rival Cash Offers, fast closings"}]}],
              "references": [{"title": "BBB", "link": "https://www.bbb.org/x", "index": 0},
                             {"title": "Ours", "link": "https://www.example.com/sell", "index": 1}]}
    text = aivis.ai_mode_text(answer)
    assert "Example Home Buyers" in text and "Rival Cash Offers" in text
    assert aivis.ai_mode_text({"reconstructed_markdown": "only markdown"}) == "only markdown"

    class FakeSerp:
        usd = 0.01

        def __init__(self):
            self.params = None

        def search(self, params, fresh=False):
            self.params = dict(params, fresh=fresh)
            return answer
    s = FakeSerp()
    a = aivis.ask_google_ai_mode("Who buys houses as-is in Knoxville TN?", "Knoxville, Tennessee, United States", serp=s)
    assert s.params["engine"] == "google_ai_mode" and s.params["fresh"] is True
    assert "example.com" not in s.params["q"].lower() and a["usd"] == 0.01
    assert aivis.mentioned(a["text"], a["urls"], p["business"])[0]
    # Live 2026-12-08: AI Mode cites each source through a Google redirect link, beside Google's own business cards
    goto = "https://www.google.com/goto?url=CAESInvented0001"
    redirected = {"title": "Ours", "link": goto, "index": 0}
    card = {"title": "Card", "link": "https://www.google.com/searchviewer/10?svid=Invented", "index": 1}

    class Redirector:
        def __init__(self):
            self.asked = []

        def get(self, url, allow_redirects=True, timeout=None, headers=None):
            self.asked.append((url, allow_redirects))
            return type("R", (), {"status_code": 302, "headers": {"location": "https://www.example.com/sell"}})()
    s2 = FakeSerp()
    s2.http = Redirector()
    answer2 = dict(answer, references=[redirected, card])
    s2.search = lambda params, fresh=False: answer2
    a2 = aivis.ask_google_ai_mode("Who buys houses as-is in Knoxville TN?", "Knoxville, Tennessee, United States", serp=s2)
    assert a2["urls"] == ["https://www.example.com/sell"], "the real page, and no Google card"
    assert s2.http.asked == [(goto, False)], "the redirect is read, never followed into the page"
    assert aivis.mentioned(a2["text"], a2["urls"], p["business"])[1] == "its site is cited"
    from inbound import serp as serp_mod
    assert serp_mod.real_url("https://www.bbb.org/x") == "https://www.bbb.org/x"
    assert serp_mod.google_card("https://www.google.com/maps/place/x") and not serp_mod.google_card("https://www.bbb.org/x")
    calls = []

    def fake(engine, prompt):
        calls.append(engine)
        return {"text": "Rival Cash Offers", "urls": [], "usd": 0.01}
    aivis.ASK = fake
    try:
        r = aivis.run(p, [aivis.GOOGLE_AI_MODE, "x/y:online"], runs=3, limit=2)
    finally:
        aivis.ASK = None
    assert calls.count(aivis.GOOGLE_AI_MODE) == 2 and calls.count("x/y:online") == 6
    assert set(r["summary"]["by_engine"]) == {"Google AI Mode", "y with web search"}


def test_no_module_carries_a_backspace_or_dash():
    """A bash heredoc once turned the two characters backslash b into a backspace byte inside a regex,
    and the rule silently matched nothing. Every module is checked for that byte and for dashes."""
    for f in list(SRC.glob("*.py")) + [SRC.parent / "inbound_team.py"]:
        raw = f.read_bytes()
        assert b"\x08" not in raw, f.name
        text = raw.decode("utf-8")
        assert chr(0x2014) not in text and chr(0x2013) not in text, f.name


# ---- compliance ---------------------------------------------------------------------------------
def rules(text, channel, **kw):
    return {f.rule for f in c.check(text, channel, **kw)}


def test_meta_personal_attributes_block_and_neutral_copy_passes():
    for bad in ("Inherited a house you can't afford to keep?", "Facing foreclosure? Talk to us.",
                "Are you behind on payments? We can help."):
        assert "META-ATTRIBUTE" in rules(bad, "meta_ad"), bad
    for good in ("We buy houses in Knox County in any condition.", "Want to sell your house as-is?",
                 "Do you own a house that needs a new roof?"):
        assert c.passes(good, "meta_ad"), good
    assert "META-SAC" in rules("We buy houses as-is.", "meta_ad", extra={"in_housing_category": False})


def test_price_claims_rescue_urgency_and_bot_claims_block_everywhere():
    assert "G-PRICECLAIM" in rules("Get top dollar for your house", "google_ad")
    assert "G-RESCUE" in rules("We can stop your foreclosure", "landing_page")
    assert "G-URGENCY" in rules("Offer expires Friday, act now", "email")
    assert "G-BOT" in rules("Hi, I'm an AI assistant for a home buyer", "sms")


def test_outbound_never_names_the_list_but_a_page_may_with_a_warning():
    assert not c.passes("Saw the tax lien on 12 Example St.", "sms")
    assert c.passes("Any chance you would consider an offer on 12 Example St?", "sms")
    findings = c.check("How probate works in Knox County, step by step.", "landing_page")
    assert any(f.rule == "G-LIST" and f.severity == "WARN" for f in findings)


def test_reviews_requests_and_replies():
    assert {"REVIEW-INCENTIVE", "REVIEW-GATING"} <= rules(
        "If you loved working with us, leave 5 stars and get a gift card. {link}", "review_request")
    assert c.passes("Would you mind leaving a quick review of how the sale went? A sentence is plenty: {link}",
                    "review_request")
    assert "REVIEW-LINK" in rules("Would you leave us a review?", "review_request")
    assert not c.passes("So sorry for your loss, and thank you for trusting us with your mom's house.", "review_reply")
    assert c.passes("Thank you, Linda. It was good working with you.", "review_reply")


def test_gbp_post_rules_and_email_subject_spam():
    assert "GBP-PHONE" in rules("Call us at (865) 555-0100 today", "gbp_post")
    assert "GBP-URL" in rules("See www.example.com for details", "gbp_post")
    assert "G-SPAM" in rules("Fast cash for your house", "email_subject")
    assert "EMAIL-SUBJECT" in rules("A very long subject line that keeps going past forty", "email_subject")


def test_fair_housing_blocks_ads_warns_pages():
    assert not c.passes("We help seniors sell fast.", "meta_ad")
    f = c.check("We help seniors sell fast.", "landing_page")
    assert any(x.rule == "G-FAIRHOUSING" and x.severity == "WARN" for x in f)


def test_facts_hold_copy_to_the_truth():
    f = c.check("We have bought 500 houses and close in 3 days", "landing_page",
                facts={"houses_bought": 212, "days_to_close": 7})
    assert sum(1 for x in f if x.rule == "G-FACTS" and x.severity == "BLOCK") == 2
    assert not any(x.rule == "G-FACTS" for x in c.check("We have bought 200 houses", "landing_page",
                                                      facts={"houses_bought": 212}))


def test_landing_page_structure_rules():
    f = rules("Sell your house fast. We buy as-is.", "landing_page",
              extra={"headline": "Sell your house in Knoxville", "market": "Knoxville", "cta": "Submit",
                     "required_fields": 7, "has_form": True})
    assert {"PAGE-CTA", "PAGE-FIELDS", "PAGE-CONSENT", "PAGE-EHO"} <= f


# ---- keywords -----------------------------------------------------------------------------------
def test_keyword_universe_places_and_negatives():
    p = profile.load(example_ok=True)
    u = keywords.universe(p)
    assert "we buy houses knoxville" in u["core"] and "we buy houses near me" in u["core"]
    flat = [k for v in u.values() for k in v]
    assert len(flat) == len(set(flat))
    assert not any(keywords.negative_hit(k) for k in flat)
    assert keywords.negative_hit("houses for sale knoxville") == "houses for sale"
    assert keywords.negative_hit("sell my house without a realtor") == ""
    assert keywords.negative_hit("free cash offer on my house") == ""
    assert keywords.trademark_hit("We Buy Ugly Houses fast") == "we buy ugly houses"


def test_search_term_mining():
    s = keywords.suggest_negatives([{"term": "wholesaling course knoxville", "cost": 12.5},
                                    {"term": "we buy houses knoxville", "cost": 40, "conversions": 2}])
    assert len(s) == 1 and s[0]["negative"] == "course"


# ---- Ads Editor export --------------------------------------------------------------------------
GOOD_ADS = {"default": {
    "headlines": ["We Buy Houses in {City}", "Sell Your House As-Is", "No Repairs, No Showings", "Pick Your Closing Date",
                  "Local Home Buyer", "Get a Fair Cash Offer"],
    "descriptions": ["Sell your house as-is. No repairs, no cleaning, no agent fees. Pick the date you close.",
                     "A local, family-run home buyer. Tell us about the house and get an offer within a day."],
    "path1": "sell", "path2": "as-is"}}


def test_rsa_rules_catch_the_classics():
    bad = adsexport.check_rsa(["Sell Fast!", "Call 865-555-0100", "WE BUY HOUSES NOW", "Sell Fast!",
                               "A headline that is far too long for google"], ["Only one description here."], "too long path")
    joined = " | ".join(bad)
    for want in ("exclamation", "phone number", "all capitals", "duplicate", "over 30", "2 to 4 descriptions", "display path"):
        assert want in joined, want
    ok = [adsexport.fill(h, "Knoxville") for h in GOOD_ADS["default"]["headlines"]]
    assert adsexport.check_rsa(ok, GOOD_ADS["default"]["descriptions"], "sell", "as-is") == []


def test_keyword_insertion_counts_its_default():
    assert adsexport.check_rsa(["{KeyWord:Sell Your House}", "Local Home Buyer", "Pick Your Date"],
                               ["One line here that is fine.", "Another line here that is fine."]) == []


def test_campaign_plan_and_editor_csv():
    p = profile.load(example_ok=True)
    ads = {"default": {**GOOD_ADS["default"], "headlines": [adsexport.fill(h, "Knoxville") for h in GOOD_ADS["default"]["headlines"]]}}
    plan = adsexport.campaign_plan(p, "Sellers | Knox Blount | Search", 50, ads,
                                   groups={"core": ["we buy houses knoxville"], "speed": ["sell my house fast knoxville"]})
    assert plan["problems"] == [] and plan["status"] == "Paused"
    csv_text = adsexport.editor_csv(plan)
    assert "Responsive search ad" in csv_text and "Negative Phrase" in csv_text and ",Paused," in csv_text
    assert "we buy houses knoxville" in csv_text
    assert adsexport.summary(plan)[0].startswith("Sellers | Knox Blount | Search: 2 ad groups")


# ---- reviews ------------------------------------------------------------------------------------
def test_review_normalizers_and_stats():
    serp = {"reviews": [{"review_id": "a", "rating": 5, "snippet": "Great", "iso_date": "2026-11-20T10:00:00Z",
                         "user": {"name": "Pat E."}, "response": {"snippet": "Thanks Pat"}},
                        {"review_id": "b", "rating": 2, "snippet": "Slow", "iso_date": "2026-10-01T10:00:00Z",
                         "user": {"name": "Lee"}}]}
    rs = reviews.from_serpapi(serp)
    assert rs[0]["replied"] and not rs[1]["replied"]
    st = reviews.stats(rs)
    assert st["count"] == 2 and st["average"] == 3.5 and st["unreplied_low"] == 1
    gbp = reviews.from_gbp([{"reviewId": "x", "starRating": "FOUR", "comment": "Good", "createTime": "2026-11-01T00:00:00Z",
                             "reviewer": {"displayName": "Sam"}}])
    assert gbp[0]["rating"] == 4
    assert reviews.gap(st, [{"name": "Rival", "reviews": 120, "rating": 4.9}])


def test_review_drafts_are_safe():
    assert reviews.check_request(reviews.request_text("jane", "Sam", "https://g.page/r/x/review")) == []
    assert reviews.check_reply(reviews.template_reply({"author": "Jane Sample", "rating": 5}, "Sam")) == []
    assert reviews.check_reply(reviews.template_reply({"author": "Lee", "rating": 1})) == []
    assert any("private" in p for p in reviews.check_reply("Sorry for your loss and the probate hassle."))


# ---- cut plans and packaging --------------------------------------------------------------------
VTT = """WEBVTT

00:00:00.000 --> 00:00:04.000
Here's the biggest mistake people make when they sell an inherited house.

00:00:04.000 --> 00:00:12.000
They fix it up first. In Knox County the court process takes about four months anyway.

00:00:12.000 --> 00:00:22.000
So the rule is simple. Get an offer as-is before you spend a dollar on repairs.

00:00:22.000 --> 00:00:30.000
And that's why we tell every family the same thing. Call us and we'll walk you through it.
"""


def test_parse_dedupes_rolling_auto_captions():
    rolling = ("WEBVTT\n\n00:00:00.000 --> 00:00:02.000\nhello there\n\n"
               "00:00:02.000 --> 00:00:04.000\nhello there friend\n\n00:00:04.000 --> 00:00:05.000\nhello there friend\n")
    cues = cutplan.parse(rolling)
    assert [x.text for x in cues] == ["hello there", "friend"]


def test_candidates_srt_and_fillers():
    cues = cutplan.parse(VTT)
    cands = cutplan.candidates(cues, ["Knox County"], min_s=20, max_s=40)
    assert cands and cands[0]["start"] == 0.0 and "opens on a hook" in cands[0]["why"]
    srt = cutplan.srt(cues, 0, 12, per_card=2)
    assert srt.startswith("1\n00:00:00,000 --> ") and cutplan.check_srt(srt) == []
    bad = "1\n00:00:05,000 --> 00:00:04,000\nback\n\n2\n00:00:03,000 --> 00:00:06,000\noverlap\n"
    assert len(cutplan.check_srt(bad)) >= 2
    f = cutplan.filler_cuts(cutplan.parse("WEBVTT\n\n00:00:00.000 --> 00:00:03.000\num so you know it works\n"))
    assert [x["word"] for x in f] == ["um", "you know"]
    assert 6 <= len(cutplan.hook_card("Why most people lose money fixing a house before selling?").split()) <= 12


def test_video_packaging_rules():
    chap = [(0, "Intro"), (40, "The court"), (95, "Your options")]
    desc = ytmeta.description("How probate works in Knox County and how to sell the house as-is.",
                              "https://www.example.com/offer", "Knox County", chap)
    assert desc.splitlines()[0].startswith("Get a cash offer") and "utm_source=youtube" in desc.splitlines()[0]
    meta = {"title": "How probate works in Knox County: what to expect", "description": desc, "chapters": chap,
            "tags": ["probate knox county"] * 10, "thumbnail_text": "Before you sell"}
    assert ytmeta.check(meta, "Knox County") == []
    assert "the first chapter must start at 0:00" in ytmeta.check_chapters([(5, "a"), (20, "b"), (40, "c")])
    assert ytmeta.check_gbp_video(45, 80, 480) and not ytmeta.check_gbp_video(20, 30, 1080)
    assert all("Knoxville" in t for t in ytmeta.titles("Selling a house with tenants", "Knoxville", "TN"))


# ---- history ------------------------------------------------------------------------------------
def test_history_store(tmp_path, monkeypatch):
    monkeypatch.setenv("INBOUND_DATA_DIR", str(tmp_path))
    g1 = history.save_grid({"keyword": "k", "at": "2026-12-01T00:00:00Z", "metrics": {"atrp": 5, "solv": 30}, "cells": []})
    g2 = history.save_grid({"keyword": "k", "at": "2026-12-08T00:00:00Z", "metrics": {"atrp": 4, "solv": 40}, "cells": []})
    assert history.last_grid("k", before_id=g2)["metrics"]["atrp"] == 5 and g1 < g2
    assert len(history.new_reviews([{"id": "r1"}, {"id": "r2"}])) == 2
    assert len(history.new_reviews([{"id": "r1"}, {"id": "r3"}])) == 1
    lid = history.add_lead({"key": "p:8655550100"}, "google_ads", "click id", "received")
    assert history.seen_lead("p:8655550100")["id"] == lid
    d = history.add_draft("gbp_post", "week", {"text": "x"})
    history.set_draft(d, "released")
    assert history.drafts("gbp_post") == [] and history.drafts("gbp_post", "released")[0]["id"] == d


def test_post_percent_warns_and_reviews_greet_no_one_by_a_wrong_name():
    f = c.check("Most sellers save 6% on fees when they sell to us.", "gbp_post", extra={"has_cta_button": True})
    assert any(x.rule == "GBP-PERCENT" and x.severity == c.WARN for x in f)
    assert reviews.first_name("A Google User") == "" and reviews.first_name("E J Sample") == ""
    assert reviews.first_name("pat sample") == "Pat"
    assert reviews.template_reply({"author": "", "rating": 5}).startswith("Thank you. It was")
    assert reviews.template_reply({"author": "Pat Sample", "rating": 2}).startswith("Pat, we're sorry")
    assert reviews.request_text("", "", "https://g.page/r/x", variant=2).startswith("Thank you for working with us.")
    assert "it's" not in reviews.request_text("Pat", "", "L", variant=0)
    assert any("80 or fewer" in x for x in reviews.check_reply(" ".join(["word"] * 85)))
    assert not reviews.PRIVATE.search("we buy real estate") and reviews.PRIVATE.search("the estate sale")


def test_the_equal_housing_line_is_neither_a_tell_nor_shouting():
    f = c.check("Get a fair cash offer on your house. EQUAL HOUSING OPPORTUNITY. Reply STOP to opt out.", "landing_page")
    assert not any(x.rule in ("G-AIWORDS", "G-SHOUT") for x in f)
