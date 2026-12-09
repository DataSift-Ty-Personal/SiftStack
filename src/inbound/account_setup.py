"""The DataSift setup the inbound intake writes to, made once on the account's own Open API key.

    python src/inbound_team.py setup            what is there and what is missing (reads only)
    python src/inbound_team.py setup --commit   make what is missing, then read it all back

Every inbound lead lands on the list Inbound with the tag Inbound and one channel tag ("Inbound -
Google Ads", "Inbound - GBP Call", ...), and the intake writes nine text fields (Lead Source, Lead
Channel, ...) plus the two deal source fields the scoreboard reads. The review asks look for the tag
Text Consent, and the case studies for Story Permission. A missing piece never stops a lead (the lead's
reply and the doctor name it); this only makes the setup whole, so a person can build presets on it.

Nothing that exists is changed: a field of another type is reported, never converted, and a title is
matched without regard to case, as DataSift matches it. Lists and tags are made on the published routes
(POST /api/internal/list/ and /api/internal/tag/). The fields and their group go through the route the
DataSift app itself uses, which the published reference lists for reading only, so a refusal there is
said with the app's own steps (Settings, Custom Fields) rather than retried.

The client is anything with call(path, method="GET", body=None): the brain's budgeted CRM, or a fake in
the tests. Nothing here imports the brain, so it stays a plain part of the engine.
"""
from __future__ import annotations

import os

from . import intake

FIELD_GROUP = "Inbound Leads"         # the nine attribution fields
DEAL_GROUP = "Deal Source"            # the deal source fields (the same group the closing stage's setup uses)
FIELD_TYPE = "text"
TEXT_CONSENT_TAG = "Text Consent"     # inbound_review_asks: written permission to text the review link
STORY_TAG_DEFAULT = "Story Permission"

R_LISTS = "/api/internal/list/?offset=0&limit=1000"
R_TAGS = "/api/internal/tag/?offset=0&limit=10000&ordering=title"
R_FIELDS = "/api/internal/custom-fields/?limit=999"
R_GROUPS = "/api/internal/custom-fields/group/?limit=999"
R_USER = "/api/internal/user/"
APP_STEPS = ("in the DataSift app, open Settings, then Custom Fields, and add each as a Text field "
             "(any group); then run this again to check")


def _rows(r) -> list:
    if isinstance(r, dict):
        r = r.get("results") if "results" in r else r.get("data")
    return [x for x in (r or []) if isinstance(x, dict)]


def _key(s) -> str:
    return str(s or "").strip().lower()


def story_tag() -> str:
    return (os.environ.get("INBOUND_STORY_CONSENT_TAG") or STORY_TAG_DEFAULT).strip() or STORY_TAG_DEFAULT


def wanted() -> dict:
    """Everything the inbound team writes or looks for, in the order it is made."""
    tags = [intake.TAG] + [intake.tag_for(k) for k in intake.TAG_NAMES] + [TEXT_CONSENT_TAG, story_tag()]
    seen, ordered = set(), []
    for t in tags:
        if _key(t) not in seen:
            seen.add(_key(t))
            ordered.append(t)
    fields = [(label, FIELD_GROUP) for label in intake.FIELDS.values()]
    fields += [(label, DEAL_GROUP) for label in intake._deal_labels().values()]
    return {"list": intake.LIST, "tags": ordered, "fields": fields}


def state(c) -> dict:
    """What the account holds now: four reads, nothing written."""
    want = wanted()
    lists = {_key(r.get("title")): r for r in _rows(c.call(R_LISTS))}
    tags = {}
    for r in _rows(c.call(R_TAGS)):
        tags.setdefault(_key(r.get("title")), r)
    fields = {}
    for r in _rows(c.call(R_FIELDS)):
        fields.setdefault(_key(r.get("label")), r)
    groups = {}
    for g in _rows(c.call(R_GROUPS)):
        groups.setdefault(_key(g.get("label") or g.get("title")), g.get("id"))
    return {
        "list": {"title": want["list"], "uuid": (lists.get(_key(want["list"])) or {}).get("uuid") or ""},
        "tags": [{"title": t, "uuid": (tags.get(_key(t)) or {}).get("uuid") or ""} for t in want["tags"]],
        "fields": [{"label": lab, "group": grp, "uuid": (fields.get(_key(lab)) or {}).get("uuid") or "",
                    "type": (fields.get(_key(lab)) or {}).get("field_type") or ""} for lab, grp in want["fields"]],
        "groups": {grp: groups.get(_key(grp)) for grp in {g for _, g in want["fields"]}},
    }


def missing(st: dict) -> dict:
    return {"list": not st["list"]["uuid"], "tags": [t["title"] for t in st["tags"] if not t["uuid"]],
            "fields": [f["label"] for f in st["fields"] if not f["uuid"]],
            "wrong_type": [(f["label"], f["type"]) for f in st["fields"] if f["uuid"] and f["type"] and f["type"] != FIELD_TYPE]}


def whole(st: dict) -> bool:
    m = missing(st)
    return not (m["list"] or m["tags"] or m["fields"])


def account_of(c) -> str:
    """Who the key writes as, said before anything is written. Empty when the user route does not answer."""
    try:
        u = c.call(R_USER) or {}
    except Exception:  # noqa: BLE001  (a name for the screen only)
        return ""
    if not isinstance(u, dict):
        return ""
    name = " ".join(x for x in (u.get("first_name"), u.get("last_name")) if x).strip()
    return "%s%s" % (name, (" (%s)" % u["email"]) if u.get("email") else "") if (name or u.get("email")) else ""


def _made(r) -> bool:
    return isinstance(r, dict) and bool(r.get("uuid") or r.get("id"))


def run(c, commit: bool = False, say=print) -> int:
    """0 when the setup is whole (or, dry, after saying what would be made); 2 when something is still
    missing after a committed run; 3 when there is no client."""
    if c is None:
        say("No DataSift key: put REISIFT_API_KEY (your Open API key) in .env and run this again.")
        return 3
    who = account_of(c)
    if who:
        say("DataSift account: %s" % who)
    st = state(c)
    m = missing(st)
    total = 1 + len(st["tags"]) + len(st["fields"])
    have = total - (1 if m["list"] else 0) - len(m["tags"]) - len(m["fields"])
    say("Inbound setup: %d of %d pieces are there." % (have, total))
    for label, kind in m["wrong_type"]:
        say("  field %-26s there, but a %s field: the intake writes text, so change it to Text in DataSift "
            "(this command never converts a field)" % (label, kind))
    if not (m["list"] or m["tags"] or m["fields"]):
        say("Nothing to make." + ("" if not m["wrong_type"] else " One field type to check, above."))
        return 0
    if not commit:
        if m["list"]:
            say("  list  %s (to make)" % st["list"]["title"])
        for t in m["tags"]:
            say("  tag   %s (to make)" % t)
        for f in st["fields"]:
            if not f["uuid"]:
                say("  field %s, text, in the group %s (to make)" % (f["label"], f["group"]))
        say("Nothing was written. Add --commit to make these on this account.")
        return 0

    problems = []
    if m["list"]:
        try:
            r = c.call("/api/internal/list/", "POST", {"title": st["list"]["title"]})
            say("  list  %s %s" % (st["list"]["title"], "made" if _made(r) else "sent"))
        except Exception as exc:  # noqa: BLE001
            problems.append("the list %s: %s" % (st["list"]["title"], str(exc)[:120]))
    for t in m["tags"]:
        try:
            r = c.call("/api/internal/tag/", "POST", {"title": t})
            say("  tag   %s %s" % (t, "made" if _made(r) else "sent"))
        except Exception as exc:  # noqa: BLE001
            problems.append("the tag %s: %s" % (t, str(exc)[:120]))
    groups = dict(st["groups"])
    refused = False
    for f in st["fields"]:
        if f["uuid"] or refused:
            continue
        gid = groups.get(f["group"])
        if gid is None:
            try:
                r = c.call("/api/internal/custom-fields/group/", "POST", {"label": f["group"], "entity_type": "property"})
                gid = (r or {}).get("id") if isinstance(r, dict) else None
                if gid is None:
                    gid = state(c)["groups"].get(f["group"])
                groups[f["group"]] = gid
                say("  group %s %s" % (f["group"], "made" if gid is not None else "did not read back"))
            except Exception as exc:  # noqa: BLE001
                problems.append("the field group %s: %s (%s)" % (f["group"], str(exc)[:120], APP_STEPS))
                refused = True
                continue
        if gid is None:
            problems.append("the field group %s did not read back, so %s was not made (%s)" % (f["group"], f["label"], APP_STEPS))
            refused = True
            continue
        try:
            c.call("/api/internal/custom-fields/", "POST", {"label": f["label"], "field_type": FIELD_TYPE,
                                                             "entity_type": "property", "group_id": gid})
            say("  field %s made" % f["label"])
        except Exception as exc:  # noqa: BLE001
            problems.append("the field %s: %s (%s)" % (f["label"], str(exc)[:120], APP_STEPS))
            refused = True

    back = state(c)
    mb = missing(back)
    if whole(back):
        say("Read back: the list, all %d tags and all %d fields are there." % (len(back["tags"]), len(back["fields"])))
        return 0
    for p in problems:
        say("  could not make %s" % p)
    still = (["the list %s" % back["list"]["title"]] if mb["list"] else []) + ["the tag %s" % t for t in mb["tags"]] + \
            ["the field %s" % f for f in mb["fields"]]
    say("Read back: still missing %s." % "; ".join(still))
    if mb["fields"] and not problems:
        say("For the fields: %s." % APP_STEPS)
    return 2
