"""ad_copy: ad copy for one channel and angle, every line checked before it is shown (Penn's workflow,
team/roster.yaml).

Google: a responsive search ad (up to 15 headlines of 30 characters, 4 descriptions of 90). Meta: primary
texts, headlines and a description for one angle, in the Housing category's rules. A model drafts new lines
when one is set up (inbound/drafts.py, the registry's inbound_drafts job); every line, the model's and the
bank's, then goes through the same checks: Google's editorial limits (adsexport.check_rsa) and the seller copy
rules (compliance.check for google_ad, meta_ad or meta_headline). A line that breaks a rule is left out and
listed with why. The copy bank (inbound/copybank.py) fills the set to Google's minimums, so the answer works
with no model at all. An angle that names a seller avatar (inherited or probate, a rental, an empty house,
needs work, moving, co-owned, a date; inbound/avatars.py) answers with that avatar's lines: on Google its ad
group, its seeds and the ?a=<avatar> its final URL carries; on Meta its callout, two primary texts, headlines
and the one visual to film. An angle about an expired listing or a house for sale by its owner is answered
with why that seller is left out (avatars.DROPPED_WHY), never with another group's copy.

The model's spend is booked to the task (the brain's day cap) and to the inbound team's own day cap
(inbound/spendcap.py). Nothing is written to an ad account.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from .. import config, slack, store

SRC = Path(__file__).resolve().parents[2]
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from inbound import adsexport, avatars, compliance, copybank, drafts, history, spendcap, textrules  # noqa: E402
from inbound import profile as profile_mod  # noqa: E402

NAME = "ad_copy"
PROFILE = None
MAX_DRAFT_USD = 0.05        # what one draft may cost before it is asked for

GOOGLE_SYSTEM = """You write Google responsive search ads for a local company that buys houses for cash.
Return JSON: {"headlines": [up to 15 strings], "descriptions": [up to 4 strings]}.
Headlines: 30 characters or fewer, Title Case, no exclamation mark, no phone number, no prices.
Descriptions: 90 characters or fewer, plain sentences.
Echo what the searcher typed in neutral words; never say the reader is in a hard situation.
Never use a competitor's name or a trademark such as We Buy Ugly Houses."""
META_SYSTEM = """You write Facebook and Instagram ads for a local company that buys houses for cash. The ads run in
the Housing special ad category, so they talk about the house and the offer, never about the person.
Return JSON: {"primary_texts": [3 strings], "headlines": [3 strings], "description": "one short line"}.
Primary texts: two to four short sentences; the first sentence is the hook and stays under 125 characters.
Headlines: 40 characters or fewer.
Never write you or your next to money, debt, health, age, family or a hard time; never "Inherited a house?",
"Facing foreclosure?", "Behind on payments?" or anything like them."""


def _profile() -> dict:
    return PROFILE if PROFILE is not None else profile_mod.load()


def _folder(task: dict) -> Path:
    d = config.RUNS_DIR / ("%s-%d" % (NAME, int(task["id"])))
    (d / "files").mkdir(parents=True, exist_ok=True)
    return d


def google_line_problems(line: str, kind: str) -> list[str]:
    """Why one Google line cannot ship (empty when it can): the RSA rules for that line and the seller rules."""
    probe_h = ["Local Home Buyer", "Pick Your Closing Date", "Sell Your House As-Is"]
    probe_d = ["Sell your house as-is with no repairs.", "A local buyer you can meet in person."]
    if kind == "headline":
        hs, ds = [line] + [h for h in probe_h if h.lower() != line.lower()][:2], probe_d
    else:
        hs, ds = probe_h, [line, probe_d[0]]
    quoted = "'%s'" % line
    out = [p for p in adsexport.check_rsa(hs, ds) if quoted in p]
    out += [str(f) for f in compliance.blocking(compliance.check(line, "google_ad"))]
    return list(dict.fromkeys(out))


def meta_line_problems(line: str, kind: str) -> list[str]:
    out = [str(f) for f in compliance.blocking(copybank.meta_findings(line, "headline" if kind != "primary" else "primary"))]
    if kind == "headline" and textrules.length(line) > copybank.META_HEADLINE_MAX:
        out.append("headline over %d characters" % copybank.META_HEADLINE_MAX)
    return out


def _clean(lines) -> list[str]:
    out = []
    for x in lines or []:
        t = textrules.clean(str(x or "")).strip().strip('"')
        if t and t not in out:
            out.append(t)
    return out


def _model(task: dict, system: str, user: str) -> tuple[dict | None, str]:
    """A structured draft, or (None, why not). Its cost is booked both ways."""
    if not drafts.enabled():
        return None, "drafting is off or no model key is set, so the lines are the copy bank's"
    if not spendcap.may_spend(MAX_DRAFT_USD):
        return None, "the inbound team's money for today is spent, so the lines are the copy bank's"
    parsed, usd = drafts.draft_json(system, user)
    if usd:
        store.add_spend(int(task["id"]), usd, "inbound ad copy draft")
        spendcap.book(usd)
    if not isinstance(parsed, dict):
        return None, "the model's draft could not be read, so the lines are the copy bank's"
    return parsed, ""


def _facts(p: dict) -> str:
    b, area, voice = p.get("business") or {}, p.get("service_area") or {}, p.get("voice") or {}
    return ("Business: %s. Area served: %s. What it is: %s. How it describes itself: %s."
            % (b.get("name", ""), ", ".join((area.get("counties") or []) + (area.get("cities") or [])[:5]),
               b.get("description", ""), voice.get("brand_line", "")))


def _avatar_fields(aid: str) -> dict:
    if not aid:
        return {"avatar": avatars.GENERAL, "avatar_name": "General"}
    a = avatars.get(aid)
    return {"avatar": aid, "avatar_name": a["name"], "url_param": avatars.url_param(aid),
            "sensitive": avatars.sensitive(aid)}


def google_copy(task: dict, p: dict, angle: str) -> dict:
    place, county, state = copybank.place_of(p)
    aid = avatars.match_angle(angle)
    group = avatars.google_group(aid) if aid else copybank.nearest(angle, "google")
    bank = copybank.rsa_for(group, place, county, state)
    rejected, source = [], "copy bank"
    parsed, note = _model(task, GOOGLE_SYSTEM, "Angle: %s\n%s\nPlace to name: %s\nExamples that pass:\n%s" % (
        angle, _facts(p), place or county, json.dumps({"headlines": bank["headlines"][:5], "descriptions": bank["descriptions"][:2]})))
    heads, descs = [], []
    if parsed:
        source = "model, checked, filled from the copy bank"
        for h in _clean(parsed.get("headlines")):
            why = google_line_problems(h, "headline")
            (rejected.append({"line": h, "why": why}) if why else heads.append(h))
        for d in _clean(parsed.get("descriptions")):
            why = google_line_problems(d, "description")
            (rejected.append({"line": d, "why": why}) if why else descs.append(d))
    for h in bank["headlines"]:
        if len(heads) >= 15:
            break
        if h.lower() not in {x.lower() for x in heads}:
            heads.append(h)
    for d in bank["descriptions"]:
        if len(descs) >= 4:
            break
        if d not in descs:
            descs.append(d)
    heads, descs = heads[:15], descs[:4]
    problems = adsexport.check_rsa(heads, descs, bank["path1"], bank["path2"])
    warns = ["'%s': %s" % (x, f.message) for x in heads + descs for f in compliance.check(x, "google_ad")
             if f.severity == compliance.WARN]
    out = {"channel": "google", "group": group, "headlines": heads, "descriptions": descs, "path1": bank["path1"],
           "path2": bank["path2"], "rejected": rejected, "problems": problems, "warnings": warns, "source": source,
           "note": note, **_avatar_fields(aid)}
    if aid:
        g = avatars.get(aid)["google"]
        out.update(seeds={"phrase": list(g["phrase"]), "exact": list(g["exact"])})
    return out


def meta_copy(task: dict, p: dict, angle: str) -> dict:
    area = copybank.area_of(p) or "your area"
    aid = avatars.match_angle(angle)
    if aid:
        mine = avatars.meta_copy(aid, area)
        key = aid
        bank = {"name": mine["name"], "primary": mine["primary"], "headlines": mine["headlines"],
                "description": mine["description"], "cta": mine["cta"]}
        guide = "Seller group: %s. Keep this as the first sentence of every primary text: %s\n" % (mine["name"], mine["hook"])
    else:
        mine, key = {}, copybank.nearest(angle, "meta")
        bank = copybank.meta_angle(key, area)
        guide = ""
    rejected, source = [], "copy bank"
    parsed, note = _model(task, META_SYSTEM, "Angle: %s\n%s%s\nPlace to name: %s\nExamples that pass:\n%s" % (
        angle, guide, _facts(p), area, json.dumps({"primary_texts": bank["primary"][1:], "headlines": bank["headlines"]})))
    prim, heads, desc = [], [], ""
    if parsed:
        source = "model, checked, filled from the copy bank"
        for t in _clean(parsed.get("primary_texts")):
            why = meta_line_problems(t, "primary")
            (rejected.append({"line": t, "why": why}) if why else prim.append(t))
        for h in _clean(parsed.get("headlines")):
            why = meta_line_problems(h, "headline")
            (rejected.append({"line": h, "why": why}) if why else heads.append(h))
        for d in _clean([parsed.get("description")]):
            why = meta_line_problems(d, "headline")
            if why:
                rejected.append({"line": d, "why": why})
            else:
                desc = d
    for t in bank["primary"]:
        if len(prim) < 3 and t not in prim:
            prim.append(t)
    for h in bank["headlines"]:
        if len(heads) < 3 and h not in heads:
            heads.append(h)
    out = {"channel": "meta", "angle_key": key, "angle_name": bank["name"], "primary": prim[:3], "headlines": heads[:3],
           "description": desc or bank["description"], "cta": bank["cta"], "rejected": rejected, "problems": [],
           "warnings": [], "source": source, "note": note, **_avatar_fields(aid)}
    if mine:
        out.update(hook=mine["hook"], visual=mine["visual"], review=mine["review"])
        if mine["review"]:
            out["warnings"] = ["the callout '%s' is read by a person before it runs" % mine["hook"]]
    return out


def as_markdown(c: dict, angle: str) -> str:
    out = ["# Ad copy: %s, %s" % ("Google search" if c["channel"] == "google" else "Meta", angle), "",
           "Source: %s." % c["source"], ""]
    if c.get("avatar") and c["avatar"] != avatars.GENERAL:
        out += ["Seller avatar: %s (%s)." % (c["avatar_name"], c["avatar"]), ""]
    if c["channel"] == "google":
        out += ["Ad group: %s. Display path: /%s/%s." % (c["group"], c["path1"], c["path2"]), ""]
        if c.get("url_param"):
            out += ["Final URL: the page with ?%s, so it says what the ad said.%s" % (
                c["url_param"], " This group takes no audience lists (a sensitive category)." if c.get("sensitive") else ""), ""]
        out += ["## Headlines", ""] + ["- %s (%d)" % (h, textrules.length(h)) for h in c["headlines"]]
        out += ["", "## Descriptions", ""] + ["- %s (%d)" % (d, textrules.length(d)) for d in c["descriptions"]]
        if c.get("seeds"):
            out += ["", "## Keywords (the places are added in the plan)", "",
                    "Phrase and exact: " + ", ".join(c["seeds"]["phrase"]), "", "Exact only: " + ", ".join(c["seeds"]["exact"])]
    else:
        if c.get("hook"):
            out += ["Callout, the first line and the first five seconds: %s" % c["hook"],
                    "The one visual to film: %s." % c.get("visual", ""), ""]
        out += ["Angle: %s. Button: %s. Housing special ad category." % (c["angle_name"], c["cta"]), "", "## Primary texts", ""]
        out += ["- %s" % t for t in c["primary"]]
        out += ["", "## Headlines", ""] + ["- %s (%d)" % (h, textrules.length(h)) for h in c["headlines"]]
        out += ["", "Description: %s" % c["description"]]
    if c.get("warnings"):
        out += ["", "## Lines a person should read", ""] + ["- %s" % w for w in c["warnings"]]
    if c.get("rejected"):
        out += ["", "## Left out", ""] + ["- %s: %s" % (r["line"], "; ".join(r["why"])) for r in c["rejected"]]
    return "\n".join(out) + "\n"


def run(task: dict) -> dict:
    inputs = store.payload_of(task).get("inputs") or {}
    folder = _folder(task)
    base = {"run_dir": str(folder)}
    channel = str(inputs.get("channel") or "").strip().lower()
    channel = "meta" if channel in ("meta", "facebook", "instagram", "fb", "ig") else ("google" if channel.startswith("g") else channel)
    angle = str(inputs.get("angle") or store.payload_of(task).get("details") or "").strip()[:200]
    if channel not in ("google", "meta"):
        return dict(base, ok=False, problem="say google or meta for the channel")
    if not angle:
        return dict(base, ok=False, problem="say the angle in a few words (for example: as-is, no repairs)")
    if avatars.dropped(angle):
        return dict(base, ok=False, problem="expired listings and houses for sale by their owner are %s" % avatars.DROPPED_WHY)
    p = _profile()
    if not (p.get("business") or {}).get("name"):
        return dict(base, ok=False, problem="no inbound business profile is set up yet",
                    missing=[m for m, _ in profile_mod.doctor(p)][:4])
    c = google_copy(task, p, angle) if channel == "google" else meta_copy(task, p, angle)
    files = folder / "files"
    (files / "ad_copy.md").write_text(as_markdown(c, angle), encoding="utf-8")
    (files / "ad_copy.json").write_text(json.dumps(c, indent=1), encoding="utf-8")
    history.add_draft("ad_copy", "%s: %s" % (channel, angle), {k: v for k, v in c.items() if k != "rejected"})
    return dict(base, ok=True, angle=angle, files=["ad_copy.md", "ad_copy.json"], **c)


def render(task: dict, result: dict) -> str:
    if not result.get("ok"):
        miss = result.get("missing") or []
        return "No ad copy yet: %s.%s" % (result.get("problem") or "no reason given",
                                          (" Set up first: %s." % ", ".join(miss)) if miss else "")
    lines = []
    av = result.get("avatar") not in (None, "", avatars.GENERAL)
    if result["channel"] == "google":
        lines.append("Google search ad for \"%s\" (ad group %s%s), %d headlines and %d descriptions, every line within "
                     "Google's limits and the seller rules:" % (
                         result["angle"], result["group"], (", seller avatar %s, final URL with ?%s" % (
                             result["avatar_name"], result.get("url_param", ""))) if av else "",
                         len(result["headlines"]), len(result["descriptions"])))
        lines += ["  %s (%d)" % (h, textrules.length(h)) for h in result["headlines"][:8]]
        if len(result["headlines"]) > 8:
            lines.append("  and %d more headlines in the file" % (len(result["headlines"]) - 8))
        lines += ["  %s (%d)" % (d, textrules.length(d)) for d in result["descriptions"]]
    else:
        lines.append("Meta ad for \"%s\" (%s: %s), Housing category, button %s:" % (
            result["angle"], "seller avatar" if av else "angle", result["angle_name"], result["cta"]))
        if result.get("hook"):
            lines.append("  Callout (the first line and the first five seconds): %s Film %s." % (
                result["hook"], result.get("visual", "")))
        lines += ["  Text: %s" % t for t in result["primary"][:2]]
        lines += ["  Headline: %s (%d)" % (h, textrules.length(h)) for h in result["headlines"]]
    if result.get("rejected"):
        r = result["rejected"][0]
        lines.append("Left out %d line(s) that broke a rule, for example \"%s\" (%s)." % (
            len(result["rejected"]), r["line"], "; ".join(r["why"])[:120]))
    if result.get("warnings"):
        lines.append("%d line(s) want a person's eye: %s" % (len(result["warnings"]), result["warnings"][0]))
    if result.get("note"):
        lines.append(result["note"][:1].upper() + result["note"][1:] + ".")
    link = slack.file_url(task["id"], "ad_copy.md")
    lines.append("File: ad_copy.md%s" % ((": " + link) if link else ""))
    return "\n".join(lines)
