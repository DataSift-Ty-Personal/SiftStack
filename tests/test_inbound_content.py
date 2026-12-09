"""Remy's content engine (src/inbound/content.py): the seller topic bank, the calendar, one video on paper, caption
parsing, chapters and Shorts, a past seller's story, and a local page held to the doorway rule. Zero network;
invented businesses, people and streets only."""
import copy
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from inbound import compliance, content, cutplan, profile, textrules, ytmeta  # noqa: E402

SRC = Path(__file__).resolve().parents[1] / "src"


def prof():
    p = profile.load(example_ok=True)
    assert p["business"]["name"], "the invented example profile must load"
    return p


def all_bank_text():
    out = []
    for t in content.TOPICS:
        out += [t["subject"], t["hook"], t["promise"], t["page_h1"], t["page_intro"]]
        for name, anchors in t["steps"]:
            out += [name] + anchors
        for fact, source in t["local"]:
            out += [fact, source]
        for q, a in t["objections"]:
            out += [q, a]
        for s in t["shorts"]:
            out += [s["hook"], s["payoff"]]
        out += t["broll"] + t["thumb"]
    for p in content.POSTS:
        out += [p["topic"], p["angle"]]
    out += [content.HONEST] + [a + " " + b for a, b in content.PROCESS_STEPS] + [q + " " + a for q, a in content.GENERIC_FAQ]
    return out


def test_no_backspace_byte_or_dash_in_the_content_files():
    files = [SRC / "inbound" / "content.py", SRC / "agents" / "autopilot" / "inbound_content.py",
             SRC / "agents" / "selftest_inbound_content.py"] + \
        [SRC / "agents" / "workflows" / ("%s.py" % n) for n in ("content_calendar", "video_plan", "youtube_metadata",
                                                                  "cut_plan", "case_study", "page_draft")]
    for f in files:
        raw = f.read_bytes()
        assert b"\x08" not in raw, f.name
        text = raw.decode("utf-8")
        assert chr(0x2014) not in text and chr(0x2013) not in text, f.name
        assert b"\r\n" not in raw, f.name


def test_the_bank_reads_like_a_person_and_never_promises_a_rescue():
    for text in all_bank_text():
        filled = content._fill(text, {"place": "Knox County", "county": "Knox County", "state_name": "Tennessee"})
        assert not textrules.common_problems(filled), (filled, textrules.common_problems(filled))
        assert not compliance.RESCUE.search(filled), filled
        assert not compliance.URGENCY.search(filled), filled
        assert not compliance.PRICE_CLAIM.search(filled), filled
        assert not compliance.FAIR_HOUSING.search(filled), filled
        assert not compliance.MONEY.search(filled), filled


def test_the_bank_covers_every_seller_question_the_brief_names():
    ids = {t["id"] for t in content.TOPICS}
    assert {"probate", "inherited", "tenants", "as_is", "closing_costs", "timeline", "cash_offer", "sell_vs_list",
            "liens", "divorce", "relocation", "foreclosure"} <= ids
    assert set(content.ORDER) == ids
    for t in content.TOPICS:
        assert len(t["steps"]) >= 3 and len(t["local"]) >= 2 and len(t["objections"]) >= 2 and len(t["shorts"]) == 3
        assert t["gbp_pair"] in content.POST_BY_ID
        for s in t["shorts"]:
            assert 6 <= content.word_count(s["hook"]) <= 12, s["hook"]
    fc = content.BY_ID["foreclosure"]
    assert fc["care"] and "never promise" in fc["page_intro"]


def test_every_business_profile_post_topic_passes_the_post_rules():
    v = {"place": "Maryville"}
    for p in content.POSTS:
        text = "%s. %s" % (content._fill(p["topic"], v), content._fill(p["angle"], v))
        assert compliance.passes(text, "gbp_post"), (text, compliance.report(compliance.check(text, "gbp_post")))
        assert p["cta"] in content.GBP_CTAS
    care = [t for t in content.TOPICS if t["care"]]
    assert care and all(t["gbp"] is None for t in care), "a post never names a private situation"


def test_split_place_and_match_topic():
    p = prof()
    assert content.split_place("how probate works in Knox County, TN", p) == ("How probate works", "Knox County")
    assert content.split_place("selling an inherited house in Blount County", p) == ("Selling an inherited house",
                                                                                     "Blount County")
    assert content.split_place("We buy houses in Maryville", p) == ("We buy houses", "Maryville")
    assert content.split_place("what to do in Sample County", p)[1] == "Sample County"
    assert content.match_topic("sell inherited house blount county")["id"] == "inherited"
    assert content.match_topic("we buy houses knoxville")["id"] == "cash_offer"
    assert content.match_topic("how long does it take to sell")["id"] == "timeline"
    assert content.match_topic("tell me about the weather") is None


def test_calendar_from_the_bank():
    p = prof()
    cal = content.calendar(p, weeks=4, start=date(2026, 12, 7))
    assert cal["source"] == "bank" and len(cal["weeks"]) == 4 and cal["weeks"][0]["starts"] == "2026-12-07"
    topics = [w["video"]["topic"] for w in cal["weeks"]]
    assert len(set(topics)) == 4
    for w in cal["weeks"]:
        v = w["video"]
        assert v["place"] in v["title"]
        assert len(w["shorts"]) == 3 and all(not s["checks"] for s in w["shorts"])
        assert len(w["gbp_posts"]) == 1 and all(x["ok"] for x in w["gbp_posts"])
        assert w["page_update"]["action"] == "draft" and w["page_update"]["topic"]
    posts = [x["id"] for w in cal["weeks"] for x in w["gbp_posts"]]
    assert len(posts) == len(set(posts)), "no post topic repeats inside the month"
    assert content.calendar(p, weeks=2, exclude=topics[:2], start=date(2026, 12, 7))["weeks"][0]["video"]["topic"] \
        not in topics[:2], "recently planned topics go to the back"


def test_calendar_from_search_console():
    p = prof()
    rows = [{"query": "sell house with tenants maryville", "page": "https://www.example.com/rentals/", "clicks": 2,
             "impressions": 220, "position": 13.0},
            {"query": "probate house sale knox county", "page": "https://www.example.com/probate/", "clicks": 1,
             "impressions": 90, "position": 9.5},
            {"query": "probate house sale knox county", "page": "https://www.example.com/blog/probate/", "clicks": 0,
             "impressions": 80, "position": 15.0},
            {"query": "example home buyers", "page": "https://www.example.com/", "clicks": 40, "impressions": 60,
             "position": 1.1}]
    cal = content.calendar(p, weeks=3, gsc_rows=rows, start=date(2026, 12, 7))
    w = cal["weeks"]
    assert w[0]["video"]["topic"] == "tenants" and w[0]["video"]["place"] == "Maryville"
    assert w[0]["page_update"] == {**w[0]["page_update"], "action": "update", "page": "https://www.example.com/rentals/"}
    assert w[1]["video"]["topic"] == "probate" and "Search Console" in w[1]["video"]["why"]
    assert cal["source"] == "mixed" and cal["search"]["split_queries"] == 1
    assert w[2]["page_update"]["action"] in ("merge", "draft")
    assert content.search_picks([], p) == []


def test_video_plan_on_paper():
    p = prof()
    plan = content.video_plan("how probate works in Knox County", p)
    assert plan["subject"] == "How probate works" and plan["place"] == "Knox County" and 6 <= plan["minutes"] <= 12
    assert [s["key"] for s in plan["outline"]] == ["hook", "promise", "steps", "local", "objections", "ask"]
    assert len(plan["titles"]) == 3 and all("Knox County" in t for t in plan["titles"])
    assert not ytmeta.check_chapters(plan["chapters"]) and plan["chapters"][0] == (0.0, "What this video covers")
    assert 10 <= len(plan["tags"]) <= 15 and sum(len(t) for t in plan["tags"]) < ytmeta.TAGS_MAX_CHARS
    assert not any("knoxville" in t or "maryville" in t for t in plan["tags"]), "tags never name another place"
    assert plan["description"].splitlines()[0].startswith("Get a cash offer on your house in Knox County: https://")
    assert all(f["source"] for f in plan["figures"]) and len(plan["figures"]) == 4
    assert not content.split_checks(plan["checks"])["block"]
    assert plan["thumbnail"]["text"] and len(plan["thumbnail"]["text"].split()) <= 3
    assert {r["mode"] for r in plan["run_of_show"]} == {"Camera", "Screen"}
    assets = {a["id"] for a in plan["assets"]}
    assert all(any(a in r["sees"] for r in plan["run_of_show"]) for a in assets if a[0] in "SP")
    assert len(plan["shorts"]) == 3 and plan["care"] and plan["care_notes"]
    md = content.video_markdown(plan)
    assert "## Run of show, table 2: assets" in md and not textrules.has_dash(md)


def test_video_plan_refuses_a_drafted_line_that_breaks_a_rule_or_invents_a_number():
    p = prof()
    plan = content.video_plan("selling a house as-is in Maryville", p, summary="We buy houses in Maryville and close in 7 days.",
                              hook="We can stop your foreclosure today.")
    assert "7 days" not in plan["description"] and "stop your foreclosure" not in plan["outline"][0]["lines"][0]["line"]
    assert len(plan["notes"]) == 2
    good = content.video_plan("selling a house as-is in Maryville", p,
                              summary="This video explains selling a house as-is in Maryville, Tennessee.")
    assert "explains selling a house as-is" in good["description"]


def test_every_spoken_line_is_checked_too():
    p = copy.deepcopy(prof())
    p["business"]["name"] = "Top Dollar Home Buyers"
    plan = content.video_plan("selling a house as-is in Maryville", p)
    blocked = content.split_checks(plan["checks"])["block"]
    assert any(c.startswith("spoken line") and "G-PRICECLAIM" in c for c in blocked), blocked
    assert plan["blocking"]


def test_a_topic_outside_the_bank_gets_the_skeleton_with_slots():
    p = prof()
    plan = content.video_plan("what to do when the roof leaks before a sale in Alcoa", p)
    assert plan["place"] == "Alcoa" and plan["bank"] == "as_is"
    other = content.video_plan("why we love the local farmers market in Alcoa", p)
    assert other["bank"] is None and any("[" in ln["line"] for s in other["outline"] for ln in s["lines"])


def vtt(rounds=3):
    lines = ["WEBVTT", ""]
    t = 0.0
    sents = ["Here's the truth about selling a house as-is in Maryville.",
             "Most people think they have to fix everything first, and that is not true.",
             "Step one is telling the buyer what you know about the house.",
             "Um, step two is the walkthrough, where the buyer sees the condition.",
             "Step three is the written offer, with how the number was worked out.",
             "That's why a written offer matters so much.",
             "If you have a house in Maryville that needs work, call or text us."]
    for _ in range(rounds):
        for s in sents:
            d = len(s.split()) / 2.6
            st = lambda x: "%02d:%02d:%06.3f" % (int(x // 3600), int(x % 3600 // 60), x % 60)  # noqa: E731
            lines += ["%s --> %s" % (st(t), st(t + d)), s, ""]
            t += d + 0.3
    return "\n".join(lines)


def test_parse_captions_reads_every_shape():
    cues, plain = content.parse_captions(vtt(1))
    assert len(cues) == 7 and plain.startswith("Here's the truth")
    sbv = "0:00:00.000,0:00:03.000\nHello from Maryville\n\n0:00:03.000,0:00:06.500\nStep one is the call\n"
    cues, _ = content.parse_captions(sbv)
    assert [(c.start, c.end) for c in cues] == [(0.0, 3.0), (3.0, 6.5)]
    panel = "0:00\nHere's how it works in Knox County.\n0:04\nStep one is the court.\n1:09\nStep two is the sale.\n"
    cues, _ = content.parse_captions(panel)
    assert [c.start for c in cues] == [0.0, 4.0, 69.0] and cues[0].end == 4.0
    cues, plain = content.parse_captions(chr(0xFEFF) + "Just words with no times.")
    assert cues == [] and plain == "Just words with no times."


def test_chapters_from_cues_follow_youtubes_rules():
    cues, _ = content.parse_captions(vtt(4))
    ch = content.chapters_from_cues(cues)
    assert len(ch) >= 3 and ch[0][0] == 0.0 and not ytmeta.check_chapters(ch)
    named = content.chapters_from_cues(cues, names=["The short answer", "The walkthrough", "Seamless solutions",
                                                     "The offer"])
    assert named[0][1] == "The short answer" and "Seamless" not in " ".join(n for _, n in named)
    short, _ = content.parse_captions(vtt(1)[:300])
    assert content.chapters_from_cues(short) == []


def test_metadata_from_a_transcript():
    p = prof()
    meta = content.metadata_from_transcript(vtt(4), p)
    assert meta["place"] == "Maryville" and meta["bank"] == "as_is" and meta["seconds"] > 60
    assert all("Maryville" in t for t in meta["titles"]) and len(meta["chapters"]) >= 3
    assert not content.split_checks(meta["checks"])["block"]
    plain = content.metadata_from_transcript("We buy houses in Alcoa as-is, no repairs needed.", p)
    assert plain["chapters"] == [] and any("no times" in n for n in plain["notes"])
    meta2 = content.metadata_from_transcript(vtt(4), p, summary="This video covers selling as-is in Maryville in 3 steps.")
    assert "3 steps" not in meta2["description"], "a number the video never says is not used"


def test_shorts_from_cues():
    p = prof()
    cues, _ = content.parse_captions(vtt(4))
    res = content.shorts_from_cues(cues, p, top=3)
    assert res["place"] == "Maryville" and 1 <= len(res["clips"]) <= 3 and res["fillers_certain"] >= 1
    for c in res["clips"]:
        assert 25 <= c["seconds"] <= 60 and c["srt"].startswith("1\n00:00:00,")
        assert cutplan.parse(c["srt"])[0].start < 0.05, "captions are re-timed to the clip"
        assert not c["srt_problems"] and not cutplan.check_srt(c["srt"])
        assert 6 <= content.word_count(c["hook"]) <= 12
        assert not c["copy"]["ungrounded"] and len(c["copy"]["lead"]) <= 125
        assert 70 <= len(c["copy"]["youtube_title"]) <= 100 and 3 <= len(c["copy"]["tags"]) <= 5
    starts = sorted((c["start"], c["end"]) for c in res["clips"])
    assert all(a[1] <= b[0] for a, b in zip(starts, starts[1:])), "Shorts never overlap"


def test_ungrounded_numbers():
    assert content.ungrounded_numbers("We close in 7 days.", "The clip says nothing about time.") == ["7"]
    assert content.ungrounded_numbers("It took 21 days.", "21") == []
    assert content.ungrounded_numbers("No numbers here.", "") == []


def record():
    return {"uuid": "rec-1", "owner": {"first_name": "LINDA K", "last_name": "Sampleworth"},
            "address": {"street": "456 Sample Hollow Rd", "city": "Alcoa", "postal_code": "37701"}, "tags": []}


def test_case_study_needs_written_permission():
    p = prof()
    r = content.case_study(record(), False, p)
    assert not r["ok"] and "written permission" in r["refused"] and r["ask"].startswith("Hi Linda,")
    assert compliance.passes(r["ask"], "sms") and r["ask"].count("?") == 1
    r = content.case_study({"owner": {"company": "Sample Holdings LLC"}, "address": {"city": "Alcoa"}}, True, p)
    assert not r["ok"] and "company" in r["refused"]


def test_case_study_tells_first_name_and_town_only():
    p = prof()
    r = content.case_study(record(), {"written": True, "source": "the Story Permission tag"}, p, days=18,
                           quote="They were kind and kept every promise.")
    assert r["ok"] and r["first_name"] == "Linda" and r["town"] == "Alcoa"
    text = r["post"] + r["page_block"]
    for bad in ("Sampleworth", "456", "Sample Hollow", "37701", "$"):
        assert bad not in text, bad
    assert "18 days" in r["post"] and "kept every promise" in r["post"] and not r["needs"]
    assert not content.split_checks(r["checks"])["block"]
    r = content.case_study(record(), True, p, quote="We loved the porch on Sample Hollow and sold for 150k.")
    assert r["ok"] and r["dropped"] and "Sample Hollow" not in r["post"] and "150k" not in r["post"]
    assert any("timeline" in n for n in r["needs"])


def test_case_study_holds_a_drafted_story_to_the_same_rules():
    p = prof()
    good = content.case_study(record(), True, p, days=18, text="Linda sold her house in Alcoa with us. It took 18 days "
                                                               "from the first call to closing. If you live in Alcoa, "
                                                               "we would be glad to talk.")
    assert good["source"] == "model"
    bad = content.case_study(record(), True, p, days=18, text="Linda Sampleworth sold 456 Sample Hollow Rd in 9 days.")
    assert bad["source"] == "template" and bad["notes"]


def test_attested_permission_needs_a_written_word_and_no_negation():
    assert content.attested("She signed the permission form on Nov 3.")
    assert content.attested("Written permission is on file.")
    assert not content.attested("She has not signed the permission form yet.")
    assert not content.attested("We will ask for permission next week.")
    assert not content.attested("Great seller, closed fast.")


def test_page_draft_passes_and_carries_what_a_seller_page_needs():
    p = prof()
    pg = content.page_draft("selling an inherited house in Knox County", p)
    assert pg["ok"] and pg["kind"] == "situation" and pg["topic_id"] == "inherited" and pg["place"] == "Knox County"
    assert "Equal Housing Opportunity" in pg["text"] and pg["page"]["cta"] == "Get my offer"
    assert word_len(pg["page"]["h1"]) <= 14 and "Knox County" in pg["page"]["h1"]
    assert not content.split_checks(pg["checks"])["block"], pg["checks"]
    types = [n["@type"] for n in pg["schema"]]
    assert types == ["Service", "FAQPage", "BreadcrumbList"]
    assert pg["review"]["slots"] >= 3 and pg["review"]["verdict"] == "needs local facts"
    assert "application/ld+json" in pg["html"] and "<h1>" in pg["html"] and not textrules.has_dash(pg["markdown"])
    area = content.page_draft("we buy houses in Knoxville", p)
    assert area["kind"] == "area" and area["topic_id"] == "area" and area["page"]["hoods"]


def word_len(s):
    return len(s.split())


def test_equal_housing_line_never_blocks_its_own_page():
    f = content.page_findings("We buy houses in Alcoa as-is. Example Home Buyers. Equal Housing Opportunity.")
    assert not compliance.blocking(f)
    f = content.page_findings("A seamless sale in Alcoa. Equal Housing Opportunity.")
    assert any(x.rule == "G-AIWORDS" and "seamless" in x.matched for x in f)


def test_a_page_with_the_place_swapped_is_refused():
    p = prof()
    knox = content.page_draft("selling an inherited house in Knox County", p)
    blount = content.page_draft("selling an inherited house in Blount County", p, {"https://www.example.com/knox/": knox["text"]})
    assert not blount["ok"] and "place swapped" in blount["refused"] and blount["review"]["more_words"] > 0
    again = content.page_draft("selling an inherited house in Knox County", p, {"https://www.example.com/knox/": knox["text"]})
    assert not again["ok"] and "already covers this for Knox County" in again["refused"]
    other = content.page_draft("selling a house as-is in Knox County", p, {"https://www.example.com/knox/": knox["text"]})
    assert other["ok"], "a different situation in the same county is its own page"
    facts = ["Blount County estates are opened in chancery court at the Blount County Courthouse in Maryville, and the "
             "clerk and master's office keeps the probate files on the second floor where anyone can ask for them.",
             "Maryville and Alcoa bill a city property tax apart from the county, so an estate house inside either city "
             "can owe two separate tax bills, each with its own office and its own deadline every year.",
             "Many estate houses in Blount County were built before 1980 on crawl spaces near the foothills, and the "
             "walkthroughs there most often turn up old wiring, a tired roof and moisture under the floors.",
             "Townsend and Walland sit near the national park, where steep driveways, private wells and septic tanks "
             "change what an inspection looks at and how long the title work takes to finish.",
             "The Blount County Register of Deeds keeps deeds back to the county's early years, and the online search "
             "covers the newer books, while older deeds take a visit or a call to the office in person.",
             "Blount County families often split an inherited house among several siblings who live in other states, so "
             "remote signing with a mobile notary comes up in most estate sales we see in the county.",
             "Smaller towns in the county such as Friendsville and Rockford have their own codes offices, and a house "
             "there may need a city inspection before a new owner can move in or turn on the utilities again.",
             "Lake houses along the river in the county carry flood zone questions, so the title company and the "
             "insurance agent both look at the elevation papers before a closing date is set for one of them.",
             "Older farmhouses outside Maryville sometimes sit on land that was split among cousins decades ago, and "
             "an old survey or a missing deed in that chain is the most common reason a closing in the county waits.",
             "Heirs who live away from the county can sell without coming back, since the estate attorney, the title "
             "company and a mobile notary can handle every signature from wherever each heir happens to live now.",
             "Roads in the hills above Townsend can close in an ice storm, so a winter walkthrough there is often "
             "set for midday, and a buyer who knows the roads plans the visit around the weather report.",
             "Many Blount County estate houses still have their original oil furnaces or wood stoves, and the "
             "family usually wants to know whether the tank in the yard has to come out before a sale can close.",
             "Rural parts of the county rely on private wells, so a water test and a look at the pump and the "
             "pressure tank are part of most walkthroughs on a house outside the city water lines.",
             "Estate houses near the airport in Alcoa sometimes sit inside noise zones, and the paperwork from the "
             "airport authority is something the title company asks the family to sign off on.",
             "A house inherited in the county often holds decades of belongings, and families there usually ask "
             "whether the buyer will take the house as it is so nobody has to empty it first."]
    fixed = content.page_draft("selling an inherited house in Blount County", p,
                               {"https://www.example.com/knox/": knox["text"]}, local_notes=facts)
    assert fixed["ok"], fixed["refused"]


def test_page_key_is_the_same_for_the_same_page():
    p = prof()
    assert content.page_key("selling an inherited house in Knox County", p) == ("inherited", "Knox County")
    assert content.page_key("Inherited house, Knox County", p) == ("inherited", "Knox County")
    assert content.page_key("we buy houses in Maryville", p) == ("area", "Maryville")


def test_places_and_state_names():
    p = copy.deepcopy(prof())
    pl = content.places_of(p)
    assert pl["counties"] == ["Knox County", "Blount County"] and pl["state_name"] == "Tennessee"
    assert content.next_monday(date(2026, 12, 4)) == date(2026, 12, 7)
    assert content.next_monday(date(2026, 12, 7)) == date(2026, 12, 14)
    assert content.find_place("sell my house fast knoxville tn", p) == "Knoxville"
    assert content.place_counts("Knox County is big. I love Knox. Maryville too.", p)[0] == ("Knox County", 2)


# ---------------------------------------------------------------------- round 4: question-led pages and the blend
def test_every_bank_step_is_a_question_with_a_two_sentence_answer():
    v = {"place": "Knox County", "county": "Knox County", "state_name": "Tennessee"}
    for t in content.TOPICS:
        qa = content.page_questions(t, v)
        assert len(qa) == len(t["steps"]) == len(content.STEP_Q[t["id"]]), t["id"]
        for q, a in qa:
            assert q.endswith("?") and content.sentence_count(a) == 2, (t["id"], q, a)
            for text in (q, a):
                assert not textrules.common_problems(text), text
                for rx in (compliance.RESCUE, compliance.URGENCY, compliance.PRICE_CLAIM, compliance.FAIR_HOUSING,
                           compliance.MONEY):
                    assert not rx.search(text), text
    for tid, tb in content.TABLES.items():
        assert tid in content.BY_ID and 0 <= tb["after"] < len(content.BY_ID[tid]["steps"])
        assert all(len(r) == len(tb["head"]) for r in tb["rows"])
        for line in content.table_lines(content._table(tid)):
            assert not content.NUM_RX.search(line), "a table adds no figure the bank does not have: %s" % line
            assert not textrules.common_problems(line) and not compliance.PRICE_CLAIM.search(line), line
    custom = content.page_questions(content._generic_topic("Selling a house with a cracked slab"), v)
    assert all(q.endswith("?") for q, _ in custom) and all(a.startswith("[") for _, a in custom)


def test_a_page_is_question_led_with_one_table_and_the_story_placeholder():
    p = prof()
    pg = content.page_draft("how long it takes to sell a house in Knoxville", p)
    heads = [ln[3:] for ln in pg["markdown"].splitlines() if ln.startswith("## ")]
    assert pg["ok"] and pg["topic_id"] == "timeline" and heads and all(h.endswith("?") for h in heads)
    assert pg["markdown"].count("\n| --- ") == 1 and pg["html"].count("<table>") == 1, "one table, on a comparison"
    assert content.STORY_SLOT in pg["text"] and content.STORY_SLOT in pg["html"]
    assert any("closing story" in n for n in pg["needs"]), "the needs list asks for the owner's story"
    assert all(s["source"] for s in pg["sources"]) and len(pg["sources"]) >= len(pg["page"]["local"])
    plain = content.page_draft("selling an inherited house in Knox County", p)
    assert plain["page"]["table"] is None and "<table>" not in plain["html"], "no table where nothing is compared"
    told = content.page_draft("how long it takes to sell a house in Knoxville", p,
                              story="A family in Halls sold us a house they had not lived in for years.")
    assert told["page"]["story"] and content.STORY_SLOT not in told["text"]
    assert any(s["source"].startswith("the owner") for s in told["sources"])
    street = content.page_draft("how long it takes to sell a house in Knoxville", p,
                                story="We bought 123 Example St from a family in Halls.")
    assert not street["page"]["story"] and any("street" in n for n in street["notes"]), "a street stays off the page"
    faq = content.page_draft("closing costs when you sell a house in Knoxville", p)["page"]["faq"]
    assert len({q.lower() for q, _ in faq}) == len(faq) and len({a.lower() for _, a in faq}) == len(faq), \
        "no question or answer twice in the FAQ"


KMAP = [{"keyword": "how long does it take to sell a house knoxville", "main": True, "status": "missing",
         "page_type": "post", "cluster": "general", "priority": None, "volume": None, "volume_scope": None,
         "target_url": ""},
        {"keyword": "sell house with tenants maryville", "main": True, "status": "weak", "page_type": "situation",
         "cluster": "landlord", "priority": 40.0, "volume": 50, "volume_scope": "county",
         "target_url": "https://www.example.com/rentals/"},
        {"keyword": "we buy houses alcoa", "main": True, "status": "missing", "page_type": "area", "cluster": "general",
         "priority": 90.0, "volume": 90, "volume_scope": "city", "target_url": ""}]
GAPS = [{"id": 1, "question": "Can I sell a house that needs a new roof?", "avatar": "repairs",
         "engines": ["Google AI Overviews"], "cited": []}]


def test_calendar_reads_the_keyword_map_and_the_gaps_and_is_unchanged_without():
    p = prof()
    before = content.calendar(p, weeks=4, start=date(2026, 12, 7))
    empty = content.calendar(p, weeks=4, start=date(2026, 12, 7), keyword_map=[], content_gaps=[])
    assert [w["video"]["topic"] for w in before["weeks"]] == [w["video"]["topic"] for w in empty["weeks"]]
    assert empty["source"] == "bank" and empty["sources"] == ["bank"]
    cal = content.calendar(p, weeks=4, start=date(2026, 12, 7), keyword_map=KMAP, content_gaps=GAPS)
    topics = [w["video"]["topic"] for w in cal["weeks"]]
    assert topics[:3] == ["tenants", "as_is", "timeline"], "the map's best priority first, the gap in turn"
    assert cal["source"] == "mixed" and cal["sources"] == ["map", "gap", "bank"] and cal["map"]["picks"] == 2
    w0, w1 = cal["weeks"][0], cal["weeks"][1]
    assert "the keyword map" in w0["video"]["why"] and content.GAP_LABEL in w1["video"]["why"]
    assert w0["page_update"]["action"] == "update" and w0["page_update"]["page"] == "https://www.example.com/rentals/"
    assert all(w["page_update"].get("done_when") and "today" in w["page_update"].get("watch", "")
               for w in cal["weeks"]), "every week's page action says when it is done and today's number to watch"
    assert "Done when:" in content.calendar_markdown(cal)
    assert all(w["gbp_from_post"]["draft"] == "post_ready" and len(w["gbp_posts"]) == 1 for w in cal["weeks"])
    lines = content.calendar_lines(cal)
    assert len(lines) == 8 and all("blog post once published" in ln for ln in lines[1::2])
    assert "the keyword map" in content.calendar_markdown(cal)
    assert any(r["topic"].startswith("the post made from") for r in content.calendar_rows(cal))
    search = [{"query": "sell house with tenants maryville", "page": "https://www.example.com/rentals/", "clicks": 2,
               "impressions": 220, "position": 13.0}]
    both = content.calendar(p, weeks=2, gsc_rows=search, start=date(2026, 12, 7), keyword_map=KMAP)
    assert both["weeks"][0]["video"]["why"].startswith("Search Console"), "Search Console's page two still leads"
