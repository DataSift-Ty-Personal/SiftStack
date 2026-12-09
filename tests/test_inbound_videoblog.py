"""Video to blog post and the SEO content plan (inbound/videoblog.py, inbound/seoplan.py): the article from a
transcript, the facts check, the checks, the flywheel pack, the published-assets record, the clusters and the
90-day plan, and the calendar's blog step. Zero network: an invented business, an invented transcript, a fake
model. Every person, street and number is invented (Example and Sample streets, the 865-555-01xx exchange).
"""
from __future__ import annotations

import copy
import json
import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from inbound import content, seoplan, videoblog  # noqa: E402

TALK = [
    "Who can sell a house that is still in probate in Knox County?",
    "That is the question I get more than any other, so let's walk through it together.",
    "The short answer is that only the personal representative the court names can sign for the estate.",
    "Until the court names that person, nobody can sign a deed for the house.",
    "The court gives the personal representative a paper called letters, and the title company will ask to see them.",
    "Without those letters the sale stops at the closing table.",
    "So the first step is opening the estate with the court that handles probate in Knox County.",
    "You bring the death certificate, and you bring the will if there is one.",
    "If there is no will, the court still names someone, usually a close family member.",
    "That part can take a few weeks, depending on how busy the court is.",
    "While you wait, keep the house insured and keep the utilities on.",
    "An empty house with the power off can get damaged fast in the winter.",
    "Pipes freeze, and then a simple sale turns into a repair job nobody wanted.",
    "The second step is finding out whether the sale needs the court's approval.",
    "Some sales need the court to approve them, and some do not.",
    "The will and the state law decide which kind of sale you have.",
    "Ask the estate's attorney which rule applies before anyone signs anything.",
    "I am not an attorney, and the attorney is the person who should answer that one.",
    "What I can tell you is what we see when a family sells an estate house to us.",
    "Most families want three things: a fair number, a simple process, and no surprises at closing.",
    "The third step is getting the family on the same page.",
    "Everyone who has to sign must agree, and that is where many sales slow down.",
    "One brother wants to keep the house, one sister wants to sell it, and the cousin lives out of state.",
    "A written offer helps here, because it gives everyone a real number to talk about.",
    "We send the same offer to every person on the list, so nobody feels left out.",
    "Then the family can decide together, without anyone being pushed.",
    "Can the house be sold before probate is finished?",
    "Often it can, once the court names the personal representative and the attorney says the sale is allowed.",
    "The estate does not have to be closed before the house is sold.",
    "In fact, many estates sell the house first, because the money pays the estate's bills.",
    "The fourth step is cleaning out the house, or deciding not to.",
    "You do not have to empty the house before you sell it to us.",
    "Take the photos, the papers and anything that matters to the family first.",
    "Leave the rest, and we take care of it after closing.",
    "That saves most families two or three weekends of hauling furniture.",
    "It also saves the cost of a dumpster and a cleaning crew.",
    "The fifth step is the closing itself.",
    "The personal representative signs at closing, not every heir.",
    "The title company checks the letters, checks the deed, and handles the money.",
    "The money from the sale goes to the estate first.",
    "Then it goes out to the heirs the way the will or the law says.",
    "Nobody should hand money to a buyer before closing.",
    "If a buyer asks you for a fee up front, walk away.",
    "A real buyer pays for the title work and the closing, and the money sits with the title company.",
    "How long does the whole thing take?",
    "It depends on the court and on the family, more than on the house.",
    "Once the personal representative has letters and the family agrees, we can close in about thirty days.",
    "Sometimes faster, sometimes slower, and we tell you right away if anything could change the date.",
    "What if the house needs a lot of work?",
    "That is common with an estate house, because the person who lived there was often older.",
    "The roof may be old, the kitchen may be from another era, and the yard may need help.",
    "We buy houses as they are, so the family does not have to fix anything first.",
    "That is the trade: you usually get less than a listing might bring, and you skip the repairs and the showings.",
    "Some families should list the house with an agent instead, and I tell them so.",
    "If the house is in good shape and nobody is in a hurry, a listing may bring more money.",
    "If the house needs work, or the family lives far away, a cash sale is often simpler.",
    "What papers should you find before you call anyone?",
    "Find the will, find the court's letters, and find the deed to the house.",
    "If you can find the last tax bill and the mortgage statement, bring those too.",
    "Those papers answer most of the questions a buyer or an attorney will ask.",
    "Here is what I would do this week if I were in your shoes.",
    "Call the estate's attorney and ask whether the sale needs the court's approval.",
    "Walk through the house and take the things that matter to the family.",
    "Then get one written offer, so the family has a real number on the table.",
    "You do not have to take it, and it costs nothing to ask.",
    "If you have a house in Knox County that came through an estate, call or text us at 865-555-0100.",
    "We will walk you through your choices, even if the answer is that you should list it.",
    "Thanks for watching, and I hope this made the probate part a little less confusing.",
]


def _vtt(sents=TALK, rate=2.6) -> str:
    def st(t: float) -> str:
        return "%02d:%02d:%06.3f" % (int(t // 3600), int(t % 3600 // 60), t % 60)
    out, t = ["WEBVTT", ""], 0.0
    for s in sents:
        d = len(s.split()) / rate
        out += ["%s --> %s" % (st(t), st(t + d)), s, ""]
        t += d + 0.4
    return "\n".join(out)


def prof() -> dict:
    p = json.loads((ROOT / "team" / "inbound_profile.example.json").read_text(encoding="utf-8"))
    p["business"]["example"] = False
    p["business"]["owner_name"] = "Sam Sample"
    p["business"]["owner_role"] = "owner"
    p["content"] = {"youtube_channel_id": "UCexampleexampleexample1"}
    return p


HAVE = [
    {"slug": "clean-out-family-house", "title": "Cleaning out a family house before a sale", "status": "published",
     "url": "https://www.example.com/blog/clean-out-family-house/", "kind": "guide", "avatar": "inherited",
     "topics": ["inherited", "belongings", "estate house"], "published": "2026-11-02"},
    {"slug": "who-signs-estate-sale", "title": "Who signs when an estate sells a house", "status": "published",
     "url": "https://www.example.com/blog/who-signs-estate-sale/", "kind": "guide", "avatar": "inherited",
     "topics": ["probate", "executor"], "published": "2026-10-12"},
]


def art(**kw) -> dict:
    args = dict(video_url="https://www.youtube.com/watch?v=AbCdEfGhIj0", published="2026-12-01",
                local_facts=["Fact: the Knox County Chancery Court handles probate (source: the court's web page)"],
                have=HAVE, today=date(2026, 12, 7))
    args.update(kw)
    return videoblog.article(_vtt(), prof(), **args)


# ---------------------------------------------------------------------- the article
def test_template_article_shape_and_checks():
    a = art()
    assert a["source"] == "template" and a["place"] == "Knox County" and a["avatar"] == "inherited"
    assert "probate" in a["keyword"] and "knox county" in a["keyword"]
    assert len(a["seo_title"]) <= 60 and "Knox County" in a["seo_title"]
    assert len(a["meta_description"]) <= 155 and a["meta_description"]
    assert 40 <= videoblog.word_count(a["intro"]) <= 100
    assert len(a["sections"]) >= 3 and all(s["h2"].endswith("?") for s in a["sections"])
    assert a["faq"] and all(f["q"].endswith("?") and f["a"] for f in a["faq"])
    assert 3 <= len(a["takeaways"]) <= 5
    assert "youtube-nocookie.com/embed/AbCdEfGhIj0" in a["embed"] and 'title="' in a["embed"]
    assert a["cta"]["url"].startswith("https://www.example.com/?a=inherited&utm_source=blog&utm_medium=organic&utm_campaign=")
    assert a["author"]["name"] == "Sam Sample" and "Example Home Buyers" in a["author"]["bio"]
    links = a["internal_links"]
    assert len(links) >= 3 and links[0]["kind"] == "pillar" and any(x["kind"] == "sibling" for x in links)
    types = [n["@type"] for n in a["schema"]]
    assert types == ["BlogPosting", "VideoObject", "FAQPage", "BreadcrumbList"]
    video = a["schema"][1]
    assert video["embedUrl"].endswith("/embed/AbCdEfGhIj0") and video["uploadDate"] == "2026-12-01"
    assert video["duration"].startswith("PT") and "contentUrl" not in video
    assert video["thumbnailUrl"] == ["https://i.ytimg.com/vi/AbCdEfGhIj0/hqdefault.jpg"]
    assert not a["blocking"], a["blocking"]
    for s in a["sections"]:
        for q in s["quotes"]:
            assert videoblog.is_quote(q, a["_sentences"])
    text = videoblog.page_text(a)
    assert chr(0x2014) not in text and chr(0x2013) not in text
    assert "865-555-0100" not in text and "call or text" not in text.lower()


def test_words_and_keyword_rules():
    a = art()
    assert videoblog.WORDS_MIN <= a["word_count"] <= videoblog.WORDS_MAX, a["word_count"]
    assert videoblog.has_keyword(a["seo_title"], a["keyword"]) and videoblog.has_keyword(a["h1"], a["keyword"])
    assert videoblog.density(videoblog.page_text(a), a["keyword"]) < videoblog.DENSITY_MAX
    stuffed = dict(a, intro=(a["keyword"] + " ") * 30)
    b, _, _ = videoblog.review(stuffed, prof())
    assert any("keyword" in x and "stuffing" in x for x in b)


def test_facts_check_drops_what_nothing_says():
    g = videoblog.Ground(_vtt() + " Knox County Tennessee")
    assert g.missing("We can close in about thirty days.") == []
    assert g.missing("We can close in about 30 days.") == []          # said as words, written as digits
    assert "7" in g.missing("We close in 7 days.")
    assert "Sevier County" in g.missing("We also buy in Sevier County.")
    assert any("1044" in x for x in g.missing("Public Chapter 1044 sets the rule."))
    assert "Georgia" in g.missing("Many heirs live in Georgia.")
    assert g.missing("Five steps, five weeks.") != []


def test_a_county_after_a_sentence_word_is_still_the_county_given():
    g = videoblog.Ground(_vtt() + " Knox County Tennessee")
    assert g.missing("Whether Knox County homeowners sell or wait, the court names the representative.") == []
    assert any("Sevier County" in x for x in g.missing("Whether Sevier County homeowners sell or wait."))


def test_a_model_draft_is_checked_and_sent_back_once():
    calls = []

    def writer(system, user):
        calls.append(user)
        good = {"seo_title": "Selling a house through probate in Knox County",
                "meta_description": "Who can sell a house in probate in Knox County, what papers to find, and how the "
                                    "closing works.",
                "h1": "Selling a house through probate in Knox County",
                "intro": ("Only the personal representative the court names can sign for the estate. Until the court "
                          "names that person, nobody can sign a deed for the house. The court gives that person "
                          "letters, and the title company will ask to see them before closing in Knox County."),
                "sections": [{"h2": "Who can sell a house in probate?", "body": "Only the personal representative can "
                              "sign.\n\nThe title company will ask for the letters.",
                              "quotes": ["Without those letters the sale stops at the closing table."]},
                             {"h2": "Does the sale need the court's approval?", "body": "Some sales need it and some do "
                              "not. Ask the estate's attorney which rule applies.", "quotes": []},
                             {"h2": "How long does it take?", "body": "We can close in about thirty days once the "
                              "letters are in hand." if len(calls) > 1 else "We close in 7 days, every time.",
                              "quotes": ["This quote was never said in the video."] if len(calls) == 1 else []}],
                "faq": [{"q": "Do we have to clean out the house?", "a": "No. Take what matters and leave the rest."},
                        {"q": "Who signs at closing?", "a": "The personal representative signs at closing."}],
                "takeaways": ["Only the personal representative can sign.", "Find the will, the letters and the deed.",
                              "Nobody should hand money to a buyer before closing."]}
        return good, 0.02
    a = art(writer=writer)
    assert len(calls) == 2, "a draft with a broken line goes back once"
    assert "7 days" in calls[1] or "never said" in calls[1]
    text = videoblog.page_text(a)
    assert "7 days" not in text and "never said" not in text
    assert a["source"] in ("model", "mixed") and a["usd"] == pytest.approx(0.04)
    assert not any("states" in x for x in a["blocking"])


def test_a_broken_model_line_is_dropped_after_the_second_try():
    def writer(system, user):
        return {"intro": "We buy every house in Sevier County and we stop the foreclosure for you in 3 days.",
                "sections": [], "faq": [], "takeaways": []}, 0.01
    a = art(writer=writer)
    text = videoblog.page_text(a)
    assert "Sevier" not in text and "stop the foreclosure" not in text and a["source"] == "template"


def test_blocking_rules_on_the_page():
    a = art()
    bad = copy.deepcopy(a)
    bad["sections"][0]["body"] += "\n\nSelling to us lets the family avoid probate entirely."
    bad["sections"][1]["body"] += "\n\nWe guarantee a closing date."
    bad["sections"][2]["body"] += "\n\nWe can stop the foreclosure on your house."
    bad["takeaways"].append("A past seller said we were the best buyer in town.")
    b, _, _ = videoblog.review(bad, prof())
    joined = " ".join(b)
    assert "AVOID-PROBATE" in joined and "GUARANTEE" in joined and "G-RESCUE" in joined
    assert "review or a past seller" in joined
    ok, _, _ = videoblog.review(bad, prof(), testimonials=["A past seller said we were the best buyer in town."])
    assert not any("past seller" in x for x in ok)


def test_doorway_against_another_post():
    a = art()
    twin = videoblog.page_text(a).replace("Knox County", "Blount County")
    b, _, _ = videoblog.review(a, prof(), other_posts={"https://www.example.com/blog/twin/": twin})
    assert any(x.startswith("doorway") for x in b)


def test_no_transcript_and_no_author():
    p = prof()
    a = videoblog.article("", p)
    assert a["problems"] == ["there is no transcript, so there is nothing to write the post from"]
    p["business"].pop("owner_name")
    a = videoblog.article(_vtt(), p, today=date(2026, 12, 7))
    assert any("only a first name" in x for x in a["problems"])


def test_plain_text_transcript_still_makes_a_post():
    a = videoblog.article(" ".join(TALK), prof(), keyword="sell house in probate knox county",
                          video_id="AbCdEfGhIj0", today=date(2026, 12, 7))
    assert len(a["sections"]) >= 3 and not a["blocking"] and a["duration"] == ""


def test_markdown_and_html():
    a = art()
    md = videoblog.markdown(a)
    assert md.startswith("---\ntitle: ") and "# %s" % a["h1"] in md and "## Questions people ask" in md
    frag = videoblog.html(a)
    assert "<h1>" not in frag and frag.count('type="application/ld+json"') == 4 and "<iframe" in frag
    page = videoblog.html(a, standalone=True)
    assert page.startswith("<!doctype html>") and "<h1>" in page and 'rel="canonical"' in page
    assert "\r\n" not in md and chr(0x2014) not in md


def test_iso_duration_and_video_ids():
    assert videoblog.iso_duration(510) == "PT8M30S" and videoblog.iso_duration("1:02:03") == "PT1H2M3S"
    assert videoblog.iso_duration("PT5M") == "PT5M" and videoblog.iso_duration("") == ""
    assert videoblog.video_id_of("https://youtu.be/AbCdEfGhIj0?t=3") == "AbCdEfGhIj0"
    assert videoblog.video_id_of("https://www.youtube.com/shorts/AbCdEfGhIj0") == "AbCdEfGhIj0"
    assert videoblog.video_id_of("not a link") == ""


# ---------------------------------------------------------------------- the post for a site that plays the video
SITE_CONFIG = """import { defineCollection, z } from "astro:content";
// a comment with a brace { and a word: nope
const blog = defineCollection({
  type: "content",
  schema: z.object({
    title: z.string(),
    metaTitle: z.string().optional(),
    description: z.string().max(160, "too long, {really}"),
    pubDate: z.coerce.date(),
    heroImage: z.string().optional(),
    author: z.string().default("Sample Street Home Buyers"),
    tags: z.array(z.string()).default([]),
    draft: z.boolean().default(false),
    video: z.object({
      youtubeId: z.string().regex(/^[A-Za-z0-9_-]{11}$/),
      chapters: z.array(z.object({ start: z.number().int(), label: z.string() })).optional(),
    }).optional(),
  }),
});
export const collections = { blog };
"""


def test_the_site_file_carries_the_video_and_leaves_the_layouts_parts_out():
    from inbound import articles
    a = art()
    text = videoblog.astro(a, prof(), day=date(2026, 12, 8))
    fm = articles.parse_frontmatter(text)
    assert fm["title"] == a["h1"] and fm["pubDate"] == "2026-12-08" and fm["description"] == a["meta_description"]
    assert "pubDate: 2026-12-08" in text, "an unquoted date, as z.coerce.date reads it"
    v = fm["video"]
    assert v["youtubeId"] == "AbCdEfGhIj0" and v["uploadDate"] == "2026-12-01" and v["duration"].startswith("PT")
    assert articles.video_problems(v) == []
    chs = v.get("chapters") or []
    assert chs and chs[0]["start"] == 0 and all(y["start"] - x["start"] >= 10 for x, y in zip(chs, chs[1:]))
    assert "inherited property" in fm["tags"] and len(fm["tags"]) <= 5
    body = text.split("\n---\n", 1)[1]
    assert "\n# " not in body and "<iframe" not in body and "application/ld+json" not in body
    assert "About the author" not in body and a["cta"]["text"] not in body, "the layout prints those"
    assert "<!-- %s -->" % content.STORY_SLOT in body, "the open story slot is a comment, never on the page"
    assert "https://www.example.com/blog/" not in body, "links into the site are paths, for preview builds"
    assert articles.astro_problems(text, articles.ASTRO_KEYS + ("metaTitle", "video")) == []
    assert any("'video'" in x for x in articles.astro_problems(text)), "a site without a video block refuses it"
    assert "\r\n" not in text and chr(0x2014) not in text and chr(0x2013) not in text


def test_the_videos_own_chapters_win_and_a_bad_set_is_dropped():
    given = [(0, "Who signs"), (40, "The court's letters"), (95, "Closing day")]
    a = art(chapters=given)
    assert [c["label"] for c in a["chapters"]] == ["Who signs", "The court's letters", "Closing day"]
    assert videoblog.site_chapters(a) == [{"start": 0, "label": "Who signs"}, {"start": 40, "label": "The court's letters"},
                                          {"start": 95, "label": "Closing day"}]
    assert art(chapters=[(5, "Late start"), (40, "Two"), (95, "Three")])["chapters"] == [], \
        "YouTube shows no chapters that do not start at 0:00, so the site shows none either"
    plain = videoblog.article(" ".join(TALK), prof(), video_url="https://youtu.be/AbCdEfGhIj0", today=date(2026, 12, 7))
    from inbound import articles
    v = articles.parse_frontmatter(videoblog.astro(plain, prof()))["video"]
    assert "chapters" not in v and any("length" in x for x in articles.video_problems(v)), \
        "plain text has no times: no chapters, and the length must be given"


def test_the_release_reads_the_sites_own_fields(tmp_path):
    from inbound import articles
    run = tmp_path / "run"
    run.mkdir()
    post = run / "post.md"
    post.write_bytes(videoblog.astro(art(), prof(), day=date(2026, 12, 8)).encode("utf-8"))
    old = tmp_path / "old_site"
    (old / "src" / "content" / "blog").mkdir(parents=True)
    (old / "src" / "content" / "config.ts").write_text(SITE_CONFIG.replace("    video:", "    clip:"), encoding="utf-8")
    got = articles.release_astro(post, str(old), "who-signs", articles.file_sha(post))
    assert not got["ok"] and "no video block" in got["why"], got
    new = tmp_path / "new_site"
    (new / "src" / "content" / "blog").mkdir(parents=True)
    (new / "src" / "content" / "config.ts").write_text(SITE_CONFIG, encoding="utf-8")
    assert articles.collection_keys(new) == ("title", "metaTitle", "description", "pubDate", "heroImage", "author",
                                             "tags", "draft", "video")
    got = articles.release_astro(post, str(new), "who-signs", articles.file_sha(post))
    assert got["ok"] and Path(got["path"]).name == "who-signs.md"
    assert articles.collection_keys(tmp_path / "nowhere") is None


def test_the_workflow_reads_chapters_pasted_from_youtube():
    from agents.workflows import video_blog
    assert video_blog.chapters_of("0:00 Intro | 1:35 Who signs | 1:02:03 Closing") == [
        (0.0, "Intro"), (95.0, "Who signs"), (3723.0, "Closing")]
    assert video_blog.chapters_of("0:00 Intro\nno time here\n2:10 Taxes") == [(0.0, "Intro"), (130.0, "Taxes")]
    assert video_blog.chapters_of("") == []


# ---------------------------------------------------------------------- the flywheel pack
def test_pack_pieces_follow_the_public_rules():
    a = art()
    pk = videoblog.pack(a, _vtt(), prof(), have=HAVE)
    g = pk["gbp_post"]
    assert g["ok"] and len(g["text"]) <= 1500 and "http" not in g["text"] and "probate" not in g["text"].lower()
    assert g["url"].endswith("utm_source=gbp&utm_medium=organic&utm_campaign=%s" % a["slug"])
    for name in ("facebook", "instagram", "linkedin"):
        s = pk["social"][name]
        assert s["ok"], (name, s["checks"])
    assert "http" not in pk["social"]["instagram"]["text"]
    assert pk["newsletter"]["ok"] and pk["newsletter"]["text"].count("http") == 1
    assert 1 <= len(pk["shorts"]["clips"]) <= 3
    line = pk["youtube_first_line"]["line"]
    assert line.startswith("Read the full guide for Knox County: https://") and "utm_source=youtube" in line
    assert pk["links_to_add"] and all(x["to"] == a["url"] for x in pk["links_to_add"])
    assert pk["link_angle"]["kinds"][0] in ("data_story", "resource_page")
    assert set(pk["link_angle"]["kinds"]) <= set(videoblog.LINK_KINDS)
    assert not pk["problems"]


# ---------------------------------------------------------------------- the published-assets record
def test_assets_and_mark_published(tmp_path):
    a = art()
    rec = videoblog.save_draft(a, data_dir=tmp_path)
    assert rec["status"] == "draft" and videoblog.assets(tmp_path) == []
    out = videoblog.mark_published(a["slug"], "https://www.example.com/blog/%s/" % a["slug"], data_dir=tmp_path)
    assert out["status"] == "published" and out["published"]
    got = videoblog.assets(tmp_path)
    assert got == [{"url": "https://www.example.com/blog/%s/" % a["slug"], "title": a["h1"], "kind": "guide",
                    "topics": a["topics"], "avatar": "inherited", "published": out["published"]}]
    hand = videoblog.mark_published("", "https://www.example.com/blog/selling-a-rental-with-tenants/",
                                    data_dir=tmp_path, title="Selling a rental with tenants", avatar="landlord",
                                    published="2026-12-20")
    assert videoblog.assets(tmp_path)[0]["url"] == hand["url"]
    with pytest.raises(ValueError):
        videoblog.mark_published("x", "not a url", data_dir=tmp_path)
    videoblog.save_draft(a, data_dir=tmp_path)            # a re-run keeps the live URL
    assert videoblog.record(a["slug"], tmp_path)["status"] == "published"
    assert not list(tmp_path.glob("videoblog/.posts-*")), "the write is atomic and leaves no temp file"
    best = videoblog.best_asset(videoblog.assets(tmp_path) + [dict(got[0], kind="data", url="https://www.example.com/d/")])
    assert best["kind"] == "data"


def test_due_drafts(tmp_path):
    a = art()
    videoblog.save_draft(a, data_dir=tmp_path)
    assert videoblog.due_drafts(today=date.today(), data_dir=tmp_path) == []
    late = videoblog.due_drafts(today=date.fromordinal(date.today().toordinal() + 15), data_dir=tmp_path)
    assert len(late) == 1 and late[0]["age_days"] >= 14


def test_a_second_video_on_one_search_gets_its_own_record(tmp_path):
    a = art()
    videoblog.save_draft(a, data_dir=tmp_path)
    live = "https://www.example.com/blog/%s/" % a["slug"]
    videoblog.mark_published(a["slug"], live, data_dir=tmp_path)
    assert videoblog.free_slug(a["slug"], "AbCdEfGhIj0", tmp_path) == a["slug"], "the same video keeps its record"
    other = videoblog.free_slug(a["slug"], "ZyXwVuTsRq9", tmp_path)
    assert other == a["slug"] + "-2"
    assert videoblog.free_slug(a["slug"], "", tmp_path) == other, "a post naming no video never takes one that does"
    b = art(video_url="https://www.youtube.com/watch?v=ZyXwVuTsRq9", slug=other)
    assert b["slug"] == other and other in b["url"] and ("utm_campaign=%s" % other) in b["cta"]["url"]
    assert any(n.get("url") == b["url"] for n in b["schema"] if n.get("@type") == "BlogPosting")
    videoblog.save_draft(b, data_dir=tmp_path)
    first = videoblog.record(a["slug"], tmp_path)
    assert first["url"] == live and first["video_id"] == "AbCdEfGhIj0" and first["status"] == "published"
    assert videoblog.find_video("ZyXwVuTsRq9", tmp_path)["slug"] == other
    assert art(slug="Not a slug!")["slug"] == a["slug"], "a slug that is not one falls back to the keyword's"
    long = "x" * 30 + "-" + "y" * 29
    videoblog.save_draft({"slug": long, "h1": "A long one", "video_id": "AAAAAAAAAAA"}, data_dir=tmp_path)
    s = videoblog.free_slug(long, "BBBBBBBBBBB", tmp_path)
    assert s != long and s.endswith("-2") and len(s) <= 60
    unpub = {"slug": "plain-draft", "h1": "A plain draft"}
    videoblog.save_draft(unpub, data_dir=tmp_path)
    assert videoblog.free_slug("plain-draft", "CCCCCCCCCCC", tmp_path) == "plain-draft", \
        "an unpublished draft that names no video is replaced by its re-run"


# ---------------------------------------------------------------------- the SEO plan
def test_clusters_gaps_plan_and_links():
    p = prof()
    have = [dict(h) for h in HAVE] + [{"slug": "sell-rental-tenants", "title": "Selling a rental with tenants in place",
                                       "status": "draft", "url": "", "kind": "guide", "avatar": "landlord",
                                       "topics": ["tenants", "sell rental property with tenants"], "published": ""}]
    rows = [{"query": "sell inherited house knox county", "page": "", "clicks": 2, "impressions": 300, "position": 12.0}]
    cl = seoplan.clusters(p, have, gsc_rows=rows)
    ids = [c["avatar"] for c in cl]
    assert ids[:7] == ["inherited", "repairs", "landlord", "vacant", "moving", "coowned", "deadline"]
    inh = cl[0]
    assert inh["pillar"]["url"] == "https://www.example.com/?a=inherited" and inh["pillar"]["status"] == "stand-in"
    assert inh["spokes"][0]["source"] == "search" and inh["spokes"][0]["evidence"]["impressions"] == 300
    assert any(s["status"] == "have" for s in inh["spokes"])
    assert any(s["status"] == "draft" for c in cl if c["avatar"] == "landlord" for s in c["spokes"])
    ranked = seoplan.clusters(p, have, sizing={"shares": {"landlord": 0.4, "inherited": 0.1}})
    assert ranked[0]["avatar"] == "landlord"
    gaps = seoplan.gaps(cl)
    assert gaps and all(g["status"] == "missing" for g in gaps)
    plan = seoplan.plan_90(p, have, start=date(2026, 12, 7), clusters=cl)
    assert len(plan["weeks"]) == 13 and all(w["post"] == "the same week (video_blog)" for w in plan["weeks"])
    assert sum(1 for w in plan["weeks"] if w.get("link_push")) >= 3
    assert any(w.get("refresh") for w in plan["weeks"])
    lm = seoplan.link_map(cl)
    assert any(x["from_kind"] == "pillar" for x in lm) and any(x["from_kind"] == "spoke" for x in lm)
    md = seoplan.markdown(p, cl, plan)
    assert "## Inherited house" in md and chr(0x2014) not in md


def test_refresh_rule():
    items = [{"url": "https://www.example.com/blog/a/", "title": "A", "published": "2025-11-01", "kind": "guide"},
             {"url": "https://www.example.com/blog/b/", "title": "B", "published": "2026-11-20", "kind": "guide"}]
    rows = [{"query": "x", "page": "https://www.example.com/blog/b/", "clicks": 1, "impressions": 200, "position": 11.0}]
    due = seoplan.refresh_due(items, rows, today=date(2026, 12, 7))
    urls = {d["url"]: d["why"] for d in due}
    assert "https://www.example.com/blog/a/" in urls and "https://www.example.com/blog/b/" in urls


# ---------------------------------------------------------------------- the calendar's blog step
def test_calendar_gains_the_blog_step_and_one_link_push_a_month():
    p = prof()
    cal = content.calendar(p, weeks=5, start=date(2026, 12, 28))
    assert all(w["blog"]["workflow"] == "video_blog" for w in cal["weeks"])
    assert not any(w.get("link_push") for w in cal["weeks"]), "no link push unless the link builder's assets are passed"
    lines = content.calendar_lines(cal)
    assert all("post the same week (video_blog)" in ln for ln in lines[1::2][:5])
    assets = [{"url": "https://www.example.com/blog/a/", "title": "A guide", "kind": "guide", "published": "2026-11-01"}]
    cal = content.calendar(p, weeks=5, start=date(2026, 12, 28), link_assets=assets)
    pushes = [w for w in cal["weeks"] if w.get("link_push")]
    assert len(pushes) == 1 and pushes[0]["starts"] == "2027-01-04"
    assert any("Link push for A guide (link_outreach)" in ln for ln in content.calendar_lines(cal))
    rows = content.calendar_rows(cal)
    assert sum(1 for r in rows if r["type"] == "blog post") == 5 and sum(1 for r in rows if r["type"] == "link push") == 1


# ---------------------------------------------------------------------- round 4: the blend
def test_a_published_post_hands_one_business_profile_post_to_the_post_stage(tmp_path, monkeypatch):
    from inbound import compliance, history, textrules
    monkeypatch.setenv("INBOUND_DATA_DIR", str(tmp_path))
    a = art()
    pk = videoblog.pack(a, _vtt(), prof(), have=HAVE)
    videoblog.save_draft(a, gbp_post=pk["gbp_post"])
    live = "https://www.example.com/blog/%s/" % a["slug"]
    out = videoblog.mark_published(a["slug"], live)
    ready = history.drafts("post_ready")
    assert len(ready) == 1 and ready[0]["subject"] == live and out["post_ready_draft"] == ready[0]["id"]
    body = ready[0]["body"]
    assert {"text", "url", "title", "slug"} <= set(body) and body["slug"] == a["slug"] and body["text"] == pk["gbp_post"]["text"]
    assert len(body["text"]) < videoblog.POST_READY_MAX and "utm_source=gbp" in body["url"]
    assert not textrules.PHONE.search(body["text"]) and not textrules.EMAIL.search(body["text"])
    assert not compliance.blocking(compliance.check(body["text"], "gbp_post", extra={"has_cta_button": True}))
    videoblog.mark_published(a["slug"], live)
    assert len(history.drafts("post_ready")) == 1, "a post marked published twice hands over once"
    by_hand = videoblog.mark_published("", "https://www.example.com/blog/selling-a-rental/", avatar="landlord",
                                       title="Selling a rental")
    assert len(history.drafts("post_ready")) == 2 and "selling a rental house" in history.drafts("post_ready")[0]["body"]["text"]
    other = tmp_path / "elsewhere"
    videoblog.save_draft(art(slug="kept-elsewhere"), data_dir=other)
    videoblog.mark_published("kept-elsewhere", "https://www.example.com/blog/kept-elsewhere/", data_dir=other)
    assert len(history.drafts("post_ready")) == 2 and by_hand["post_ready_draft"], \
        "a record kept outside the inbound history hands nothing over"


def test_ready_post_strips_contact_details_and_refuses_a_broken_text():
    rec = {"url": "https://www.example.com/blog/x/", "slug": "x", "title": "X", "avatar": "repairs",
           "gbp_post": {"text": "New on our website: a plain guide for homeowners. Call 865-555-0100, write "
                                "info@example.com or follow @samplehomes. https://www.example.com/blog/x/"}}
    body, why = videoblog.ready_post(rec)
    assert body and "865" not in body["text"] and "@" not in body["text"] and "http" not in body["text"] and not why
    rec["gbp_post"]["text"] = "We can stop the foreclosure on your house this week."
    body, why = videoblog.ready_post(rec)
    assert body is None and "Business Profile" in why


def test_owner_notes_and_brief_facts_ground_the_post_and_the_story():
    told = art(notes="Fact: We have bought houses in Knox County since 2019.\nStory: A family in Halls sold us "
                     "their mother's house and took only the photos and the quilts.",
               brief_facts=["Example Home Buyers is family owned."])
    assert told["owner_notes"] == ["We have bought houses in Knox County since 2019."]
    assert "2019" not in videoblog.Ground(_vtt()).text and not videoblog.Ground(told["_ground"]).missing(
        "We have bought houses in Knox County since 2019."), "the owner's own words may be stated"
    assert told["story"]["text"].startswith("A family in Halls") and told["story"]["source"].startswith("the owner")
    assert told["story"]["text"] in videoblog.page_text(told) and content.STORY_SLOT not in videoblog.markdown(told)
    assert not any("story is still the placeholder" in x for x in told["problems"])
    blank = art()
    assert content.STORY_SLOT in videoblog.markdown(blank) and content.STORY_SLOT in videoblog.html(blank)
    assert any("story is still the placeholder" in x for x in blank["problems"]) and not blank["blocking"]
    street = art(notes="Story: We bought 123 Example St from a family in Halls.")
    assert not street["story"]["text"] and any("story was left out" in n for n in street["notes"])
    calls = []

    def writer(system, user):
        calls.append(user)
        return None, 0.0
    art(writer=writer, notes="Fact: We have bought houses in Knox County since 2019.", brief_facts=["Family owned."])
    assert "the owner's own words" in calls[0] and "from its brief" in calls[0], "the writer sees both, labelled"


def test_the_post_suggests_links_from_site_pages_or_falls_back(monkeypatch):
    pages = [{"url": "https://www.example.com/", "title": "Home", "paragraphs": ["We buy houses in Knox County."]}]
    import inbound
    fake = type(sys)("inbound.linkgraph")
    fake.suggest_links_to = lambda url, phrases, pg, max_links=5: [
        {"source": "https://www.example.com/", "anchor": "houses in Knox County",
         "sentence": "We buy houses in Knox County.", "score": 0.8}]
    monkeypatch.setitem(sys.modules, "inbound.linkgraph", fake)
    monkeypatch.setattr(inbound, "linkgraph", fake, raising=False)
    a = art(site_pages=pages)
    assert a["link_source"] == "linkgraph" and a["links_from_site"][0]["anchor"] == "houses in Knox County"
    pk = videoblog.pack(a, _vtt(), prof(), have=HAVE)
    assert pk["links_to_add"][0]["from"] == "https://www.example.com/" and "already says it" in pk["links_to_add"][0]["why"]
    monkeypatch.setitem(sys.modules, "inbound.linkgraph", None)
    monkeypatch.delattr(inbound, "linkgraph", raising=False)
    b = art(site_pages=pages)
    assert b["link_source"] == "link map" and b["links_from_site"] == [], "no linkgraph: today's link map stands"


def test_the_skill_blog_command_reads_the_owner_notes_and_the_brief(tmp_path, monkeypatch, capsys):
    import importlib.util
    import socket

    def refuse(self, address):
        raise AssertionError("the skill command tried to reach the network: %r" % (address,))
    monkeypatch.setattr(socket.socket, "connect", refuse)
    for k in ("ANTHROPIC_API_KEY", "INBOUND_OUT"):
        monkeypatch.delenv(k, raising=False)
    saved = list(sys.path)
    spec = importlib.util.spec_from_file_location(
        "content_engine_skill_vb", Path(__file__).resolve().parents[1] / "skills" / "seller-content-engine" /
        "scripts" / "content_engine.py")
    ce = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(ce)
    finally:
        sys.path[:] = saved
    assert ce.main(["brief", "--example", "--out", str(tmp_path), "--fact",
                    "Story: A family in Halls sold us their mother's house and kept only the photos."]) == 0
    (tmp_path / "talk.vtt").write_text(_vtt(), encoding="utf-8")
    (tmp_path / "notes.txt").write_text("Fact: We have bought houses in Knox County since 2019.\n", encoding="utf-8")
    code = ce.main(["blog", "--example", "--out", str(tmp_path), "--captions", str(tmp_path / "talk.vtt"),
                    "--notes", str(tmp_path / "notes.txt"), "--brief", str(tmp_path / "brief.json")])
    capsys.readouterr()
    a = json.loads(next(p for p in tmp_path.glob("blog_*.json") if not p.name.endswith("_schema.json")).read_text(
        encoding="utf-8"))["article"]
    assert code in (0, 1) and a["owner_notes"] == ["We have bought houses in Knox County since 2019."]
    assert a["story"]["text"].startswith("A family in Halls") and a["brief_facts"]
    md = next(p for p in tmp_path.glob("blog_*.md") if not p.name.endswith("_pack.md")).read_text(encoding="utf-8")
    assert "A family in Halls" in md and content.STORY_SLOT not in md


def test_seo_plan_reads_the_map_and_the_gaps_and_is_unchanged_without():
    p = prof()
    have = [dict(h) for h in HAVE]
    before = seoplan.clusters(p, have)
    again = seoplan.clusters(p, have, keyword_map=[], content_gaps=[])
    assert [[s["video"] for s in c["spokes"]] for c in before] == [[s["video"] for s in c["spokes"]] for c in again]
    km = [{"keyword": "how long does it take to sell an inherited house knoxville", "main": True, "status": "missing",
           "page_type": "post", "cluster": "inherited", "priority": 30.0, "volume": 40, "volume_scope": "county",
           "target_url": ""},
          {"keyword": "who pays the taxes on an inherited house", "main": True, "status": "weak", "page_type": "post",
           "cluster": "inherited", "priority": None, "volume": None, "volume_scope": None,
           "target_url": "https://www.example.com/blog/taxes/", "position": 14.2},
          {"keyword": "sell inherited house knox county", "main": True, "status": "have", "page_type": "situation",
           "cluster": "inherited", "priority": 90.0, "volume": 90, "volume_scope": "county",
           "target_url": "https://www.example.com/inherited/"}]
    gaps = [{"question": "Can I sell my parents house before probate ends?", "avatar": "inherited",
             "engines": ["Google AI Overviews"]}]
    cl = seoplan.clusters(p, have, keyword_map=km, content_gaps=gaps)
    inh = next(c for c in cl if c["avatar"] == "inherited")
    first = inh["spokes"][:3]
    assert [s["source"] for s in first] == ["map", "map", "gap"], "the map's pages lead, best priority first"
    assert first[0]["keyword"] == km[0]["keyword"] and first[0]["video"].endswith("in Knoxville?")
    assert first[1]["status"] == "weak" and first[1]["url"] == "https://www.example.com/blog/taxes/"
    assert first[1]["watch"].endswith("today 14.2") and first[0]["done_when"].startswith("the video is up"), \
        "each spoke to make says when it is done and the number to watch, with today's value"
    assert first[2]["label"] == content.GAP_LABEL and inh["pillar"]["keyword"] == "sell inherited house knox county"
    made = [s for s in inh["spokes"] if s["status"] in ("missing", "weak")]
    assert len(made) <= seoplan.SPOKES_MAX and any(s["status"] == "have" for s in inh["spokes"]), \
        "the posts already written stay for the link map"
    assert inh["counts"]["weak"] == 1
    md = seoplan.markdown(p, cl)
    assert "keyword map: 40 searches a month, county" in md and content.GAP_LABEL in md
    assert "Done when (the number to watch)" in md and "today: no post yet" in md
    plan = seoplan.plan_90(p, have, start=date(2026, 12, 7), clusters=[inh], pace=3)
    vids = [v["video"] for w in plan["weeks"] for v in w["videos"]]
    assert vids[0] == first[0]["video"] and vids.index(first[1]["video"]) == len(vids) - 1, \
        "the map's best page is filmed first and a weak page after every missing one"


def test_the_sites_own_pages_and_posts_count_as_had():
    """Live 2026-12-08: a site with its own inherited, as-is and landlord pages and 16 posts read "0 have" in every
    cluster with each pillar a stand-in, and the content calendar told it to draft the inherited page again."""
    p = prof()
    km = [{"keyword": "sell inherited house knox county", "main": True, "status": "have", "page_type": "situation",
           "cluster": "inherited", "priority": 90.0, "volume": 90, "volume_scope": "county",
           "target_url": "https://www.example.com/inherited/"}]
    pages = [{"url": "https://www.example.com/blog/selling-an-inherited-house-knoxville/", "status": 200,
              "title": "Selling an Inherited House in Knoxville | Example Home Buyers",
              "h1": ["Selling an inherited house in Knoxville"]},
             {"url": "https://www.example.com/about-us/", "status": 200, "title": "About Us | Example Home Buyers"},
             {"url": "https://www.example.com/blog/gone/", "status": 404, "title": "Gone"}]
    posts = seoplan.site_posts(pages, p)
    assert [x["url"] for x in posts] == [pages[0]["url"]] and posts[0]["status"] == "published"
    assert posts[0]["title"] == "Selling an Inherited House in Knoxville", "the brand after the bar is left out"
    cl = seoplan.clusters(p, posts, keyword_map=km)
    inh = next(c for c in cl if c["avatar"] == "inherited")
    assert inh["pillar"]["status"] == "have" and inh["pillar"]["url"] == "https://www.example.com/inherited/"
    assert inh["counts"]["have"] >= 1, "the site's own post counts as written"
    bare = next(c for c in seoplan.clusters(p, []) if c["avatar"] == "inherited")
    assert bare["pillar"]["status"] != "have" and bare["counts"]["have"] == 0, "without them nothing reads as had"
    others = [t for t in content.ORDER if t != "inherited"]
    cal = content.calendar(p, weeks=1, keyword_map=km, start=date(2026, 12, 14), exclude=others)
    page = cal["weeks"][0]["page_update"]
    assert cal["weeks"][0]["video"]["topic"] == "inherited"
    assert page["action"] == "update" and page["page"] == "https://www.example.com/inherited/"
    assert page["watch"].endswith("today no data (connect Search Console)")
    blind = content.calendar(p, weeks=1, start=date(2026, 12, 14), exclude=others)
    assert blind["weeks"][0]["page_update"]["action"] == "draft", "with no map the page is drafted as before"
    work = km + [{"keyword": "sell house with code violations knoxville", "main": True, "status": "have",
                  "page_type": "situation", "cluster": "repairs", "priority": 50.0, "volume": 50,
                  "volume_scope": "county", "target_url": "https://www.example.com/code-violations/"},
                 {"keyword": "sell house as is knoxville", "main": True, "status": "have", "page_type": "situation",
                  "cluster": "repairs", "priority": 20.0, "volume": 20, "volume_scope": "county",
                  "target_url": "https://www.example.com/as-is/"}]
    cal2 = content.calendar(p, weeks=1, keyword_map=work, start=date(2026, 12, 14),
                            exclude=[t for t in content.ORDER if t != "as_is"])
    assert cal2["weeks"][0]["page_update"]["page"] == "https://www.example.com/as-is/", \
        "the situation's page whose search fits the topic, not its biggest page"
    plan = seoplan.plan_90(p, posts, start=date(2026, 12, 7), clusters=[inh], pace=1)
    assert not any((w.get("link_push") or {}).get("url") == pages[0]["url"] for w in plan["weeks"]), \
        "a post read from the crawl counts as written but is never picked for a link push"


def test_no_dash_backspace_or_crlf_in_the_files():
    names = ["src/inbound/videoblog.py", "src/inbound/seoplan.py", "src/agents/workflows/video_blog.py",
             "src/agents/workflows/seo_plan.py", "src/agents/autopilot/inbound_blog.py",
             "src/agents/selftest_inbound_videoblog.py", "tests/test_inbound_videoblog.py",
             "docs/inbound/seo-content-playbook.md"]
    for n in names:
        raw = (ROOT / n).read_bytes()
        text = raw.decode("utf-8")
        assert b"\x08" not in raw and b"\r\n" not in raw, n
        assert chr(0x2014) not in text and chr(0x2013) not in text, n
