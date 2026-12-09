"""The inbound hook: POST /hooks/inbound/<secret>/<source>, where every inbound lead lands.

A website form, a Meta lead ad subscription, a Google Ads lead form webhook, a call tracker, or a Zapier
or Make hook posts here; <source> names the sender (website, meta, google, call_tracking, zapier ...).
The route answers in milliseconds and runs nothing slow, the rule every brain route keeps
(src/agents/brain.py):
  * its own secret, INBOUND_HOOK_SECRET, compared in constant time: unset or wrong is a 404, so to a
    stranger the route does not exist;
  * a size limit (INBOUND_HOOK_MAX_BYTES, 128 KB), and an empty body refused;
  * Meta's X-Hub-Signature-256 checked when META_APP_SECRET is set (a Meta source, or a body shaped like
    Meta's); a Google lead form's google_key checked when INBOUND_GOOGLE_FORM_KEY is set, then taken out;
  * JSON, a form, or a multipart form; a Meta delivery is split into one lead per leadgen change;
  * a byte-identical redelivery is dropped (store.seen_once on the body's digest);
  * one task per lead is queued for Nova's inbound_lead (owner inbound, mode direct, source
    webhook:inbound, the sales channel) and the answer is given at once. No model and no CRM call happen
    here: the worker normalizes, credits, and writes on a live box (inbound/intake.py).

The event log keeps the delivery's shape (its keys and the digest), never the person's words or numbers.
A browser that posts the site's form straight here (its user agent matches the form's client_user_agent
field) has its address added to the queued delivery as client_ip, after the event log line: Meta's
server-side Lead needs it. It is taken from Fly's own Fly-Client-IP header (else the address the last proxy
added), never from the body (a client_ip the body carries is dropped), never logged and never shown.
verify(source, params) answers Meta's GET subscription check on the same address. mount(app) adds both
routes to a FastAPI app: the brain, or a test's throwaway app.

No `from __future__ import annotations` in this file on purpose: the route functions mount() builds need
real annotations, or FastAPI cannot see that `request` is the Request.
"""
import hashlib
import hmac
import ipaddress
import json
import os
import re
from datetime import datetime, timezone
from urllib.parse import parse_qs

SECRET_ENV = "INBOUND_HOOK_SECRET"
SOURCE_RX = re.compile(r"^[a-z][a-z0-9_]{1,39}$")
MAX_BYTES = 128 * 1024
MAX_LEADS = 50
META_SOURCES = frozenset({"meta", "meta_lead_ad", "meta_leads", "facebook", "facebook_lead_ad", "fb", "instagram"})
GOOGLE_SOURCES = frozenset({"google", "google_lead_form", "google_ads", "googleads"})
OWNER = "inbound"
WORKFLOW = "inbound_lead"
SECRET_KEYS = ("google_key",)        # a shared key a sender puts in the body: checked, then never kept


def _env(name: str) -> str:
    return (os.environ.get(name) or "").strip()


def secret_ok(secret) -> bool:
    """No secret set, no route; a wrong one is a 404, never a hint."""
    want = _env(SECRET_ENV)
    return bool(want) and hmac.compare_digest(str(secret or ""), want)


def max_bytes() -> int:
    try:
        return max(1024, int(float(os.environ.get("INBOUND_HOOK_MAX_BYTES") or MAX_BYTES)))
    except ValueError:
        return MAX_BYTES


def meta_signature_ok(headers: dict, raw: bytes) -> tuple:
    """(ok, why). Meta signs every webhook with the app secret: X-Hub-Signature-256: sha256=<hex HMAC of
    the raw body>. With no META_APP_SECRET set the check is off and the secret path is the only lock."""
    secret = _env("META_APP_SECRET")
    if not secret:
        return True, ""
    got = next((str(v) for k, v in (headers or {}).items() if str(k).lower() == "x-hub-signature-256"), "").strip()
    if not got:
        return False, "the delivery carries no X-Hub-Signature-256 header"
    want = "sha256=" + hmac.new(secret.encode("utf-8"), raw or b"", hashlib.sha256).hexdigest()
    if hmac.compare_digest(got.lower(), want):
        return True, ""
    return False, "the Meta signature does not match"


def _multipart(raw: bytes, content_type: str):
    from email.parser import BytesParser
    from email.policy import default as policy
    try:
        msg = BytesParser(policy=policy).parsebytes(
            b"Content-Type: " + str(content_type).encode("latin-1", "replace") + b"\r\n\r\n" + (raw or b""))
    except Exception:  # noqa: BLE001  (a broken multipart body is refused, not raised)
        return None
    if not msg.is_multipart():
        return None
    out = {}
    for part in msg.iter_parts():
        name = part.get_param("name", header="content-disposition")
        if not name or part.get_filename():
            continue                       # a file upload is never a lead field
        try:
            val = part.get_content()
        except Exception:  # noqa: BLE001
            val = part.get_payload(decode=True) or b""
        if isinstance(val, bytes):
            val = val.decode("utf-8", "replace")
        out[str(name)] = str(val).strip()
    return [out] if out else None


def parse_body(raw: bytes, content_type: str = ""):
    """The leads in a body: a JSON object, a JSON list of objects, a form, or a multipart form. None when
    it is none of those."""
    data = raw or b""
    if "multipart/form-data" in str(content_type or "").lower():
        return _multipart(data, content_type)
    text = data.decode("utf-8", "replace").strip()
    if not text:
        return None
    try:
        obj = json.loads(text)
    except ValueError:
        obj = None
    if obj is None and "=" in text and not text.startswith(("{", "[")):
        form = {k: v[0] for k, v in parse_qs(text, keep_blank_values=True).items() if v}
        if isinstance(form.get("payload"), str):
            try:
                obj = json.loads(form["payload"])
            except ValueError:
                obj = form
        else:
            obj = form or None
    if isinstance(obj, dict):
        return [obj]
    if isinstance(obj, list) and obj and all(isinstance(x, dict) for x in obj):
        return obj
    return None


def _meta_shaped(body) -> bool:
    return (isinstance(body, dict) and isinstance(body.get("entry"), list)
            and (body.get("object") in ("page", "instagram")
                 or any(isinstance(e, dict) and isinstance(e.get("changes"), list) for e in body["entry"])))


def client_ip(headers: dict) -> str:
    """The visitor's public address as Fly's proxy saw it: Fly-Client-IP, else the last X-Forwarded-For entry
    (the one the proxy added; the first can be written by anybody). '' when unknown, private or not an IP."""
    h = {str(k).lower(): str(v) for k, v in (headers or {}).items()}
    raw = h.get("fly-client-ip", "").strip()
    if not raw:
        xff = [x.strip() for x in h.get("x-forwarded-for", "").split(",") if x.strip()]
        raw = xff[-1] if xff else ""
    try:
        ip = ipaddress.ip_address(raw)
    except ValueError:
        return ""
    if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified:
        return ""
    return str(ip)


def _field(it: dict, name: str) -> str:
    for k, v in (it or {}).items():
        if str(k).lower() == name:
            return str(v or "")
    return ""


def deliveries(source: str, bodies) -> tuple:
    """([(source to credit, lead fields)], how many parts were not leads). A Meta delivery holds entries,
    each with changes; every leadgen change is one lead, carrying its page id."""
    items, ignored = [], 0
    for b in bodies or []:
        if (source in META_SOURCES or _meta_shaped(b)) and isinstance(b.get("entry"), list):
            for e in b["entry"]:
                if not isinstance(e, dict):
                    ignored += 1
                    continue
                for ch in e.get("changes") or []:
                    if isinstance(ch, dict) and ch.get("field") == "leadgen" and isinstance(ch.get("value"), dict):
                        v = dict(ch["value"])
                        if e.get("id") and not v.get("page_id"):
                            v["page_id"] = str(e["id"])
                        items.append((source if source in META_SOURCES else "meta", v))
                    else:
                        ignored += 1
        elif isinstance(b, dict):
            items.append((source, dict(b)))
        else:
            ignored += 1
    return items, ignored


def receive(secret, source, headers, raw, now=None) -> tuple:
    """(status code, body) for one delivery: checked, deduped, queued, answered."""
    if not secret_ok(secret) or not SOURCE_RX.match(str(source or "")):
        return 404, {}
    raw = raw or b""
    if len(raw) > max_bytes():
        return 413, {"ok": False, "why": "the delivery is too large"}
    if not raw.strip():
        return 400, {"ok": False, "why": "the delivery is empty"}
    hdrs = {str(k).lower(): str(v) for k, v in (headers or {}).items()}
    bodies = parse_body(raw, hdrs.get("content-type", ""))
    if bodies is None:
        return 400, {"ok": False, "why": "the body is not JSON, a form or a multipart form"}
    if source in META_SOURCES or any(_meta_shaped(b) for b in bodies):
        ok, why = meta_signature_ok(hdrs, raw)
        if not ok:
            return 401, {"ok": False, "why": why}
    items, ignored = deliveries(source, bodies)
    if len(items) > MAX_LEADS:
        return 413, {"ok": False, "why": "more than %d leads in one delivery" % MAX_LEADS}
    key = _env("INBOUND_GOOGLE_FORM_KEY")
    if key and source in GOOGLE_SOURCES:
        for _src, it in items:
            if not hmac.compare_digest(str(it.get("google_key") or ""), key):
                return 401, {"ok": False, "why": "the Google lead form key does not match"}
    for _src, it in items:
        for k in SECRET_KEYS:
            it.pop(k, None)
        for k in [k for k in it if str(k).lower() == "client_ip"]:
            it.pop(k, None)                    # only the hook sets it, from the request itself
    from agents import slack_app, store
    digest = hashlib.sha256(raw).hexdigest()
    if not store.seen_once("inbound-hook:%s:%s" % (source, digest)):
        return 200, {"ok": True, "duplicate": True}
    stamp = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    keys = sorted({str(k) for _src, it in items for k in it})[:80]
    store.log_event("inbound", source, {"digest": digest[:16], "leads": len(items), "ignored": ignored, "keys": keys})
    ip, agent = client_ip(hdrs), hdrs.get("user-agent", "")
    if ip and agent:
        for _src, it in items:
            if _field(it, "client_user_agent") == agent:
                it["client_ip"] = ip           # after the log line on purpose: kept for Meta's Lead event only
    channel = slack_app.channel_for("sales")
    tasks = []
    for src, it in items:
        tid, _created = store.enqueue(OWNER, WORKFLOW, "", subject="inbound lead (%s)" % src,
                                     payload={"delivery": it, "source": src, "received": stamp,
                                              "digest": digest[:16], "via": "hook"},
                                     source="webhook:inbound", mode="direct", slack_channel=channel)
        tasks.append(tid)
    body = {"ok": True, "queued": len(tasks), "tasks": tasks}
    if ignored:
        body["ignored"] = ignored
    return 200, body


def verify(source, params) -> tuple:
    """(status code, text) for Meta's GET check: hub.mode=subscribe, hub.verify_token, hub.challenge. The
    token is META_VERIFY_TOKEN, else the hook's own secret (one secret is then enough to set up)."""
    if not SOURCE_RX.match(str(source or "")):
        return 404, ""
    p = {str(k): str(v) for k, v in (params or {}).items()}
    mode, token, challenge = p.get("hub.mode", ""), p.get("hub.verify_token", ""), p.get("hub.challenge", "")
    if mode != "subscribe" or not challenge:
        return 400, "this address takes inbound leads; a GET here is only Meta's subscription check"
    want = _env("META_VERIFY_TOKEN") or _env(SECRET_ENV)
    if not want or not hmac.compare_digest(token, want):
        return 403, "the verify token does not match"
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,200}", challenge):
        return 400, "the challenge is not a plain token"
    return 200, challenge


def mount(app, prefix: str = "/hooks/inbound"):
    """The two routes on a FastAPI app. The brain's own copy (src/agents/brain.py) is the same code."""
    from fastapi import HTTPException, Request
    from fastapi.responses import JSONResponse, PlainTextResponse

    async def inbound_hook(secret: str, source: str, request: Request):
        raw = await request.body()
        status, body = receive(secret, source, dict(request.headers), raw)
        if status == 404:
            raise HTTPException(status_code=404)
        return JSONResponse(body, status_code=status)

    def inbound_hook_verify(secret: str, source: str, request: Request):
        if not secret_ok(secret):
            raise HTTPException(status_code=404)
        status, text = verify(source, dict(request.query_params))
        if status == 404:
            raise HTTPException(status_code=404)
        return PlainTextResponse(text, status_code=status)

    app.add_api_route(prefix + "/{secret}/{source}", inbound_hook, methods=["POST"])
    app.add_api_route(prefix + "/{secret}/{source}", inbound_hook_verify, methods=["GET"])
    return app


def public_health() -> dict:
    """Counts and yes or no only: the brain's /health answers anyone."""
    on = bool(_env(SECRET_ENV))
    try:
        from . import history
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        rows = [r for r in history.leads_since(today) if r.get("status") not in ("duplicate", "test", "empty")]
        return {"on": on, "meta_signature_check": bool(_env("META_APP_SECRET")),
                "google_form_key": bool(_env("INBOUND_GOOGLE_FORM_KEY")), "leads_today": len(rows),
                "last_lead_at": (str(rows[-1].get("received_at") or "")[:16] if rows else "")}
    except Exception as exc:  # noqa: BLE001  (a health page never fails on one section)
        return {"on": on, "error": type(exc).__name__}
