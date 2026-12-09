"""seller_avatars: the seven seller avatars, ranked for this market, with the words each one meets on every
channel (Penn's workflow, team/roster.yaml).

The usual eleven seller types merged to seven (inbound/avatars.py): an inherited house (anything about a
death, a probate or an estate), a house that needs work, a rental with tenants, an empty house, a move, a
co-owned house and a date to sell by. An expired listing or a house for sale by its owner is left out on
purpose (avatars.DROPPED_WHY). The answer ranks them for the market: by the share of investor purchases each one explains when
Penn has run a seller seed (inbound/sellerseed.py, the newest sizing for the market asked, or for any market),
else in the default launch order. Each avatar comes with who it is, its Meta callout and the one visual to
film, its Google ad group and top keywords, its page headline and how the lead manager opens the call; one
avatar (the one asked for, else the first in the order) gets its full card. Written as a page (every card in
full) and a CSV.

Read only and free: no vendor, no model, nothing posted, sent or written anywhere but the run folder.
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

from .. import config, slack, store

SRC = Path(__file__).resolve().parents[2]
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from inbound import avatars, copybank, keywords  # noqa: E402
from inbound import profile as profile_mod  # noqa: E402

NAME = "seller_avatars"
PROFILE = None              # the selftest puts the invented example here
SIZING = None               # tests set a fake: a sizing dict, or a callable(market) returning one (or None)
CSV_COLS = ["rank", "avatar", "name", "covers", "share", "hook", "visual", "google_group", "sensitive", "page_headline"]


def _profile() -> dict:
    if PROFILE is not None:
        return PROFILE
    try:
        return profile_mod.load() or {}
    except Exception:  # noqa: BLE001  (no profile yet: the cards still read, with "your area")
        return {}


def _folder(task: dict) -> Path:
    d = config.RUNS_DIR / ("%s-%d" % (NAME, int(task["id"])))
    (d / "files").mkdir(parents=True, exist_ok=True)
    return d


def sizing(market: str = "") -> dict | None:
    """The newest seller seed sizing for the market (or any market), or None when Penn has run none yet."""
    if SIZING is not None:
        got = SIZING(market) if callable(SIZING) else SIZING
    else:
        try:
            from inbound import sellerseed
            got = sellerseed.load_sizing(market or "")
        except Exception:  # noqa: BLE001  (no seller seed module or file yet: the default order stands)
            got = None
    return got if isinstance(got, dict) and isinstance(got.get("shares"), dict) and got["shares"] else None


def _end(text: str) -> str:
    """The text with a closing period, unless it already ends a sentence."""
    t = str(text or "").strip()
    return t if not t or t[-1] in ".?!" else t + "."


def top_keywords(aid: str, profile: dict, n: int = 3) -> list[str]:
    """The avatar's first seeds as a seller types them here (the first place added), else as written."""
    g = avatars.get(aid)["google"]
    seeds = list(g["phrase"]) + list(g["exact"])
    places = keywords.places_of(profile or {})
    out = []
    for s in seeds[:n]:
        out.append("%s %s" % (s, places[0]) if places else s)
    return out


def card_line(rank: int, aid: str, area: str, profile: dict, share=None) -> dict:
    a = avatars.get(aid)
    m = avatars.meta_copy(aid, area)
    page = avatars.landing(aid, profile, area=area if area != "your area" else "")
    opener = avatars.call_opener(aid)
    return {"rank": rank, "avatar": aid, "name": a["name"], "covers": ", ".join(a["covers"]), "share": share,
            "who": a["who"], "hook": m["hook"], "review": m["review"], "visual": m["visual"],
            "google_group": a["google"]["group"], "sensitive": a["google"]["sensitive"],
            "keywords": top_keywords(aid, profile), "page_headline": page["headline"], "opener": opener["opener"]}


def full_card(aid: str, area: str, profile: dict) -> list[str]:
    """One avatar in full, as markdown lines."""
    a = avatars.get(aid)
    m = avatars.meta_copy(aid, area)
    page = avatars.landing(aid, profile, area=area if area != "your area" else "")
    call = avatars.call_opener(aid)
    g = a["google"]
    out = ["## %s (%s)" % (a["name"], aid), "",
           "Covers: %s. %s" % (", ".join(a["covers"]), a["situation"]), "",
           "- Who: %s" % a["who"], "- Wants: %s" % a["wants"], "- Worries about: %s" % a["worries"], "",
           "### Meta (one micro setup)", "",
           "Callout, the first line and the first five seconds: %s%s" % (
               m["hook"], " (a person reads it before it runs)" if m["review"] else ""),
           "The one visual to film: %s." % m["visual"], ""]
    if m.get("hook_review") and m["hook_review"] != m["hook"]:
        out += ["A stronger callout a person must approve first: %s" % m["hook_review"], ""]
    out += ["- Primary text: %s" % t for t in m["primary"]]
    out += ["- Headlines: %s" % "; ".join(m["headlines"]), "- Description: %s" % m["description"], "",
            "### Google search", "",
            "Ad group %s, final URL with ?%s%s." % (g["group"], avatars.url_param(aid),
                                                    (", in the campaign that takes no audience lists (%s)" % g["sensitive"])
                                                    if g["sensitive"] else ""), "",
            "- Phrase and exact: %s" % ", ".join(g["phrase"]), "- Exact only: %s" % ", ".join(g["exact"]), ""]
    if g.get("disclaimer"):
        out += ["The ad also carries: %s" % g["disclaimer"], ""]
    out += ["### The page (?%s)" % avatars.url_param(aid), "", "Headline: %s" % page["headline"],
            "Under it: %s" % page["subhead"], ""]
    out += ["- %s" % b for b in page["bullets"]]
    out += [""] + ["**%s** %s" % (f["q"], f["a"]) for f in page["faq"]] + [""]
    if page["disclaimer"]:
        out += ["Footer: %s" % page["disclaimer"], ""]
    out += ["### The call", "", call["opener"], ""] + ["%d. %s" % (i, q) for i, q in enumerate(call["questions"], 1)]
    out += ["", "### Videos to film", ""] + ["- %s" % t for t in a["content"]]
    out += ["", "Outbound lists of the same seller: %s. Read from a deed: %s" % (
        ", ".join(a["lists"]) or "none", _end("; ".join(a["signals"]))), ""]
    return out


def reference_page(area: str = "your county") -> str:
    """The seller avatars reference page (docs/inbound/seller-avatars.md, which the paid ads playbook links),
    written from the engine with no business profile, so the docs and the code cannot say different things."""
    out = ["# Seller avatars", "",
           "The seven kinds of seller the inbound team builds its ads, pages and calls around, each named by the "
           "house and what the owner is doing with it, never by their money, health, age, marriage or a death. The "
           "engine is `src/inbound/avatars.py`; this page is written from it (`seller_avatars.reference_page()`), "
           "with \"%s\" where the copy names the place. In Slack: \"Penn, show the seller avatars\" "
           "(`seller_avatars`)." % area, "",
           "## The usual eleven, merged to seven", "",
           "Ads may never name a death, a divorce, money trouble or age, so the seller types that differ only in "
           "that word run as one avatar. Anything about a death (a probate, an estate, \"that was my mom's, she "
           "passed away\") is the inherited avatar, and a lead who writes it is opened as an inherited house "
           "whatever ad it came from.", "", "| Usual seller type | Avatar |", "|---|---|"]
    out += ["| %s | %s |" % (usual, ("%s (`%s`)" % (avatars.name_of(aid), aid)) if aid != avatars.DROPPED
                             else "left out on purpose") for usual, aid in avatars.USUAL_11]
    out += ["", "Expired listings and houses for sale by their owner are %s." % avatars.DROPPED_WHY]
    out += ["", "## Launch order", "",
            "By default: %s. Once `seller_seed` has read who sold to investors in the county, the avatars are ranked "
            "by their share of those sales instead." % ", ".join(avatars.name_of(a) for a in avatars.ORDER), "",
            "## How one avatar runs", "",
            "- **Google:** its own ad group, whose final URL carries `?a=<id>` so the page says what the ad said; its "
            "exact seeds go in exact match only. The inherited, co-owned and date groups sit in a second campaign "
            "that takes no audience lists, because Google treats searches about a death, a divorce or debt as "
            "sensitive.",
            "- **Meta:** one micro setup (one ad set at $50 a day, one ad), its callout as the first line and in the "
            "first five seconds of the video, the base angle after it, and one visual changed. A callout a person "
            "reads first never runs unread.",
            "- **The page:** the avatar's variant of the landing page, opening with what its ads say first.",
            "- **The call:** the lead manager's opener and questions, about the house and the plan, never a "
            "circumstance the seller did not raise.", ""]
    for aid in avatars.ORDER:
        out += full_card(aid, area, {})
    return "\n".join(out).rstrip() + "\n"


def run(task: dict) -> dict:
    inputs = store.payload_of(task).get("inputs") or {}
    folder = _folder(task)
    p = _profile()
    market = str(inputs.get("market") or "").strip()
    area = market or copybank.area_of(p) or "your area"
    asked = str(inputs.get("avatar") or "").strip()
    pick = ""
    if asked:
        key = asked.lower()
        pick = key if key in avatars.AVATARS else avatars.match_angle(asked)
        if not pick and avatars.dropped(asked):
            return {"ok": False, "run_dir": str(folder),
                    "problem": "expired listings and houses for sale by their owner are %s" % avatars.DROPPED_WHY}
        if not pick:
            return {"ok": False, "run_dir": str(folder),
                    "problem": "'%s' is not one of the seven avatars (%s)" % (
                        asked, ", ".join(avatars.names()[a] for a in avatars.ORDER))}
    sz = sizing(market)
    order = avatars.ranked(sz)
    shares = (sz or {}).get("shares") or {}
    lines = [card_line(i, aid, area, p, shares.get(aid)) for i, aid in enumerate(order, start=1)]
    full = pick or order[0]
    basis = avatars.rank_basis(sz)
    md = ["# Seller avatars for %s" % area, "", "Launch order: %s." % basis, ""]
    md += ["%d. %s%s: %s" % (c["rank"], c["name"], (" (%.0f%%)" % (100 * float(c["share"]))) if isinstance(
        c["share"], (int, float)) and not isinstance(c["share"], bool) else "", c["hook"]) for c in lines] + [""]
    for aid in order:
        md += full_card(aid, area, p)
    files = folder / "files"
    (files / "seller_avatars.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    with (files / "seller_avatars.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=CSV_COLS, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        for c in lines:
            w.writerow(dict(c, share="" if c["share"] is None else c["share"]))
    return {"ok": True, "run_dir": str(folder), "area": area, "market": market, "ranked": order, "ranked_from": basis,
            "sized": bool(sz), "cards": lines, "full": full, "full_card": full_card(full, area, p),
            "files": ["seller_avatars.md", "seller_avatars.csv"], "example": profile_mod.is_example(p) if p else False}


def render(task: dict, r: dict) -> str:
    if not r.get("ok"):
        return "Seller avatars: %s." % (r.get("problem") or "nothing to show")
    basis = r.get("ranked_from") or ""
    if not r.get("sized"):
        basis += "; ask Penn for a seller seed to rank them from the market's own sales"
    lines = ["The seven seller avatars for %s, %s." % (r.get("area") or "your area", basis)]
    for c in r.get("cards") or []:
        share = c.get("share")
        pct = (" (%.0f%%)" % (100 * float(share))) if isinstance(share, (int, float)) and not isinstance(share, bool) else ""
        lines.append("%d. %s%s: Meta \"%s\" (film %s%s). Google: %s, e.g. %s." % (
            c["rank"], c["name"], pct, c["hook"], c["visual"], "; a person reads it first" if c["review"] else "",
            c["google_group"], ", ".join(c["keywords"][:2])))
    full = r.get("full") or ""
    if full:
        a = avatars.get(full)
        m = avatars.meta_copy(full, r.get("area") or "your area")
        card = next((c for c in r.get("cards") or [] if c.get("avatar") == full), {})
        call = avatars.call_opener(full)
        lines.append("%s in full: %s Wants: %s Worries about: %s" % (a["name"], a["who"], a["wants"], a["worries"]))
        lines.append("Primary text: %s" % m["primary"][0])
        lines.append("Page (?%s): %s Call: %s Then ask: %s" % (avatars.url_param(full), _end(card.get("page_headline", "")),
                                                              call["opener"], " ".join(call["questions"])))
        lines.append("Videos: %s" % _end("; ".join(a["content"])))
    if r.get("example"):
        lines.append("The place comes from the invented example business; set up the real profile for real copy.")
    links = [(n, slack.file_url(task["id"], n)) for n in r.get("files") or []]
    shown = [("%s: %s" % (n, u)) if u else n for n, u in links]
    if shown:
        lines.append("Files: " + "; ".join(shown))
    return "\n".join(lines)
