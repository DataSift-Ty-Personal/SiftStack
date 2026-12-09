"""The seller avatars and the Meta micro setups: every avatar line held to its channel's rules, how a lead finds its
avatar, the launch order, the micro unit and the ladder, the judging verdicts, how the campaign fills its slots,
the lead form, the Editor plan's final URLs and the sensitive campaign, the keywords against the negatives, and
the page variants. Zero network. Invented businesses, streets and numbers only (the 865-555-01xx range)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from inbound import adsexport, avatars, compliance, copybank, keywords, landing, metaspec, profile, textrules  # noqa: E402

SRC = Path(__file__).resolve().parents[1] / "src"
IDS = {"inherited", "landlord", "repairs", "moving", "vacant", "coowned", "deadline"}
MINE = [SRC / "inbound" / ("%s.py" % n) for n in ("avatars", "compliance", "copybank", "metaspec", "keywords",
                                                   "adsexport", "landing")] + \
       [SRC / "agents" / "workflows" / ("%s.py" % n) for n in ("meta_plan", "ppc_plan", "ad_copy", "landing_brief",
                                                               "keyword_plan", "seller_avatars")] + \
       [SRC / "agents" / "selftest_inbound_avatars.py"]


def example():
    return profile.load(example_ok=True)


def blocks(line: str, channel: str) -> list:
    extra = {"in_housing_category": True} if channel.startswith("meta") else {}
    return compliance.blocking(compliance.check(line, channel, extra=extra))


# ---------------------------------------------------------------------- hygiene and the fixed ids
def test_no_file_carries_a_backspace_a_dash_or_crlf():
    for f in MINE + [Path(__file__)]:
        raw = f.read_bytes()
        assert b"\x08" not in raw, f.name
        text = raw.decode("utf-8")
        assert chr(0x2014) not in text and chr(0x2013) not in text, f.name
        assert b"\r\n" not in raw, "%s has CRLF line endings" % f.name


def test_portable_modules_import_nothing_from_siftstack():
    for name in ("avatars.py", "metaspec.py", "copybank.py", "keywords.py", "adsexport.py", "landing.py"):
        text = (SRC / "inbound" / name).read_text(encoding="utf-8")
        assert "import agents" not in text and "from agents" not in text and "model_registry" not in text, name


def test_the_ids_are_fixed():
    assert set(avatars.AVATARS) == IDS and avatars.GENERAL == "general"
    assert avatars.ORDER == ["inherited", "repairs", "landlord", "vacant", "moving", "coowned", "deadline"]
    assert len(avatars.USUAL_11) == 11 and {a for _u, a in avatars.USUAL_11 if a != avatars.DROPPED} == IDS
    assert dict(avatars.USUAL_11)["Divorce"] == "coowned" and dict(avatars.USUAL_11)["Downsizing"] == "moving"
    assert dict(avatars.USUAL_11)["Expired listing or FSBO"] == avatars.DROPPED == ""
    assert dict(avatars.USUAL_11)["Inherited, probate or a death in the family"] == "inherited"
    n = avatars.names()
    assert n["general"] == "General" and n["coowned"] == "Co-owned house" and "listed" not in n
    assert avatars.name_of("") == "General" and avatars.name_of("nope") == "General"
    try:
        avatars.get("general")
        raise AssertionError("general has a card, not an entry")
    except KeyError:
        pass
    assert avatars.url_param("vacant") == "a=vacant" and avatars.url_param("general") == ""
    assert avatars.google_group("coowned") == "situation_coowned" and avatars.google_group("") == "core"
    assert avatars.avatar_for_group("situation_listed") == "general" and avatars.avatar_for_group("speed") == "general"
    assert avatars.avatar_for_group("situation_divorce") == "coowned"
    assert [avatars.sensitive(a) for a in ("inherited", "coowned", "deadline", "landlord")] == \
           ["bereavement", "relationship", "financial", ""]
    for a in avatars.AVATARS.values():
        for key in avatars.REQUIRED:
            assert key in a, (a["id"], key)


# ---------------------------------------------------------------------- every line on its channel
def test_every_avatar_line_passes_its_channel_with_no_block():
    assert avatars.problems() == []
    for aid in avatars.ORDER:
        m = avatars.meta_copy(aid, "Knox County")
        for line in m["primary"] + [m["hook"]]:
            assert not blocks(line, "meta_ad"), (aid, line)
            assert len(copybank.hook(line)) <= 125, (aid, line)
        for line in m["headlines"] + [m["description"]]:
            assert not blocks(line, "meta_headline"), (aid, line)
            assert textrules.length(line) <= 40, (aid, line)
        assert m["primary"][0].startswith(m["hook"]) and m["primary"][0].endswith(copybank.DISQUALIFIER)
        lp = avatars.landing(aid, example())
        for line in [lp["headline"], lp["subhead"], lp["disclaimer"]] + lp["bullets"] + \
                [x for f in lp["faq"] for x in (f["q"], f["a"])]:
            assert not blocks(line, "landing_page"), (aid, line)
        ad = copybank.rsa_for(avatars.google_group(aid), "Knoxville", "Knox County", "TN")
        for line in ad["headlines"] + ad["descriptions"]:
            assert not blocks(line, "google_ad"), (aid, line)
        call = avatars.call_opener(aid, "123 Example St")
        assert 4 <= len(call["questions"]) <= 6 and "123 Example St" in call["opener"]
        for line in [call["opener"]] + call["questions"]:
            assert textrules.common_problems(line) == [], (aid, line)
            assert not avatars.ASSUMES.search(line), (aid, line)


def test_meta_never_names_the_situation_on_a_clean_line():
    for aid in avatars.ORDER:
        m = avatars.meta_copy(aid, "Knox County")
        for line in m["primary"] + m["headlines"] + [m["description"]]:
            assert not compliance.LIST_WORDS.search(line), (aid, line)
    rev = avatars.meta_copy("inherited", "Knox County", use_review_hook=True)
    assert rev["review"] and rev["primary"][0].startswith("Selling an inherited house in Knox County?")
    assert not avatars.meta_copy("inherited", "Knox County")["review"]
    assert avatars.meta_copy("deadline", "Knox County")["review"]      # only a person-reads-first hook exists


def test_the_stance_of_the_sensitive_avatars():
    inherited = avatars.landing("inherited", example())
    assert any("We can work with your attorney and the probate timeline" in b for b in inherited["bullets"])
    joined = " ".join(str(v) for v in avatars.AVATARS["inherited"].values()).lower()
    assert "avoid probate" not in joined
    dl = avatars.landing("deadline", example())
    assert dl["disclaimer"] == avatars.DEADLINE_DISCLAIMER and "not a lender" in dl["disclaimer"]
    words = " ".join([dl["headline"], dl["subhead"]] + dl["bullets"] + [f["a"] for f in dl["faq"]])
    assert not compliance.RESCUE.search(words) and "stop" not in words.lower() and "delay" not in words.lower()
    assert avatars.AVATARS["deadline"]["google"]["disclaimer"] == copybank.NOT_A_LENDER
    for group in ("situation_coowned", "situation_foreclosure"):
        ad = copybank.rsa_for(group, "Knoxville", "Knox County", "TN")
        assert not any(compliance.LIST_WORDS.search(x) for x in ad["headlines"] + ad["descriptions"]), group
    for aid in ("coowned", "deadline"):
        text = " ".join([avatars.landing(aid, example())["headline"]] + avatars.meta_copy(aid, "Knox County")["primary"])
        assert "divorc" not in text.lower() and "foreclos" not in text.lower()


def test_the_inherit_warning_is_narrow():
    cases = [("Selling an inherited house in Knox County?", "WARN"), ("Inherited your parents' house?", "BLOCK"),
             ("Did you inherit a house?", "BLOCK"), ("Facing foreclosure? Sell fast.", "BLOCK"),
             ("Need the house sold by a set date?", "none"), ("Selling a house you own with someone else?", "none"),
             ("Selling an inherited house? We are sorry for your loss.", "WARN"),
             ("Selling the inherited house your mom left?", "BLOCK"), ("An inherited house in foreclosure?", "BLOCK")]
    for text, want in cases:
        fs = compliance.check(text, "meta_ad", extra={"in_housing_category": True})
        got = "BLOCK" if compliance.blocking(fs) else ("WARN" if fs else "none")
        assert got == want, (text, got, [str(f) for f in fs])
    # Every other channel keeps its own reading of the same words.
    assert compliance.blocking(compliance.check("Selling an inherited house in Knox County?", "sms"))
    assert compliance.blocking(compliance.check("Selling an inherited house in Knox County?", "gbp_post"))
    assert not compliance.blocking(compliance.check("Sell an Inherited House", "google_ad"))
    assert compliance.blocking(compliance.check("Sell your vacant house", "meta_headline"))


# ---------------------------------------------------------------------- a lead's avatar
def test_for_lead_reads_each_signal_in_order():
    f = avatars.for_lead
    assert f({"a": "landlord", "utm_content": "inherited"}) == "landlord"
    assert f({"avatar": "Vacant"}) == "vacant"
    assert f({"a": "general", "utm_content": "repairs"}) == "repairs"
    assert f({"utm_campaign": "sellers-knox-county-leads", "adset_name": "AS02 Needs work | Sell it as it is"}) == "repairs"
    assert f({"ad_group": "situation_tenants"}) == "landlord"
    assert f({"ad_group": "situation_divorce"}) == "coowned"
    assert f({"adset_name": "AS01 Moving on | Sell it as it is"}, keyword="sell inherited house") == "moving"
    assert f({"utm_content": "general"}, keyword="sell inherited house knoxville") == "inherited"
    assert f({"utm_term": "sell house with tenants knoxville"}) == "landlord"
    assert f(keyword="sell rental house", answers={"occupancy": "It's vacant"}) == "landlord"
    assert f(answers={"occupancy": ["Tenants"], "owner": "I'm handling it for family or an estate"}) == "landlord"
    assert f(answers={"occupancy": "I live there", "owner": "I'm handling it for family or an estate"}) == "inherited"
    assert f(answers={"occupancy": "It" + chr(0x2019) + "s vacant"}) == "vacant"
    assert f(answers={"condition": "Needs a lot of work"}) == "repairs"
    assert f(answers={"Condition": "Needs major repairs"}, text="we are moving") == "repairs"
    assert f(answers={"condition": "Needs some work"}) == "general"
    assert f(text="We are moving to Ohio next month") == "moving"
    assert f(text="The house didn't sell last year") == "general"
    # A death in the lead's own words beats every other avatar's words, wherever it sits ...
    assert f(text="Roof leaks and the foundation is cracked. It was my mother's, she passed in May.") == "inherited"
    # ... but never the ad that found the lead: spend stays tied to the ad's avatar (the intake's seller type
    # carries what the person said).
    assert f({"a": "repairs"}, text="my mom passed away") == "repairs"
    assert f(text="My sister and I co-own it") == "coowned"
    assert f(text="A real estate agent said to list it") == "general"
    assert f(text="The estate needs to sell Mom's house") == "inherited"
    assert f() == "general" and f(None, None, "", "") == "general"


def test_an_angle_names_an_avatar_only_in_its_own_words():
    m = avatars.match_angle
    pairs = {"inherited": "inherited", "rental": "landlord", "empty": "vacant", "needs work": "repairs",
             "moving": "moving", "co-owned": "coowned", "a date": "deadline", "probate": "inherited",
             "estate houses": "inherited", "a death in the family": "inherited",
             "ad copy for a rental with tenants": "landlord", "Rental with tenants": "landlord"}
    for text, want in pairs.items():
        assert m(text) == want, text
    for text in ("as-is no repairs", "any condition", "sell fast", "pick your closing date", "real estate", "",
                 "didn't sell"):
        assert m(text) == "", text


def test_ranked_follows_the_market_and_keeps_the_default_after():
    assert avatars.ranked() == avatars.ORDER and avatars.ranked({}) == avatars.ORDER
    got = avatars.ranked({"shares": {"vacant": 0.4, "landlord": 0.4, "moving": 0.1, "general": 0.9, "listed": 0.8,
                                     "coowned": True, "repairs": None}})
    assert got == ["landlord", "vacant", "moving", "inherited", "repairs", "coowned", "deadline"]
    assert avatars.ranked({"shares": {"deadline": 0.0}})[0] == "deadline"
    assert avatars.rank_basis(None) == "default order, no market data yet"
    assert avatars.rank_basis({"shares": {"landlord": 0.5}, "readable": 142, "county": "Knox County"}) == \
           "ranked from 142 investor purchases in Knox County"


# ---------------------------------------------------------------------- the micro unit, the ladder and the verdicts
def test_micro_setups_and_the_ladder():
    assert [metaspec.micro_ad_sets(x) for x in (1520, 3000, 1000, 4560, 0)] == [1, 1, 0, 3, 0]
    assert metaspec.micro_ad_sets(2000, 40) == 1 and metaspec.MICRO_DAILY == 50.0 == metaspec.LEARNING_FLOOR
    assert metaspec.micro_daily({"ads": {"meta_micro_daily": 60}}) == 60 and metaspec.micro_daily({}) == 50
    assert metaspec.ad_set_cap({"ads": {"meta_ad_set_max_daily": 300}}) == 300 and metaspec.ad_set_cap(None) == 250
    nr = metaspec.next_rung
    assert [nr(x) for x in (0, 30, 50, 75, 100, 150, 200, 240, 250, 300)] == \
           [50, 50, 100, 100, 150, 200, 240, 250, 250, 300]
    assert nr(100, cap=120) == 120 and nr(120, cap=120) == 120
    pr = metaspec.prev_rung
    assert [pr(x) for x in (30, 50, 75, 100, 200, 240, 250)] == [0.0, 0.0, 50, 50, 150, 200, 208.33]
    assert "then 20% a day to $250" in metaspec.ladder_words()


def test_each_verdict_from_a_crafted_case():
    j = lambda s, best=None: metaspec.judge(s, 150, best)[0]  # noqa: E731
    assert j({"spend": 400, "leads": 0, "hours_live": 30}) == "too_early"
    assert j({"spend": 100, "leads": 0, "hours_live": 100}) == "too_early"
    assert j({"spend": 460, "leads": 0, "hours_live": 100}) == "hold"
    assert j({"spend": 460, "leads": 0, "days_live": 8, "daily_budget": 50}) == "pause"
    assert j({"spend": 460, "leads": 0, "days_live": 8, "daily_budget": 100}) == "step_back"
    assert j({"spend": 900, "leads": 3, "days_live": 9, "daily_budget": 150, "spend_3d": 300, "leads_3d": 1}) == "step_back"
    assert j({"spend": 900, "leads": 3, "days_live": 9, "daily_budget": 150, "spend_3d": 240, "leads_3d": 0}) == "step_back"
    assert j({"spend": 900, "leads": 2, "days_live": 5}, best=120) == "rotate"
    assert j({"spend": 900, "leads": 2, "days_live": 9, "daily_budget": 100}, best=120) == "step_back"
    assert j({"spend": 200, "leads": 1, "hours_live": 100, "impressions": 4000, "link_ctr": 0.5}) == "fix_hook"
    assert j({"spend": 200, "leads": 1, "hours_live": 100, "impressions": 1500, "link_ctr": 0.5}) == "hold"
    assert j({"spend": 200, "leads": 1, "hours_live": 100, "weekly_frequency": 3.4}) == "refresh"
    assert j({"spend": 300, "leads": 3, "hours_live": 100, "leads_3d": 2, "spend_3d": 220}) == "step_up"
    assert j({"spend": 600, "leads": 5, "days_live": 10, "spend_7d": 420, "leads_7d": 3}) == "step_up"
    assert j({"spend": 300, "leads": 3, "hours_live": 100, "leads_3d": 2, "spend_3d": 220, "hours_since_change": 5}) == "hold"
    assert j({"spend": 300, "leads": 3, "hours_live": 100, "leads_3d": 2, "spend_3d": 220, "daily_budget": 250}) == "hold"
    assert j({"spend": 300, "leads": 2, "hours_live": 100}) == "hold"
    jb = metaspec.judge_budget
    assert jb({"spend": 300, "leads": 3, "hours_live": 100, "leads_3d": 2, "spend_3d": 220, "daily_budget": 200}, 150) == \
           {"verdict": "step_up", "why": jb({"spend": 300, "leads": 3, "hours_live": 100, "leads_3d": 2, "spend_3d": 220,
                                              "daily_budget": 200}, 150)["why"], "daily_now": 200.0, "daily_next": 240.0}
    assert jb({"spend": 460, "leads": 0, "days_live": 8, "daily_budget": 100}, 150)["daily_next"] == 50.0
    assert jb({"spend": 460, "leads": 0, "days_live": 8}, 150)["daily_next"] == 0.0
    assert jb({"spend": 200, "leads": 1, "hours_live": 100, "daily_budget": 100}, 150)["daily_next"] == 100.0
    assert set(metaspec.RULES) >= {"wait_hours", "judge_days", "rotate_ratio", "min_link_ctr_pct", "ladder", "cap_daily"}


# ---------------------------------------------------------------------- the campaign
def test_campaign_fills_its_slots_in_order_with_a_control_at_three():
    p = example()
    names = lambda s: [a["avatar"] for a in s["ad_sets"]]  # noqa: E731
    one, two, three, four = (metaspec.campaign(p, m) for m in (1520, 3040, 4560, 6080))
    assert names(one) == ["inherited"] and len(one["bench"]) == 6
    assert names(two) == ["inherited", "repairs"] and len(two["bench"]) == 5
    assert names(three) == ["inherited", "repairs", "general"] and len(three["bench"]) == 5
    assert names(four) == ["inherited", "repairs", "landlord", "general"] and [a["avatar"] for a in four["bench"]][:2] == \
           ["vacant", "moving"]
    for s in (one, two, three, four):
        assert s["problems"] == [] and all(a["daily_budget"] == 50.0 for a in s["ad_sets"] + s["bench"])
    a1, ctl = four["ad_sets"][0], four["ad_sets"][-1]
    assert a1["name"] == "AS01 Inherited house | Sell it as it is" and a1["ad"]["link"].endswith("/?a=inherited")
    assert "utm_content=inherited" in a1["ad"]["url_tags"] and "utm_term={{adset.id}}" in a1["ad"]["url_tags"]
    assert a1["ad"]["primary_text"].startswith(a1["hook"]) and a1["hook"] == avatars.callout("inherited", "Knox County")[0]
    assert ctl["control"] and ctl["name"] == "AS04 Control | Sell it as it is" and "a=" not in ctl["ad"]["link"]
    assert "utm_content=general" in ctl["ad"]["url_tags"]
    sized = metaspec.campaign(p, 4560, sizing={"shares": {"landlord": 0.5, "listed": 0.4, "coowned": 0.3}, "readable": 90,
                                                "county": "Knox County"})
    assert names(sized) == ["landlord", "coowned", "general"] and sized["ranked_from"].startswith("ranked from 90")
    chosen = metaspec.campaign(p, 6080, avatars=["vacant", "deadline"])
    assert names(chosen) == ["vacant", "deadline", "general"] and chosen["bench"] == [] and chosen["notes"]
    review = metaspec.campaign(p, 1520, avatars=["deadline"])
    assert review["ad_sets"][0]["review"] and review["problems"] == []
    tied = metaspec.campaign(p, 1520, avatars=["inherited"], base_angle="tenants")
    assert tied["ad_sets"][0]["note"] and "rental" not in tied["ad_sets"][0]["ad"]["primary_text"].lower()
    md = metaspec.as_markdown(four)
    assert "## What to film" in md and "## The ladder" in md and "a room still full of old furniture" in md
    assert any("Ladder:" in line for line in metaspec.summary(four))


def test_the_lead_form_asks_what_it_may_and_closes_out_of_area():
    form = metaspec.lead_form(example())
    keys = [q["key"] for q in form["questions"]]
    assert keys == ["street_address", "county", "condition", "occupancy", "timeline", "owner", "full_name",
                    "phone_number", "email"]
    county = form["questions"][1]
    assert county["options"] == ["Knox County", "Blount County", "Somewhere else"] and county["closes_on"] == ["Somewhere else"]
    assert form["questions"][2]["options"] == ["Move-in ready", "Needs some work", "Needs a lot of work", "Not sure"]
    assert form["questions"][3]["options"] == ["I live there", "Tenants", "It's vacant", "A family member"]
    assert form["questions"][5]["options"] == ["Yes, I'm an owner", "I'm handling it for family or an estate", "No"]
    assert form["higher_intent"] and form["phone_verification"] and "Knox County and Blount County" in form["closing"]["body"]
    for q in form["questions"]:
        assert not metaspec.FORM_NEVER.search(q.get("label") or ""), q
    bad = metaspec.campaign(example(), 1520)
    bad["lead_form"]["questions"].insert(2, {"key": "mortgage", "type": "CUSTOM", "label": "What is your mortgage balance?"})
    assert any("mortgage" in x for x in metaspec.check(bad))


def test_old_callers_still_work():
    split = metaspec.budget_split(3000, 8, metaspec.DEFAULT_FLOOR, 8)
    assert split["ad_sets"] == 1 and split["per_ad_set_daily"] == 50.0 and split["bench"] == 7 and "headroom" in split["note"]
    assert metaspec.budget_split(900)["ad_sets"] == 1 and "under one micro setup" in metaspec.budget_split(900)["note"]
    s = metaspec.campaign(example(), 4560, angles=["closing_date"], floor=50)
    assert s["base_angle"] == "closing_date" and s["ad_sets"][0]["name"].endswith("| Pick your closing date")


# ---------------------------------------------------------------------- Google: the plan, the URLs, the keywords
def test_the_editor_plan_sends_each_avatar_to_its_own_page_and_splits_the_sensitive_groups():
    p = example()
    groups = keywords.universe(p)
    plans = adsexport.campaign_plans(p, "Sellers | Test | Search", 49.34, copybank.google_ads(p, groups), groups=groups)
    assert len(plans) == 2 and all(pl["problems"] == [] for pl in plans)
    core, situ = plans
    assert core["audience_lists"] and not situ["audience_lists"] and "no audience lists" in situ["audience_note"]
    assert {g["name"] for g in situ["ad_groups"]} == {"situation_inherited", "situation_coowned", "situation_foreclosure"}
    assert abs(core["daily_budget"] + situ["daily_budget"] - 49.34) < 0.011
    urls = {g["name"]: g["final_url"] for pl in plans for g in pl["ad_groups"]}
    assert urls["situation_inherited"] == "https://www.example.com/?a=inherited"
    assert "situation_listed" not in urls and urls["core"] == "https://www.example.com"
    exact = keywords.exact_only(p)
    inh = next(g for g in situ["ad_groups"] if g["name"] == "situation_inherited")
    kinds = {}
    for kind, text in inh["keywords"]:
        kinds.setdefault(text.strip('[]"'), set()).add(kind)
    assert kinds["how to sell an inherited house knoxville"] == {"exact"} and "how to sell an inherited house knoxville" in exact
    assert kinds["sell inherited house knoxville"] == {"phrase", "exact"}
    csv_text = adsexport.editor_csv(plans)
    assert csv_text.count("\nCampaign,") == 0 and csv_text.splitlines()[0].startswith("Campaign,")
    assert "?a=coowned" in csv_text and "Sellers | Test | Search | Situations,Search" in csv_text
    one = adsexport.campaign_plans(p, "Sellers | Test | Search", 49.34, copybank.google_ads(p, groups), groups=groups, split=False)
    assert len(one) == 1 and not one[0]["audience_lists"]
    # An old caller building one campaign by hand: holding a sensitive group, it takes no audience lists.
    single = adsexport.campaign_plan(p, "Sellers | Test | Search", 49.34, copybank.google_ads(p, groups), groups=groups)
    assert not single["audience_lists"] and single["audience_note"] == adsexport.AUDIENCE_NOTE
    core_only = {g: w for g, w in groups.items() if not avatars.sensitive(avatars.avatar_for_group(g))}
    plain = adsexport.campaign_plan(p, "Sellers | Test | Search", 30, copybank.google_ads(p, core_only), groups=core_only)
    assert plain["audience_lists"] and plain["audience_note"] == ""
    assert adsexport.with_param("https://example.com/sell?x=1", "a=vacant") == "https://example.com/sell?x=1&a=vacant"


def test_no_default_negative_blocks_an_avatar_keyword():
    p = example()
    for aid in avatars.ORDER:
        g = avatars.get(aid)["google"]
        for kw in g["phrase"] + g["exact"]:
            assert keywords.negative_hit(kw) == "", (aid, kw, keywords.negative_hit(kw))
    u = keywords.universe(p)
    for aid in avatars.ORDER:
        words = u[avatars.google_group(aid)]
        assert words and not [w for w in words if keywords.negative_hit(w)], aid
    assert "situation_listed" not in u and "situation_coowned" in u and "situation_divorce" not in u
    flat = [w for v in u.values() for w in v]
    assert len(flat) == len(set(flat))


def test_the_copy_bank_knows_the_new_groups_and_the_versions():
    assert "situation_coowned" in copybank.GOOGLE_GROUPS and "situation_divorce" not in copybank.GOOGLE_GROUPS
    assert copybank.rsa_for("situation_divorce", "Knoxville") == copybank.rsa_for("situation_coowned", "Knoxville")
    assert copybank.nearest("going through a divorce") == "situation_coowned"
    assert "situation_listed" not in copybank.GOOGLE_GROUPS and copybank.nearest("sell without an agent") == "no_agent"
    assert copybank.nearest("my dad passed away") == "situation_inherited"
    v = copybank.meta_avatar_version("condition", "landlord", "Knox County")
    assert v["primary"][0].startswith("Own a rental with tenants in it? We buy houses in Knox County in any condition")
    assert v["headlines"] == copybank.meta_angle("condition", "Knox County")["headlines"] and not v["control"]
    assert v["visual"] == "a for rent sign in the yard"
    c = copybank.meta_avatar_version("as_is", "general", "Knox County")
    assert c["control"] and c["primary"] == copybank.meta_angle("as_is", "Knox County")["primary"]
    closing = copybank.meta_avatar_version("closing_date", "vacant", "Knox County")
    assert closing["primary"][0].startswith("Own a house that's sitting empty? Pick the day you close.")
    assert copybank.problems() == []


# ---------------------------------------------------------------------- the page
def test_the_page_follows_the_avatar():
    p = example()
    b = landing.brief("sell an inherited house in Knox County", p)
    assert b["avatar"] == "inherited" and b["headlines"][0]["text"].startswith("Sell an inherited house in Knox County")
    assert b["blocks"] == [] and any("probate" in q.lower() for q, _a in b["faq"])
    assert sum("probate" in q.lower() for q, _a in b["faq"]) == 1
    assert any("face in the ad is the face on the page" in c for c in b["checks"])
    assert any("same thing the ad's first line says" in c for c in b["checks"])
    d = landing.brief("a page for this market", p, url="https://www.example.com/sell?a=deadline")
    assert d["avatar"] == "deadline" and d["disclaimer"] == avatars.DEADLINE_DISCLAIMER
    assert avatars.DEADLINE_DISCLAIMER in d["sections"][-1]["copy"] and d["blocks"] == []
    g = landing.brief("sell my house fast in Knox County", p)
    assert g["avatar"] == "" and g["bullets"] == [] and "gclid" in g["form"]["hidden"] and "a" in g["form"]["hidden"]
    assert landing.avatar_for_page("", "", "landlord") == "landlord" and landing.avatar_for_page("a=listed") == ""
    assert avatars.landing("moving", p, area="Blount County")["headline"] == "Sell your Blount County house on your moving timeline"
    assert avatars.call_opener("vacant")["opener"].startswith("Thanks for asking about selling your house.")
    assert avatars.landing("general", p)["headline"].startswith("Sell your Knox County house")


# ---------------------------------------------------------------------- a death is the inherited avatar
DEATH_SAID = [
    "that was my mom's, she passed away", "My dad passed last year and we need to sell", "mom passed.",
    "I'm the executor of my father's estate", "my husband died in March", "it belonged to my grandmother",
    "we lost our dad in the spring", "she left me the house", "the house is in probate", "my late wife's house",
    "Grandma is in hospice and the family is selling her place", "my parents' house", "moms house needs work",
    "There is no will", "date of death was June 3", "I'm a widow", "inherited it from my uncle", "the family home",
    "my brother passed away and I'm handling it", "I'm the successor trustee", "after her death we",
    "We are the heirs", "she passed the house down to us", "funeral was last week",
]
NOT_DEATH = [
    "the house passed inspection", "the AC died last summer", "my son passed the bar exam", "I'm a real estate agent",
    "we passed on an offer", "selling was my mom's idea", "the water heater died", "death trap of a kitchen",
    "I will sell if the price is right", "my daughter passed her driving test", "the tenants left me the keys",
    "a real-estate investor", "",
]


def test_anything_about_a_death_is_an_inherited_house():
    for text in DEATH_SAID:
        assert avatars.says_inherited(text), text
        assert avatars.avatar_of_words(text) == "inherited", text
    for text in NOT_DEATH:
        assert not avatars.says_inherited(text), text
    # curly apostrophes read the same as straight ones
    assert avatars.says_inherited("that was my mom" + chr(0x2019) + "s, she passed away")
    # the inherited avatar names a death on Google, never on Meta or in the call
    g = avatars.get("inherited")["google"]
    assert "sell house after death" in g["phrase"] and "how to sell a house after a parent dies" in g["exact"]
    assert not avatars.ASSUMES.search(avatars.get("inherited")["meta"]["hook"])
    assert not avatars.ASSUMES.search(avatars.call_opener("inherited")["opener"])
    assert "a death in the family" in avatars.USUAL_11[0][0] and avatars.problems() == []


def test_expired_listings_and_fsbo_are_left_out():
    assert "listed" not in avatars.AVATARS and "situation_listed" not in copybank.GOOGLE_GROUPS
    assert "listed" not in keywords.SITUATION and "sell house by owner fast" not in keywords.NO_AGENT
    for search, neg in (("for sale by owner knoxville", "for sale by owner"), ("fsbo houses", "fsbo"),
                        ("sell my house by owner fast", "by owner"), ("expired listing help", "expired listing"),
                        ("what to do when my listing expired", ""), ("should i relist my house", "relist")):
        got = keywords.negative_hit(search)
        assert got == neg or (neg == "" and got in ("", "listing expired")), (search, got)
    assert keywords.negative_hit("sell my house without a realtor") == ""
    assert keywords.negative_hit("we buy houses knoxville") == ""
    for ask in ("ad copy for expired listings", "FSBO", "houses that didn't sell", "sell by owner"):
        assert avatars.dropped(ask), ask
    for ask in ("inherited houses that didn't sell", "sell off market", "no agent, no showings", ""):
        assert not avatars.dropped(ask), ask
    assert "not worth the time" in avatars.DROPPED_WHY and "negative keywords" in avatars.DROPPED_WHY
