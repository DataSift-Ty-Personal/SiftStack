"""schema_markup: structured data (JSON-LD) for the website, ready to paste, plus what is wrong with what the
site carries now (Scout's workflow, team/roster.yaml).

Built from the inbound profile with inbound/schema_ld.py: the business as a LocalBusiness (a service area
business shows its city and the places it serves, never a street; no review stars on its own markup,
which Google ignores and reads as spam), a Service node for the main service, and an FAQ block. Google
stopped showing FAQ rich results for most sites in 2023 and ended them in 2026, but the markup still
states the answers plainly for search engines and the AI answers that read pages. The FAQ answers are a
starting point built only from what the profile says: edit them to match how the business really works
before they go on the site.

Then the home page is read and its own structured data checked: a missing business node, a phone that is
not the business phone, review stars on its own markup, a street on a service area business, a URL that is
not absolute. Free; it writes nothing anywhere.
"""
from __future__ import annotations

from ..autopilot import inbound_seo as seo
from inbound import compliance, schema_ld  # noqa: E402  (src/ is on the path; inbound_seo makes sure)

NAME = "schema_markup"


def faq_pairs(p: dict) -> list[tuple[str, str]]:
    """Starter questions and answers that claim nothing the profile does not say."""
    area = seo.area_phrase(p)
    cities = [str(c) for c in ((p or {}).get("service_area") or {}).get("cities") or [] if c][:5]
    where = "We buy houses across %s%s." % (area, (", including %s" % ", ".join(cities)) if cities else "")
    return [
        ("Which areas do you buy houses in?", where),
        ("Do I need to make repairs before you buy my house?",
         "No. We buy houses as they are, so you do not need to repair, clean or stage anything first."),
        ("How do you decide what to offer?",
         "We look at what similar homes nearby sold for, what the repairs would cost, and our costs to buy and resell, "
         "and we walk you through the numbers."),
        ("Who handles the closing?",
         "A local title company or your attorney handles the paperwork and the deed, and you choose the closing date."),
        ("Is selling to a cash buyer right for every house?",
         "No. If a house is in good shape and you have time, listing with an agent may bring more. We are glad to walk "
         "through both paths with you."),
    ]


def run(task: dict) -> dict:
    folder = seo.run_folder(NAME, task)
    files = folder / "files"
    base = {"run_dir": str(folder)}
    p = seo.load_profile()
    gap = seo.profile_gap(p)
    if gap:
        return dict(base, ok=False, problem=gap)
    b = p.get("business") or {}
    site = str(b.get("site") or "").rstrip("/")
    biz = schema_ld.business(p)
    nodes = [biz]
    service_name = str(b.get("service_name") or "Cash offer for your house")
    if site:
        nodes.append(schema_ld.service(p, service_name, b.get("description") or
                                       "A cash offer for your house, bought as-is, with the closing date you choose.", site + "/"))
    pairs = faq_pairs(p)
    nodes.append(schema_ld.faq(pairs))
    own = schema_ld.check([biz], p)
    copy = []
    for q, a in pairs:
        for x in compliance.check(a, "landing_page"):
            if x.rule not in ("PAGE-EHO",):
                copy.append("'%s': %s" % (q, x))
    snippet = "\n\n".join(schema_ld.script_tag(n) for n in nodes)
    (files / "schema_snippet.html").write_text(snippet + "\n", encoding="utf-8")
    seo.write_json(files / "schema.json", nodes)
    lines = ["Built: LocalBusiness for %s (%s)%s, and an FAQ block with %d questions. Paste schema_snippet.html into the "
             "site's <head>, then test the page in Google's Rich Results Test." % (
                 b.get("name"), "service area business: city and areas served, no street"
                 if b.get("service_area_business", True) else "storefront: full address and map point",
                 ", a Service node for '%s'" % service_name if site else "", len(pairs)),
             "The FAQ answers are a starting point from the profile alone: edit them to match how the business works "
             "before they go live."]
    lines += ["Built markup: %s" % x for x in own]
    lines += ["FAQ copy: %s" % x for x in copy[:3]]
    now = {}
    if site:
        now = seo.home_schema(site + "/", p, seo.http())
        if not now.get("ok"):
            lines.append("The site's own markup could not be read (%s)." % now.get("reason"))
        elif not now.get("types"):
            lines.append("The home page carries no structured data now.")
        else:
            lines.append("The home page carries %s markup now%s." % (", ".join(sorted(set(now["types"]))),
                                                                     "" if now["problems"] else ", and it checks clean"))
            lines += ["On the site now: %s" % x for x in now["problems"][:5]]
    else:
        lines.append("business.site has not been set up in the inbound profile, so the site's own markup was not read and "
                     "no Service node was built.")
    head = "Structured data for %s: %d block%s ready to paste." % (b.get("name"), len(nodes), "" if len(nodes) == 1 else "s")
    return dict(base, ok=True, head=head, lines=lines, files=["schema_snippet.html", "schema.json"],
                site_problems=(now or {}).get("problems") or [], built_problems=own)


def render(task: dict, result: dict) -> str:
    return seo.render_result(task, result, "The structured data")
