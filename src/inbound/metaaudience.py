"""Meta custom audiences from a hashed customer list: find, create, add people, replace people, and read whether
a Housing ad set may use the list.

Integration layer, called only by a release a person confirmed (agents/autopilot/inbound_audience.py,
release_meta_audience): nothing here runs on a schedule or from an employee's turn. Every call goes through
inbound.meta's Graph client (CLIENT here, then meta.CLIENT, then a Graph built from META_ACCESS_TOKEN), so the
selftest's fake stands in for all of it.

The Housing special ad category (US) does not allow lookalike audiences ("unavailable for housing,
employment, and financial products and services ads", Meta's developer page for special ad categories,
verified 2026-12-07). There is deliberately no lookalike function in this module, and a test asserts it. A
custom audience made from a customer list may be INCLUDED in a Housing ad set, or offered as an audience
suggestion with Advantage+ audience; Meta does not say whether the second is allowed in Housing, so the
words returned always say to confirm it in Ads Manager.

Request shapes, read from Meta's Marketing API reference on 2026-12-07:
  create      POST act_<id>/customaudiences   name, subtype CUSTOM, description, customer_file_source
              (USER_PROVIDED_ONLY, PARTNER_PROVIDED_ONLY or BOTH_USER_AND_PARTNER_PROVIDED)
  add         POST <audience>/users           payload {schema, data, is_raw}, session {session_id, batch_seq,
              last_batch_flag, estimated_num_total}; at most 10,000 people a request; batch_seq starts at 1;
              a session not closed with last_batch_flag ends 90 minutes after its first batch
  replace     POST <audience>/usersreplace    the same parameters; only while the audience's operation_status is
              200 (Normal), one replace at a time, no /users writes during it, first batch_seq 1; it does not
              reset the ad sets' learning phase
  state       GET <audience>?fields=approximate_count_lower_bound,approximate_count_upper_bound,
              operation_status,delivery_status
  eligibility GET <audience>?fields=is_eligible_for_sac_campaigns with ad_account_id, special_ad_categories
              and special_ad_category_countries. UNVERIFIED in its exact spelling: the reference's own example is
              malformed (it puts an act_ prefix on the audience id and spells the country parameter in the
              singular once). Lists go as JSON arrays, the Graph API's convention; a refused read is reported as
              "unknown", never as eligible.
  is_raw      sent as true: the reference describes it for a schema of single keys (the multi-key list here),
              and the values are still SHA-256 hashed before they leave the box. UNVERIFIED against a live call.
  find        GET act_<id>/customaudiences?fields=id,name,subtype: the documented edge; matching by name is done
              here, so a second audience with the same name is never made.
"""
from __future__ import annotations

import secrets

CLIENT = None                 # a fake or a configured Graph client; None uses inbound.meta.client()
NEW_SESSION = None            # tests set a function returning a fixed session id
SOURCES = ("USER_PROVIDED_ONLY", "PARTNER_PROVIDED_ONLY", "BOTH_USER_AND_PARTNER_PROVIDED")
MAX_BATCH = 10000
STATE_FIELDS = "id,name,subtype,approximate_count_lower_bound,approximate_count_upper_bound,operation_status,delivery_status"
OPERATION_NORMAL = 200
OPERATION_WORDS = {
    200: "normal", 410: "no upload yet", 411: "the match rate is low", 412: "too many entries were invalid",
    414: "a replace is still running", 415: "the last replace failed", 441: "still being filled",
    450: "out of date", 471: "flagged for review by Meta", 500: "needs action in Ads Manager",
}
DELIVERY_WORDS = {200: "ready to deliver", 300: "too small to deliver yet"}


class AudienceError(RuntimeError):
    """A step Meta refused or that may not run now, in plain words."""


def client():
    if CLIENT is not None:
        return CLIENT
    from . import meta
    return meta.client()


def _graph(graph):
    return graph if graph is not None else client()


def _account(account_id) -> str:
    from . import meta
    return meta.account_id(account_id)


def _session_id() -> int:
    """A positive 64-bit number, unique within the ad account (Meta's rule for session_id)."""
    if NEW_SESSION is not None:
        return int(NEW_SESSION())
    return secrets.randbits(62) or 1


def _int(v) -> int:
    try:
        return int(v or 0)
    except (TypeError, ValueError):
        return 0


def _code(status) -> int:
    if isinstance(status, dict):
        return _int(status.get("code"))
    return _int(status)


# ---------------------------------------------------------------------- reading
def find_audience(account_id, name: str, *, graph=None) -> dict | None:
    """The account's customer list audience with exactly this name, or None."""
    g = _graph(graph)
    act = _account(account_id)
    if not act:
        raise AudienceError("no Meta ad account was given (ads.meta_ad_account in the inbound profile)")
    want = str(name or "").strip().lower()
    for row in g.pages("%s/customaudiences" % act, max_pages=20, fields="id,name,subtype", limit=200):
        if str(row.get("name") or "").strip().lower() == want and str(row.get("subtype") or "CUSTOM").upper() == "CUSTOM":
            return row
    return None


def audience_state(audience_id: str, *, graph=None) -> dict:
    """{"id", "name", "lower", "upper", "operation": {code, description}, "delivery": {code, description}}."""
    g = _graph(graph)
    j = g.get(str(audience_id), fields=STATE_FIELDS)
    op = j.get("operation_status") if isinstance(j.get("operation_status"), dict) else {"code": j.get("operation_status")}
    dv = j.get("delivery_status") if isinstance(j.get("delivery_status"), dict) else {"code": j.get("delivery_status")}
    return {"id": str(j.get("id") or audience_id), "name": j.get("name") or "",
            "lower": _int(j.get("approximate_count_lower_bound")), "upper": _int(j.get("approximate_count_upper_bound")),
            "operation": {"code": _code(op), "description": str((op or {}).get("description") or "")},
            "delivery": {"code": _code(dv), "description": str((dv or {}).get("description") or "")}}


def _eligible_flag(audience_id: str, account_id, g) -> bool | None:
    act = _account(account_id)
    try:
        j = g.get(str(audience_id), fields="id,is_eligible_for_sac_campaigns",
                  ad_account_id=act.replace("act_", "") if act else "",
                  special_ad_categories=["HOUSING"], special_ad_category_countries=["US"])
    except Exception:  # noqa: BLE001  (an unreadable check is "unknown", never "eligible")
        return None
    v = j.get("is_eligible_for_sac_campaigns")
    return v if isinstance(v, bool) else None


def eligibility(audience_id: str, account_id="", *, graph=None) -> dict:
    """The approximate size, Meta's status words and whether a Housing ad set may use the list, with the words
    a person reads before using it. eligible is True, False or None (Meta did not say)."""
    g = _graph(graph)
    state = audience_state(audience_id, graph=g)
    flag = _eligible_flag(audience_id, account_id, g)
    lines = []
    if flag is True:
        lines.append("Meta shows this list eligible for a Housing ad set (special ad category HOUSING, US): include it "
                     "in a Housing ad set's custom audiences, or add it as an audience suggestion with Advantage+ "
                     "audience (confirm in Ads Manager that the suggestion is offered for Housing)")
    elif flag is False:
        lines.append("Meta shows this list NOT eligible for Housing campaigns, so do not use it in a Housing ad set; "
                     "Meta does not say why")
    else:
        lines.append("Meta did not say whether a Housing ad set may use this list; check the audience in Ads Manager "
                     "before using it")
    lines.append("never as a lookalike: the Housing category does not allow one")
    dcode = state["delivery"]["code"]
    if dcode == 300:
        lines.append("Meta says it is too small to deliver yet (matching can take up to 24 hours)")
    elif dcode >= 400:
        lines.append("Meta says it cannot deliver as it is (%s)" % (state["delivery"]["description"] or "code %d" % dcode))
    ocode = state["operation"]["code"]
    if ocode and ocode != OPERATION_NORMAL:
        lines.append("its status reads %s" % OPERATION_WORDS.get(ocode, state["operation"]["description"] or str(ocode)))
    size = ("%s to %s people" % (format(state["lower"], ","), format(state["upper"], ","))
            if state["upper"] else "no size from Meta yet")
    return dict(state, eligible=flag, size=size, words="; ".join(lines) + ".")


# ---------------------------------------------------------------------- writing (a release only)
def create_audience(account_id, name: str, description: str, customer_file_source: str, *, graph=None) -> dict:
    """A new, empty customer list audience. Returns {"id": ...}."""
    if customer_file_source not in SOURCES:
        raise AudienceError("customer_file_source must be one of %s, not %r" % (", ".join(SOURCES), customer_file_source))
    act = _account(account_id)
    if not act:
        raise AudienceError("no Meta ad account was given (ads.meta_ad_account in the inbound profile)")
    g = _graph(graph)
    j = g.post("%s/customaudiences" % act, {"name": str(name)[:200], "subtype": "CUSTOM",
                                           "description": str(description or "")[:500],
                                           "customer_file_source": customer_file_source})
    if not j.get("id"):
        raise AudienceError("Meta did not return an audience id for %s" % name)
    return {"id": str(j["id"])}


def _batches(rows: list, size: int) -> list[list]:
    size = max(1, min(int(size or MAX_BATCH), MAX_BATCH))
    return [rows[i:i + size] for i in range(0, len(rows), size)] or [[]]


def _send(path_suffix: str, audience_id: str, schema: list, rows: list, *, graph=None, session_id=None,
          batch_size: int = MAX_BATCH) -> dict:
    if not rows:
        raise AudienceError("there are no people to send")
    g = _graph(graph)
    sid = int(session_id or _session_id())
    parts = _batches([list(r) for r in rows], batch_size)
    received = invalid = 0
    samples: list = []
    for i, part in enumerate(parts, 1):
        body = {"payload": {"schema": list(schema), "data": part, "is_raw": True},
                "session": {"session_id": sid, "batch_seq": i, "last_batch_flag": i == len(parts),
                            "estimated_num_total": len(rows)}}
        j = g.post("%s/%s" % (audience_id, path_suffix), body)
        received = max(received, _int(j.get("num_received")))      # Meta counts the session so far
        invalid = max(invalid, _int(j.get("num_invalid_entries")))
        for s in j.get("invalid_entry_samples") or []:
            if len(samples) < 3:
                samples.append(s)
    return {"audience_id": str(audience_id), "session_id": sid, "batches": len(parts), "sent": len(rows),
            "received": received, "invalid": invalid, "invalid_samples": samples}


def add_users(audience_id: str, schema: list, rows: list, *, graph=None, session_id=None,
              batch_size: int = MAX_BATCH) -> dict:
    """Add hashed people to an audience in batches of at most 10,000, one session. Meta takes up to 24 hours
    to show them in the audience's size."""
    return _send("users", audience_id, schema, rows, graph=graph, session_id=session_id, batch_size=batch_size)


def replace_users(audience_id: str, schema: list, rows: list, *, graph=None, session_id=None,
                  batch_size: int = MAX_BATCH) -> dict:
    """Replace everyone in an audience with these people (Meta's usersreplace), which keeps the ad sets that use
    it out of a new learning phase. Refused, with why, unless the audience's status is Normal."""
    g = _graph(graph)
    state = audience_state(audience_id, graph=g)
    code = state["operation"]["code"]
    if code == 414:
        raise AudienceError("a replace is still running on this audience; release the batch again later")
    if code == 471:
        raise AudienceError("Meta has flagged this audience for review; nothing was replaced (look in Ads Manager)")
    if code and code != OPERATION_NORMAL:
        raise AudienceError("the audience's status reads %s, and Meta replaces people only when it reads normal"
                            % OPERATION_WORDS.get(code, state["operation"]["description"] or str(code)))
    return _send("usersreplace", audience_id, schema, rows, graph=g, session_id=session_id, batch_size=batch_size)


def upload(account_id, name: str, description: str, customer_file_source: str, schema: list, rows: list, *,
           graph=None) -> dict:
    """Find the audience by name and replace its people (or add them, when it was made but never filled), or
    create it and add them. One call for a release.
    Returns {"audience_id", "created": bool, "replaced": bool, "sent", "received", "invalid", ...}."""
    g = _graph(graph)
    found = find_audience(account_id, name, graph=g)
    if found:
        if audience_state(found["id"], graph=g)["operation"]["code"] == 410:
            # made before but never filled (an upload that failed): nothing to replace, so the people are added
            res = add_users(found["id"], schema, rows, graph=g)
            return dict(res, created=False, replaced=False)
        res = replace_users(found["id"], schema, rows, graph=g)
        return dict(res, created=False, replaced=True)
    made = create_audience(account_id, name, description, customer_file_source, graph=g)
    res = add_users(made["id"], schema, rows, graph=g)
    return dict(res, created=True, replaced=False)
