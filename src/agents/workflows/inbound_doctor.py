"""inbound_doctor: what the inbound team can and cannot do on this install right now (Nova's workflow).

  * the business profile, where it was read from, and every piece it is missing in the order to fix them
    (inbound.profile.doctor);
  * every connection the team uses (DataSift, the inbound hook's secrets, Meta, SerpApi, the Google sign-in
    for the Business Profile, Search Console and Google Ads, the Google Ads developer token, PageSpeed, the
    drafting model) and what each missing one blocks;
  * the switches: the box's mode (which decides whether an inbound lead is written to the account), the
    stages a free box lets act, drafting on or off, and the team's own day caps with what is used today;
  * the tracking numbers the profile maps, and the lead manager the playbook names;
  * the team's stages in the playbook and their modes;
  * when DataSift is connected, whether the account holds the list, the tags and the fields the intake
    writes (read only; a missing one is created once by a person);
  * how outcomes reach the ad platforms: Google conversions through the Data Manager API (the sign-in's
    datamanager scope, the API enabled in the Cloud project, the last refusal Penn's upload kept), the
    real-time path (the quarter-hourly stage needs nothing; the optional DataSift sequence's test delivery
    and the steps to add it), and whether a conversion goes up on its own or waits for a person;
  * the audience rules the platforms set for a home buyer's ads (Housing on Meta, first-party lists only on
    Google).

Read only and free.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from .. import config

CRM = None              # the selftest injects a fake; otherwise the budgeted Open API key client
NAME = "inbound_doctor"
TEAM = ("inbound", "ads", "seo", "content")


def _env(name: str) -> str:
    return (os.environ.get(name) or "").strip()


def profile_source() -> str:
    from inbound import profile as p
    if _env("INBOUND_PROFILE_JSON"):
        return "INBOUND_PROFILE_JSON"
    if _env("INBOUND_PROFILE") and Path(_env("INBOUND_PROFILE")).exists():
        return "the file INBOUND_PROFILE names"
    if p.DEFAULT_FILE.exists():
        return "config/inbound_profile.json"
    if p.volume_file().exists():
        return "the brain's volume (inbound/profile.json)"
    return ""


def connections(prof: dict) -> list[dict]:
    from inbound import googleapi, gsc
    g = googleapi.Google()
    datasift = bool(_env("REISIFT_API_KEY"))     # an install reaches DataSift on its Open API key, never a login
    return [
        {"name": "DataSift Open API key (REISIFT_API_KEY)", "ok": datasift,
         "blocks": "writing an inbound lead to the account, the leads' stages in the report, the clock's call log"},
        {"name": "Inbound hook secret (INBOUND_HOOK_SECRET)", "ok": bool(_env("INBOUND_HOOK_SECRET")),
         "blocks": "the lead intake address: without it /hooks/inbound answers 404 to every form"},
        {"name": "Meta app secret (META_APP_SECRET)", "ok": bool(_env("META_APP_SECRET")),
         "blocks": "the hook's check of Meta's signature on lead ad deliveries (the secret address is then the only lock)"},
        {"name": "Meta access token (META_ACCESS_TOKEN)", "ok": bool(_env("META_ACCESS_TOKEN")),
         "blocks": "the answers on a Meta lead form (a delivery is only an id without it), Meta reporting"},
        {"name": "Google lead form key (INBOUND_GOOGLE_FORM_KEY, optional)", "ok": bool(_env("INBOUND_GOOGLE_FORM_KEY")),
         "blocks": "the hook's check of the key a Google Ads lead form sends"},
        {"name": "SerpApi (SERPAPI_KEY)", "ok": bool(_env("SERPAPI_KEY")),
         "blocks": "the rank grid, the public review watch, the citation audit"},
        {"name": "Google sign-in (INBOUND_GOOGLE_CLIENT_ID, _SECRET, _REFRESH_TOKEN)", "ok": g.ready(),
         "blocks": "Business Profile reviews and posts, Search Console, Google Ads%s" % (
             (" (missing %s)" % ", ".join(g.missing())) if not g.ready() else "")},
        {"name": "Google Ads developer token (GOOGLE_ADS_DEVELOPER_TOKEN)", "ok": bool(_env("GOOGLE_ADS_DEVELOPER_TOKEN")),
         "blocks": "Google Ads reporting and search terms (conversions go up through the Data Manager API, which "
                   "needs no developer token)"},
        {"name": "Search Console property (INBOUND_GSC_SITE or business.gsc_site)", "ok": bool(gsc.site_of(prof or {})),
         "blocks": "what people searched before they reached the site"},
        {"name": "PageSpeed key (PAGESPEED_API_KEY, optional)", "ok": bool(_env("PAGESPEED_API_KEY")),
         "blocks": "a higher PageSpeed quota (it works without one at a low rate)"},
        {"name": "Drafting model (ANTHROPIC_API_KEY)", "ok": bool(_env("ANTHROPIC_API_KEY")),
         "blocks": "drafted copy; templates stand in without it"},
    ]


def switches(prof: dict, pol) -> list[dict]:
    from inbound import intake, spendcap
    try:
        searches = "%s a day, %d used today" % (_env("INBOUND_SERPAPI_DAILY") or "400", spendcap.searches_today())
        dollars = "$%s a day, $%.2f used today" % (_env("INBOUND_DAILY_USD") or "10", spendcap.usd_today())
    except Exception as exc:  # noqa: BLE001  (an unreadable inbound store: said, never fatal)
        searches = dollars = "unreadable (%s)" % str(exc)[:60]
    uid, name = intake.lead_manager(pol)
    nums = intake.numbers(prof)
    return [
        {"name": "AGENTS_MODE", "value": config.MODE,
         "means": "an inbound lead is written to DataSift" if config.live() else
         "an inbound lead is announced and kept in the inbound log; nothing is written to DataSift"},
        {"name": "AGENTS_LIVE_STAGES", "value": ", ".join(sorted(config.LIVE_STAGES)) or "none",
         "means": "stages a free box lets act whatever they spend"},
        {"name": "INBOUND_DRAFTS", "value": _env("INBOUND_DRAFTS") or "on", "means": "model drafting; off means templates only"},
        {"name": "INBOUND_SERPAPI_DAILY", "value": searches, "means": "SerpApi searches across the inbound team"},
        {"name": "INBOUND_DAILY_USD", "value": dollars, "means": "the inbound team's own vendor and model dollars"},
        {"name": "INBOUND_PAGESPEED", "value": _env("INBOUND_PAGESPEED") or "on", "means": "PageSpeed on a landing page check"},
        {"name": "INBOUND_GOOGLE_UPLOAD", "value": _env("INBOUND_GOOGLE_UPLOAD") or "data_manager",
         "means": "how Google conversions go up: data_manager, or ads_api only for an account Google allowlisted"},
        {"name": "Tracking numbers in the profile", "value": "%d mapped" % len(nums),
         "means": "a tracked call is credited to the channel its number was given to"},
        {"name": "Lead manager in the playbook", "value": name or (uid[:8] if uid else "not named"),
         "means": "who an inbound lead is assigned to, from lead_manager_id on a lead stage"},
    ]


def stages(pol) -> list[dict]:
    out = []
    for sid, st in sorted((getattr(pol, "stages", None) or {}).items()):
        if getattr(st, "owner", "") in TEAM:
            out.append({"id": sid, "kind": st.kind, "owner": st.owner, "mode": st.mode})
    return out


DM_ERROR_KEY = "inbound:dm:last_error"                     # Penn's upload keeps the last Data Manager refusal here
WEBHOOK_TEST_KEY = "datasift:webhook_test:inbound-conversion"   # the brain keeps DataSift's test delivery here
DM_SCOPE_SINCE = "2026-12-07"                               # sign-ins made before this lack the datamanager scope


def _dm_error() -> str:
    """The last Data Manager refusal the upload kept (a sentence, a JSON object or nothing), in words."""
    try:
        from inbound import history
        raw = history.kv_get(DM_ERROR_KEY)
    except Exception:  # noqa: BLE001  (an unreadable inbound store: nothing to show)
        return ""
    if not raw:
        return ""
    try:
        v = json.loads(raw)
    except (TypeError, ValueError):
        v = raw
    if isinstance(v, dict):
        what = v.get("error") or v.get("message") or v.get("reason") or json.dumps(v)[:200]
        when = v.get("at") or v.get("when") or ""
        return ("%s (%s)" % (str(what)[:220], str(when)[:25])) if when else str(what)[:240]
    return str(v)[:240]


SECRET_STAND_IN = "<AGENTS_WEBHOOK_SECRET>"
# Steps that repeat a line the doctor says on its own (the quarter-hourly path, when a conversion goes alone).
ALREADY_SAID = ("this is optional", "a conversion goes up on its own")


def _setup_steps() -> list[str]:
    """Penn's steps for the optional DataSift sequence that posts a status change the moment it happens, with
    the hook's secret left out: the webhook address carries it, and the doctor's answer can land in a shared
    channel, so the steps show a stand-in and the owner takes the real address privately."""
    try:
        from .ad_conversion_now import conversion_setup_steps
    except Exception:  # noqa: BLE001  (not built on this box yet: no steps to show)
        return []
    try:
        got = conversion_setup_steps(config.PUBLIC_URL, "")
    except TypeError:
        try:
            got = conversion_setup_steps()
        except Exception:  # noqa: BLE001
            return []
    except Exception:  # noqa: BLE001
        return []
    steps = [got] if isinstance(got, str) else list(got or [])
    secret = str(getattr(config, "WEBHOOK_SECRET", "") or _env("AGENTS_WEBHOOK_SECRET"))
    out = []
    for x in steps:
        s = str(x).strip()
        if secret and len(secret) >= 8:
            s = s.replace(secret, SECRET_STAND_IN)
        if s and not s.lower().startswith(ALREADY_SAID):
            out.append(s)
    return out[:8]


def conversion_lines(pol) -> list[str]:
    """How appointments, contracts and closings reach Google and Meta, and what each path still needs."""
    from .. import store
    out = []
    mode = (_env("INBOUND_GOOGLE_UPLOAD") or "data_manager").lower()
    if mode == "ads_api":
        out.append("Google conversions go up through the Google Ads API (INBOUND_GOOGLE_UPLOAD ads_api), which works "
                   "only for an account Google has allowlisted; data_manager is the default for everyone else")
    else:
        out.append("Google conversions go up through Google's Data Manager API: the Google sign-in needs the "
                   "datamanager scope (a sign-in made before %s lacks it: re-run deploy/inbound_google_connect.py) "
                   "and the Cloud project needs the Data Manager API enabled" % DM_SCOPE_SINCE)
    err = _dm_error()
    if err:
        out.append("The last Data Manager refusal: %s" % err.rstrip("."))
    out.append("Real time: the quarter-hourly stage reads status changes from the brain's copy of the account log "
               "and needs nothing set up in DataSift")
    try:
        seen = store.kv_get(WEBHOOK_TEST_KEY)
    except Exception:  # noqa: BLE001
        seen = ""
    if seen:
        out.append("The optional DataSift sequence is connected: its test delivery arrived %s" % seen)
    else:
        steps = _setup_steps()
        text = "The optional DataSift sequence (a status change posted the moment it happens) has sent no test yet"
        if steps:
            text += "; to add it: %s" % "; ".join("%d) %s" % (i, s.rstrip(".")) for i, s in enumerate(steps, 1))
            if any(SECRET_STAND_IN in s for s in steps):
                text += " (%s stands in for the hook's secret, which is never shown in a channel)" % SECRET_STAND_IN
        out.append(text)
    st = (getattr(pol, "stages", None) or {}).get("inbound_ad_conversions") if pol is not None else None
    if st is not None:
        auto = bool(st.get("auto_release", False))
        alone = st.mode == "live" and auto
        out.append("A conversion goes up on its own only when inbound_ad_conversions is live and its auto_release is "
                   "true: it is %s with auto_release %s, so each one %s" % (
                       st.mode, "true" if auto else "false",
                       "goes up as the stage finds it" if alone else "is staged for a person to release"))
    return out


def audience_lines() -> list[str]:
    """The audience rules a home buyer's ads live under (verified 2026-12-07)."""
    return ["Audiences: a Meta customer list must show is_eligible_for_sac_campaigns before a Housing ad set uses it; "
            "lookalikes do not exist in the Housing category; Google takes only first-party lists (your own leads "
            "and sellers), never a skip-traced list"]


def account(crm) -> dict:
    """What the account holds of the setup the intake writes. None for a piece that could not be read."""
    from inbound import intake
    out: dict = {"list": None, "tags": {}, "fields": {}, "problem": ""}
    if crm is None:
        out["problem"] = "DataSift is not connected on this box, so the account setup was not checked"
        return out
    try:
        out["list"] = bool(crm.list_uuid(intake.LIST))
        out["tags"] = {intake.TAG: bool(crm.tag_uuid(intake.TAG))}
        labels = list(intake.FIELDS.values()) + list(intake._deal_labels().values())
        out["fields"] = {lab: bool(crm.custom_field_uuid(lab)) for lab in labels}
    except Exception as exc:  # noqa: BLE001
        out["problem"] = "could not read the account's lists, tags or fields (%s)" % str(exc)[:100]
    return out


def run(task: dict) -> dict:
    from inbound import profile as prof_mod
    from ..autopilot import inbound_nova as nova
    prof = prof_mod.load()
    pol = nova.policy_or_none()
    name = (prof.get("business") or {}).get("name") or ""
    missing = prof_mod.doctor(prof) if prof else [("business.name", "everything: no profile is set up")]
    return {"ok": True, "profile": name, "profile_source": profile_source(), "example": bool(prof) and prof_mod.is_example(prof),
            "missing": [list(x) for x in missing], "connections": connections(prof), "switches": switches(prof, pol),
            "stages": stages(pol), "account": account(nova.crm_or_none(CRM)), "conversions": conversion_lines(pol),
            "audiences": audience_lines()}


def render(task: dict, r: dict) -> str:
    lines = []
    if r.get("profile"):
        lines.append("Inbound doctor. Profile: %s, read from %s%s." % (
            r["profile"], r.get("profile_source") or "an unknown place",
            " (the invented example: nothing live may run on it)" if r.get("example") else ""))
    else:
        lines.append("Inbound doctor. No business profile is set up: put it in INBOUND_PROFILE_JSON on the box, or "
                     "config/inbound_profile.json on a workstation (team/inbound_profile.example.json shows every key).")
    miss = r.get("missing") or []
    if miss:
        lines.append("To fix, in order: %s." % "; ".join("%d) %s, which blocks %s" % (i, m[0], m[1])
                                                          for i, m in enumerate(miss[:6], 1)))
        if len(miss) > 6:
            lines.append("and %d more in the profile." % (len(miss) - 6))
    ready = [c["name"] for c in r.get("connections") or [] if c["ok"]]
    gone = [c for c in r.get("connections") or [] if not c["ok"]]
    if ready:
        lines.append("Ready: %s." % "; ".join(ready))
    for c in gone:
        lines.append("Not set: %s, which blocks %s." % (c["name"], c["blocks"]))
    lines.append("Switches: %s." % "; ".join("%s %s (%s)" % (s["name"], s["value"], s["means"])
                                            for s in r.get("switches") or []))
    st = r.get("stages") or []
    lines.append(("The team's stages: %s." % ", ".join("%s %s" % (x["id"], x["mode"]) for x in st)) if st else
                 "No inbound stage is in the playbook yet.")
    a = r.get("account") or {}
    if a.get("problem"):
        lines.append("DataSift setup: %s." % a["problem"])
    else:
        need = ([] if a.get("list") else ["the list Inbound"]) + \
               ["the tag %s" % t for t, ok in (a.get("tags") or {}).items() if not ok] + \
               ["the text field %s" % f for f, ok in (a.get("fields") or {}).items() if not ok]
        lines.append(("DataSift setup: these do not exist in the account yet: %s. On a workstation, python "
                      "src/inbound_team.py setup --commit makes them (and the channel tags) on your own key, and "
                      "changes nothing that is there." % "; ".join(need)) if need else
                     "DataSift setup: the list, the tag and every field the intake writes are there.")
    for x in list(r.get("conversions") or []) + list(r.get("audiences") or []):
        lines.append("%s." % str(x).rstrip("."))
    return "\n".join(lines)
