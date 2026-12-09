"""ad_conversion_now: a DataSift status change sent straight to the ads (Penn's workflow, team/roster.yaml).

The optional DataSift sequence posts here (POST /hooks/datasift/<secret>/inbound-conversion, trigger
datasift:inbound-conversion) when a record's status changes. The record is handed to
agents.autopilot.inbound_ads.fire_for_record, the same function the quarter-hourly stage
(inbound_conversions_now) calls:

  * the record is not an inbound lead from the lookback: nothing goes to the ads, and the answer says so;
  * the status is not a stage the ads hear about (qualified, appointment, offer, contract, closed): nothing;
  * otherwise the stage's conversions go to Google and Meta AT ONCE only when the playbook stage
    inbound_ad_conversions is live, its auto_release is true, and the box lets a free stage act
    (config.stage_live("free", "inbound_ad_conversions")). In every other case the record is kept for the next
    scheduled run, which stages it for a person to release, and the answer says that.

The quarter-hourly stage does the same from the account log with no DataSift setup at all, so this sequence
only makes it immediate. conversion_setup_steps() writes the app steps for it; its lines carry the hook's
secret, so they go to the owner only, never to a shared channel, a guide or a blueprint.
"""
from __future__ import annotations

import json

from .. import store

NAME = "ad_conversion_now"
CONV_STAGE = "inbound_ad_conversions"


def _record(task: dict) -> str:
    uuid = str((task or {}).get("record_uuid") or "").strip()
    if uuid:
        return uuid
    try:
        p = store.payload_of(task) or {}
    except Exception:  # noqa: BLE001  (a task with no readable payload: no record)
        p = {}
    inputs = p.get("inputs") if isinstance(p.get("inputs"), dict) else {}
    return str(inputs.get("record") or inputs.get("record_uuid") or p.get("record_uuid") or "").strip()


def live_now() -> bool:
    """Send at once? Only with the conversions stage live, auto_release true and the box allowing it."""
    try:
        from ..autopilot import inbound_ads
        return bool(inbound_ads.auto_release_on())
    except Exception:  # noqa: BLE001  (a playbook that does not load sends nothing)
        return False


def run(task: dict) -> dict:
    uuid = _record(task)
    if not uuid:
        return {"ok": False, "problem": "the DataSift webhook named no record"}
    from ..autopilot import inbound_ads
    live = live_now()
    try:
        res = inbound_ads.fire_for_record(uuid, live=live)
    except Exception as exc:  # noqa: BLE001  (results, not failures: the daily run still covers the record)
        return {"ok": False, "record_uuid": uuid, "live": live,
                "problem": "could not work out the conversions (%s); the daily conversions run still covers it" % str(exc)[:160]}
    out = {k: v for k, v in res.items() if k != "items"}
    out["ok"] = res.get("status") != "failed"
    out["live"] = live
    out["count"] = len(res.get("items") or [])
    return json.loads(json.dumps(out, default=str))


def say(result: dict) -> str:
    """What happened, in one or two lines (kept on the task; render posts it only for a failure)."""
    r = result or {}
    if not r.get("ok"):
        return "No conversion sent: %s." % (r.get("problem") or "; ".join(r.get("problems") or []) or "no reason given")
    status = r.get("status")
    line = str(r.get("line") or "").strip()
    if status == "sent":
        return "%s%s." % (line[:1].upper(), line[1:])
    if status == "held":
        return "%s%s. The daily conversions run tries again." % (line[:1].upper(), line[1:])
    if status == "pending":
        return "%s%s. Auto release is off, so a person releases it." % (line[:1].upper(), line[1:])
    if line:
        return "%s%s." % (line[:1].upper(), line[1:])
    return "Nothing to send to the ads for that record."


def render(task: dict, result: dict) -> str:
    """Posts only a failure. The DataSift sequence fires for every record in the account that reaches the status,
    not just inbound leads, so an ordinary answer posted each time would bury the team channel; it is kept on the
    task instead (say()), and the quarter-hourly and daily stages say what went and what waits for a person."""
    r = result or {}
    return "" if r.get("ok") else say(r)


def conversion_setup_steps(public_url: str, secret: str) -> list[str]:
    """The app steps for the optional DataSift sequence. The lines carry the hook's secret: show them to the
    owner only (a direct message or the setup command), never in a shared channel, a guide or a blueprint."""
    base = str(public_url or "").rstrip("/") or "<the brain's public address>"
    url = "%s/hooks/datasift/%s/inbound-conversion" % (base, secret or "<AGENTS_WEBHOOK_SECRET>")
    return [
        "This is optional: the quarter-hourly stage inbound_conversions_now already reads every status change from "
        "the account log with no DataSift setup. The sequence only makes a conversion go the moment the status changes.",
        "In DataSift: Settings, Integrations, Webhooks. Add a webhook pointing at %s, then press Test." % url,
        "In Sequence Builder: make a sequence with the trigger Property Status Change. When the builder asks for a "
        "status, pick one stage status (each status in qualified_statuses, appointment_statuses, offer_statuses, "
        "contract_statuses and closed_statuses on the stage inbound_ad_conversions), and make one sequence per "
        "status. Mind the plan's sequence cap: when it runs short, cover the later stages first and leave the rest "
        "to the quarter-hourly stage.",
        "Give each sequence the action Send a webhook, pointing at the webhook above, and make it active.",
        "A conversion goes up on its own only when inbound_ad_conversions is live with auto_release true; otherwise "
        "each one is staged for a person to release, exactly as before.",
    ]
