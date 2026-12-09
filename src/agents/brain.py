"""The brain: one always-on web process that turns Slack messages, DataSift sequence webhooks and
the deploy's smoke test into tasks for the team.

    POST /slack/events                         the Slack app's event subscription (signed)
    POST /slack/interactive                    a button or a form, for an app that is not on Socket Mode (signed)
    POST /hooks/datasift/<secret>/<workflow>   a sequence's webhook action lands here
    POST /team/hello/<secret>                  start meet-the-team in the team channel (deploy check)
    GET  /health                               mode, team, queue, today's spend
    GET  /files/<task>/<sig>/<name>            a property file, signed, for the Slack link
    GET  /kpi/<sig>/<name>                     the KPI tracker page and its CSVs, signed, the same link every run
    POST /hooks/kpi/<secret>/<source>          a KPI source's webhook (Kixie, a Zap): kept, read on the next count
    POST /hooks/inbound/<secret>/<source>      an inbound lead (a site form, a Meta lead ad, a Google lead form, a tracked call)
    GET  /hooks/inbound/<secret>/<source>      Meta's subscription check for the leadgen webhook

Every route answers in milliseconds and the work happens on the worker thread: the web process
never runs a model, because Slack retries after 3 seconds and DataSift retries a slow or failed
delivery up to three times. DataSift deliveries are Ed25519-signed and verified before anything is
logged (webhook_sig); each is deduped on DataSift's own event_id, then logged before routing.
"""
from __future__ import annotations

import hmac
import json
import logging
import threading
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from starlette.concurrency import run_in_threadpool

from . import attachments, config, hello, intake, relay, router, slack, slack_app, slack_socket, store, team, worker

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("agents.brain")

app = FastAPI(title="SiftStack agents", docs_url=None, redoc_url=None)
_worker = {}


@app.on_event("startup")
def _startup() -> None:
    from . import sandbox
    for said in sandbox.harden():   # /data to 0700 root, so the code sandbox's user cannot list or read the volume
        log.info(said)
    store.init()
    # The boot after the Supabase flip copies what reached the SQLite file during the pause (once, before
    # any worker or the clock starts), then renames the moved tables there (agents/cutover.py).
    from . import cutover
    said = cutover.catch_up_at_boot()
    if said:
        log.info(said)
    n = store.requeue_stale()
    if n:
        log.info("requeued %d task(s) interrupted by a restart", n)
    try:
        from .autopilot import policy as _policy
        fast = sorted(s.id for s in _policy.load().stages.values() if s.get("fast_lane") is True)
        store.set_fast_lane(fast)
        if fast:
            log.info("fast lane: %s run on the people lane", ", ".join(fast))
    except Exception as exc:  # noqa: BLE001  (a playbook that will not load must not stop the brain booting)
        log.warning("fast lane not set (%s); every stage runs on the schedule lane", exc)
    if config.INLINE_WORKER and config.PEOPLE_WORKER:
        # Two lanes: scheduled stage runs on one thread, anything a person or an event started on the
        # other, so a long stage run never holds an ask (2026-11-17: twenty minutes behind one run).
        _worker["thread"], _worker["stop"] = worker.start_thread("schedule")
        _worker["people"], _worker["people_stop"] = worker.start_thread("people", name="agents-people")
    elif config.INLINE_WORKER:
        _worker["thread"], _worker["stop"] = worker.start_thread()
    if config.SCHEDULER:
        from . import scheduler
        _worker["clock"], _worker["clock_stop"] = scheduler.start_thread(_roster_or_none)
        log.info("scheduler on: live workflows with a schedule trigger fire at business-local time")
    if config.SLACK_DOORKNOCK_CHANNEL:
        # Door knocking has its own thread: a person at a door never waits behind a comps job. The hooks go
        # in before the socket opens, so the first tap after a restart is written down like any other.
        from .doorknock import chat as door, worker as door_worker
        slack_socket.KEEP, slack_socket.AFTER = door.keep, door.after
        _worker["door"], _worker["door_stop"] = door_worker.start_thread()
        log.info("door knocking is on")
    if config.SLACK_APP_TOKEN:
        _worker["socket"], _worker["socket_stop"] = slack_socket.start_thread(_slack_body)
        log.info("slack socket mode on: events arrive over a connection the brain opens")
    first_hello()
    if slack_app.mode() == "bot" and not store.kv_get(DEAF_KEY).startswith("heard"):
        # Until the hello has landed AND Slack has been heard from, something is still to check.
        _worker["hello_stop"] = threading.Event()
        _worker["hello"] = threading.Thread(target=slack_watch, args=(_worker["hello_stop"],),
                                            name="slack-watch", daemon=True)
        _worker["hello"].start()


def _slack_body(body: dict, retry: bool) -> dict:
    return intake.handle_body(body, retry, _roster_or_none)


FIRST_HELLO_KEY = "slack:first_hello"


def hello_pending() -> bool:
    """The Slack app's keys are set and the team has not introduced itself yet."""
    return slack_app.mode() == "bot" and not store.kv_get(FIRST_HELLO_KEY)


def hello_until_landed(stop, every_s: float | None = None, tries: int = 300) -> int:
    """Keep trying the first hello: every minute for half an hour, then every five minutes for a
    day. Two real cases: the channel is private and the app is invited a few minutes after its keys
    were pasted, or Slack was not reachable when the brain started. Stops the moment it lands.
    Returns the tries it used."""
    used = 0
    while used < tries and hello_pending():
        if stop.wait(every_s if every_s is not None else (60.0 if used < 30 else 300.0)):
            break
        used += 1
        if first_hello():
            break
    return used


DEAF_KEY = "slack:hearing_checked"
HEARING_GRACE_S = 180.0
REOPEN_EVERY = 8                       # looks between fresh connections while deaf (8 x 15 s = 2 minutes)


def hearing_notice(now: datetime | None = None) -> str:
    """Can the app hear? Everything the team posts in a channel comes back to the app as an event,
    so once the hello has landed Slack must have delivered something. If nothing has arrived a few
    minutes later, the app can speak and cannot hear, which looks fine until somebody talks to it.
    Say so once, in the channel, with the one setting that fixes it. Returns "" while it is too
    early to tell, "heard" when events are arriving, or the notice that was posted."""
    said, state = store.kv_get(FIRST_HELLO_KEY), store.kv_get(DEAF_KEY)
    if not said or state.startswith("heard"):
        return ""
    try:
        hello_at = datetime.fromisoformat(said)
    except ValueError:
        return ""
    now = now or datetime.now(timezone.utc)
    heard = store.kv_get(intake.HEARD_KEY)
    try:
        if heard and datetime.fromisoformat(heard) >= hello_at:
            if state.startswith("notice"):
                # It said it could not hear. Now it can: say that once too, so nobody has to ask.
                roster = _roster_or_none()
                sales = roster.employees.get("sales") if roster else None
                slack_app.notice(":white_check_mark: I can hear this channel now. Ask any of us by name, for example: "
                                 "%s, quick screen 123 Main St" % (sales.display_name if sales else "Roma"), roster,
                                 kind="chat")
            store.kv_set(DEAF_KEY, "heard %s" % heard)
            return "heard"
    except ValueError:
        pass
    if state.startswith("notice") or (now - hello_at).total_seconds() < HEARING_GRACE_S:
        return ""                      # already said, or too early to tell
    if config.SLACK_APP_TOKEN:
        fix = ("Switch on Socket Mode for this app: api.slack.com/apps, open the app, Socket Mode, "
               "Enable Socket Mode. Nothing else is needed.")
    elif config.SLACK_SIGNING_SECRET:
        fix = ("Verify the Request URL for this app: api.slack.com/apps, open the app, Event Subscriptions, "
               "and select Retry next to the Request URL.")
    else:
        fix = ("Give the brain a way to listen: SLACK_APP_TOKEN (Socket Mode) or SLACK_SIGNING_SECRET "
               "(the Request URL).")
    # The confirmation needs an event to arrive, and after the fix nothing does until somebody
    # writes. So the note asks for that: found live, where the switch was flipped and both sides waited.
    text = (":warning: I can post here, but Slack is not sending me what people write, so nobody on the team "
            "will hear a reply yet. %s Then write anything in this channel and I will answer the moment I can hear." % fix)
    slack_app.notice(text, _roster_or_none(), kind="chat")     # about hearing THIS channel, so it is said here
    store.kv_set(DEAF_KEY, "notice %s" % store.now())
    log.warning("slack: the app can post but hears nothing; the fix was posted in the channel")
    return text


def slack_watch(stop, every_s: float | None = None, checks: int = 5760) -> str:
    """The start-up watch: get the hello to land, then make sure the app can hear. If it cannot, the
    notice goes out once and the watch stays (a day, at 15 seconds a look) for the first event, so
    the moment the setting is fixed the channel is told that too. Returns how it ended."""
    hello_until_landed(stop, every_s)
    for look in range(checks):
        if not store.kv_get(FIRST_HELLO_KEY):
            return "no hello"
        hearing_notice()
        state = store.kv_get(DEAF_KEY)
        if state.startswith("heard"):
            return "heard"
        if state.startswith("notice") and config.SLACK_APP_TOKEN and look % REOPEN_EVERY == REOPEN_EVERY - 1:
            slack_socket.refresh()     # deaf on an open connection: a fresh one, every couple of minutes
        if stop.wait(every_s if every_s is not None else 15.0):
            return "stopped"
    return "still deaf"


def first_hello() -> int:
    """The first boot with a working Slack app has the team introduce itself, once. The person who
    just pasted the app's two keys sees it worked without asking anyone, and nobody has to call
    /team/hello. It is marked done only when the opening message really landed, so a wrong key or
    a channel the app cannot reach is tried again on the next boot. Returns the task id, or 0."""
    try:
        if slack_app.mode() != "bot" or store.kv_get(FIRST_HELLO_KEY):
            return 0
        roster = _roster_or_none()
        if not roster:
            return 0
        tid = hello.start(roster, slack_app.home_channel(None, roster), "", source="first-boot", must_land=True)
        if tid:
            store.kv_set(FIRST_HELLO_KEY, store.now())
            log.info("slack is connected: the team is introducing itself (task %s)", tid)
        else:
            log.warning("slack app keys are set but the first message did not land (a private channel needs the app invited); trying again shortly")
        return tid
    except Exception as exc:  # noqa: BLE001  (a greeting must never stop the brain from starting)
        log.warning("first hello failed: %s", exc)
        return 0


def _roster_or_none():
    try:
        return team.load()
    except Exception as exc:  # noqa: BLE001
        log.error("roster failed to load: %s", exc)
        return None


@app.get("/health")
def health() -> dict:
    day = datetime.now(timezone.utc).isoformat()[:10]
    roster = _roster_or_none()
    # Two day caps (2026-11-19): spent_today_usd is the team's own work against daily_cap_usd, research
    # is against its own cap, and total_spent_today_usd is both together.
    # people_running: a person's task under way right now. The issue fixer reads it before it restarts the
    # box, since the queue may live in Postgres and /data/agents.db is then not the truth (2026-12-08).
    return {"ok": True, "mode": config.MODE, "live_stages": sorted(config.LIVE_STAGES), "tasks": store.counts(),
            "people_running": store.running_people(), "store": store.backend(),
            "spent_today_usd": round(store.spent(day=day, research=False), 2), "daily_cap_usd": config.DAILY_CAP_USD,
            "research_spent_today_usd": round(store.spent(day=day, research=True), 2),
            "research_cap_usd": config.RESEARCH_DAILY_CAP_USD,
            "total_spent_today_usd": round(store.spent(day=day), 2),
            "run_cap_usd": config.RUN_CAP_USD, "slack": slack_app.mode(), "claude": config.USE_LLM,
            "slack_one_channel": bool(config.SLACK_CHANNEL), "slack_first_hello": store.kv_get(FIRST_HELLO_KEY),
            "slack_socket": slack_socket.status() if config.SLACK_APP_TOKEN else {"state": "off"},
            "slack_heard": store.kv_get(intake.HEARD_KEY), "slack_hearing": store.kv_get(DEAF_KEY),
            "slack_files": store.kv_get(attachments.LAST_KEY),
            "slack_relay": relay.health(),
            "team": {e.id: e.display_name for e in roster.employees.values()} if roster else None,
            "live_workflows": sorted(w.name for w in roster.workflows.values() if w.live) if roster else [],
            "worker_alive": bool(_worker.get("thread") and _worker["thread"].is_alive()),
            "people_worker_alive": bool(_worker.get("people") and _worker["people"].is_alive())
            if config.PEOPLE_WORKER else None,
            "clock_alive": bool(_worker.get("clock") and _worker["clock"].is_alive()),
            "datasift_webhook_tests": {slug: store.kv_get("datasift:webhook_test:%s" % slug)
                                       for slug in router.routes(roster)},
            "kpi_sources": _kpi_sources_health(),
            "door_knocking": _door_health(),
            "inbound_hook": _inbound_health(),
            "autopilot": _autopilot_health()}


def _inbound_health() -> dict:
    """Counts and yes or no only (inbound/hook.py): whether the lead intake is on, today's leads, the last one's time."""
    try:
        from inbound import hook as inbound_hook_mod
        return inbound_hook_mod.public_health()
    except Exception as exc:  # noqa: BLE001  (a health page never fails on one section)
        return {"on": False, "error": type(exc).__name__}


def _door_health() -> dict:
    """Counts and yes or no only: this page answers anyone, and a knock is a person's home."""
    try:
        if not config.SLACK_DOORKNOCK_CHANNEL:
            return {"on": False}
        from .doorknock import chat as door, logbook
        if not door.channel():
            return {"on": False, "why": "its channel is one of the team's other channels"}
        return {"on": True, "mode": logbook.mode(), "buttons": door.buttons_on(),
                "thread_alive": bool(_worker.get("door") and _worker["door"].is_alive()), **logbook.counts()}
    except Exception as exc:  # noqa: BLE001  (a health page never fails on one section)
        return {"on": bool(config.SLACK_DOORKNOCK_CHANNEL), "error": type(exc).__name__}


def _kpi_sources_health() -> dict:
    """Counts only: each KPI source connection, on or off, and when it last reported."""
    try:
        from .kpi_sources import public_health
        return public_health()
    except Exception as exc:  # noqa: BLE001  (a health page never fails on one section)
        return {"error": type(exc).__name__}


PUBLIC_LAST = ("at", "live", "found", "acted", "usd", "would_usd")


def public_last(last: dict) -> dict:
    """What the PUBLIC health page may say about a stage's last run: when, and numbers. Never the
    run's own sentences. A headline or a problem line names streets ("no confirmed number, for
    example 12 Oak St"), and this page answers anyone who asks. The sentences are one command
    away for the operator: `cli.py autopilot last`."""
    out = {k: last[k] for k in PUBLIC_LAST if k in last}
    if "problems" in last:
        out["problems"] = len(last.get("problems") or [])
    return out


def _autopilot_health() -> dict:
    """Each playbook stage: its mode and when its last run was, with its counts. A stage that
    stopped running shows an old `at`, which is what an outside watchdog looks for."""
    try:
        from .autopilot import policy
        pol = policy.load()
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc)[:200]}
    if pol is None:
        return {}
    out = {}
    try:
        from .autopilot import activity, budget
        out["_requests"] = budget.usage()
        out["_log_read_through"] = {g: (activity.synced_through(g).isoformat(timespec="minutes")
                                         if activity.synced_through(g) else "") for g in activity.GROUPS}
    except Exception as exc:  # noqa: BLE001
        out["_requests"] = {"error": str(exc)[:120]}
    for sid, st in pol.stages.items():
        raw = store.kv_get("autopilot:last:%s" % sid)
        try:
            last = json.loads(raw) if raw else {}
        except ValueError:
            last = {}
        out[sid] = {"mode": st.mode, "owner": st.owner, "last": public_last(last)}
    return out


def _secret_ok(secret: str) -> bool:
    return bool(config.WEBHOOK_SECRET) and hmac.compare_digest(secret, config.WEBHOOK_SECRET)


# The async routes below only read the body on the event loop; the rest, store calls included, runs in the
# thread pool (2026-12-08). With the queue in Postgres a store call is a network round trip, longer while a
# worker holds store._LOCK, and a route that waited for it on the loop would stall every other request.
@app.post("/slack/events")
async def slack_events(request: Request) -> dict:
    # Ingress stays closed until the Slack app's signing secret is set: no secret, no listener.
    if not config.SLACK_SIGNING_SECRET:
        raise HTTPException(status_code=404)
    raw = await request.body()
    headers = {k.lower(): v for k, v in request.headers.items()}
    return await run_in_threadpool(_slack_events, raw, headers)


def _slack_events(raw: bytes, headers: dict) -> dict:
    if not slack_app.verify(headers, raw):
        raise HTTPException(status_code=401)
    try:
        body = json.loads(raw or b"{}")
    except ValueError:
        raise HTTPException(status_code=400) from None
    if body.get("type") == "url_verification":
        return {"challenge": body.get("challenge", "")}
    # The first delivery was acknowledged, so Slack's retry of it is a duplicate.
    return _slack_body(body, bool(headers.get("x-slack-retry-num")))


@app.post("/slack/interactive")
async def slack_interactive(request: Request):
    """A button tap or a form, over the Request URL. On Socket Mode these arrive on the socket instead."""
    if not config.SLACK_SIGNING_SECRET:
        raise HTTPException(status_code=404)
    raw = await request.body()
    headers = {k.lower(): v for k, v in request.headers.items()}
    return await run_in_threadpool(_slack_interactive, raw, headers)


def _slack_interactive(raw: bytes, headers: dict):
    if not slack_app.verify(headers, raw):
        raise HTTPException(status_code=401)
    from urllib.parse import parse_qs
    try:
        payload = json.loads((parse_qs(raw.decode("utf-8")).get("payload") or ["{}"])[0])
    except ValueError:
        raise HTTPException(status_code=400) from None
    if not config.SLACK_DOORKNOCK_CHANNEL:
        return PlainTextResponse("")
    from .doorknock import chat as door
    if door.keep("interactive", payload):
        threading.Thread(target=slack_socket._after_hook, args=(door.after, payload), name="slack-interactive", daemon=True).start()
    return PlainTextResponse("")


def _relay_ok(secret: str) -> bool:
    return bool(config.RELAY_SECRET) and hmac.compare_digest(secret, config.RELAY_SECRET)


async def _relay(secret: str, source: str, request: Request):
    """A Slack incoming webhook's twin (agents/relay.py): it answers "ok" at once, the way Slack does,
    and routes the message in the background. dry=1 answers with where it would go and posts nothing."""
    if not _relay_ok(secret):
        raise HTTPException(status_code=404)
    raw = await request.body()
    return await run_in_threadpool(_relay_body, source, raw, request.headers.get("content-type", ""),
                                   request.query_params.get("dry") in ("1", "true", "yes"))


def _relay_body(source: str, raw: bytes, content_type: str, dry: bool):
    text = relay.extract_text(relay.parse(raw, content_type))
    if not text.strip():
        return PlainTextResponse("no_text", status_code=400)
    if dry:
        return JSONResponse({"what": relay.classify(text),
                             "posts": [{"kind": p["kind"], "group": p.get("group"), "text": relay.voice.clean(p["text"])}
                                       for p in relay.route(text, source)]})
    threading.Thread(target=relay.handle, args=(text, source), name="slack-relay", daemon=True).start()
    return PlainTextResponse("ok")


@app.post("/hooks/slack/{secret}/{source}")
async def slack_relay(secret: str, source: str, request: Request):
    return await _relay(secret, source, request)


@app.post("/hooks/slack/{secret}")
async def slack_relay_plain(secret: str, request: Request):
    return await _relay(secret, "unknown", request)


@app.post("/team/hello/{secret}")
def team_hello(secret: str) -> dict:
    if not _secret_ok(secret):
        raise HTTPException(status_code=404)
    roster = _roster_or_none()
    if not roster:
        raise HTTPException(status_code=500, detail="roster did not load")
    tid = hello.start(roster, slack_app.home_channel(None, roster), "", source="deploy")
    if slack_app.mode() == "bot" and not store.kv_get(FIRST_HELLO_KEY):
        store.kv_set(FIRST_HELLO_KEY, store.now())
    return {"ok": True, "task": tid}


@app.post("/hooks/datasift/{secret}/{workflow}")
async def datasift_hook(secret: str, workflow: str, request: Request) -> dict:
    if not _secret_ok(secret):
        raise HTTPException(status_code=404)
    raw = await request.body()
    return await run_in_threadpool(_datasift_hook, workflow, raw, request.headers)


def _datasift_hook(workflow: str, raw: bytes, headers) -> dict:
    try:
        payload = json.loads(raw.decode("utf-8") or "{}")
    except ValueError:
        payload = {"_raw": raw.decode("utf-8", "replace")[:20000]}
    # Every DataSift delivery is Ed25519-signed (developers.datasift.ai/guides/webhooks). In require
    # mode an unsigned or forged body is refused before anything is logged or queued.
    from . import webhook_sig
    sig_mode = webhook_sig.mode()
    if sig_mode != "off":
        ok, why = webhook_sig.verify(headers, raw)
        if not ok:
            log.warning("datasift webhook signature %s: %s", "REFUSED" if sig_mode == "require" else "invalid", why)
            if sig_mode == "require":
                raise HTTPException(status_code=401, detail="signature: %s" % why)
    if isinstance(payload, dict) and payload.get("event_type") == "webhook.test":
        store.log_event("datasift", workflow + ":test", payload)
        store.kv_set("datasift:webhook_test:%s" % workflow, datetime.now(timezone.utc).isoformat(timespec="seconds"))
        return {"ok": True, "test": True}
    # DataSift retries up to three times and may deliver twice or out of order: its event_id is the key.
    ds_event = (payload.get("event_id") if isinstance(payload, dict) else "") or ""
    if ds_event and not store.seen_once("datasift-event:%s" % ds_event):
        return {"ok": True, "duplicate": True}
    event_id = store.log_event("datasift", workflow, payload)
    try:
        r = router.route(workflow, payload, _roster_or_none())
    except KeyError:
        raise HTTPException(status_code=404) from None
    if not r["record_uuid"]:
        slack_app.notice(":warning: A DataSift webhook for *%s* arrived with no record id I could read. "
                         "Logged as event %s; nothing was run." % (workflow, event_id), _roster_or_none())
        return {"ok": True, "queued": False, "event": event_id, "reason": "no record id"}
    task_id, created = store.enqueue(r["agent"], r["workflow"], r["record_uuid"], event_id=event_id)
    return {"ok": True, "queued": created, "task": task_id, "event": event_id}


FILE_KINDS = {".pdf": "application/pdf", ".csv": "text/csv", ".json": "application/json", ".txt": "text/plain",
              ".md": "text/markdown", ".png": "image/png", ".jpg": "image/jpeg",
              ".srt": "text/plain", ".vtt": "text/plain", ".sbv": "text/plain",
              ".mp4": "video/mp4", ".mov": "video/quicktime", ".m4v": "video/x-m4v", ".zip": "application/zip",
              ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
              ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}


@app.post("/hooks/kpi/{secret}/{source}")
async def kpi_hook(secret: str, source: str, request: Request):
    """A KPI source's webhook (agents/kpi_sources/webhook.py): kept and answered at once, read on the next count."""
    from .kpi_sources import webhook as kpi_webhook
    raw = await request.body()
    status, body = await run_in_threadpool(kpi_webhook.receive, secret, source, dict(request.headers), raw)
    if status == 404:
        raise HTTPException(status_code=404)
    return JSONResponse(body, status_code=status)


@app.post("/hooks/inbound/{secret}/{source}")
async def inbound_hook(secret: str, source: str, request: Request):
    """An inbound lead (inbound/hook.py): the secret, the size and Meta's signature checked, a redelivery dropped,
    each lead queued for Nova's inbound_lead workflow with the sales channel, and answered at once. No model and
    no CRM call here: the work happens on the worker thread."""
    from inbound import hook as inbound_hook_mod
    raw = await request.body()
    status, body = inbound_hook_mod.receive(secret, source, dict(request.headers), raw)
    if status == 404:
        raise HTTPException(status_code=404)
    return JSONResponse(body, status_code=status)


@app.get("/hooks/inbound/{secret}/{source}")
def inbound_hook_verify(secret: str, source: str, request: Request):
    """Meta's subscription check for the leadgen webhook: hub.challenge back when hub.verify_token matches."""
    from inbound import hook as inbound_hook_mod
    if not inbound_hook_mod.secret_ok(secret):
        raise HTTPException(status_code=404)
    status, text = inbound_hook_mod.verify(source, dict(request.query_params))
    if status == 404:
        raise HTTPException(status_code=404)
    return PlainTextResponse(text, status_code=status)


@app.get("/kpi/{sig}/{name}")
def kpi_files(sig: str, name: str):
    """The KPI tracker's page and one CSV per tab (autopilot/kpisinks.py), signed, the same link every run."""
    from .autopilot import kpisinks
    return kpisinks.serve(sig, name)


@app.get("/assets/{name}")
def assets(name: str):
    """The team's portraits and the app icon (team/assets/*.png), public so Slack can show them beside each
    post (slack_app.icon_url). Only a plain .png name directly in that folder is served, nothing else."""
    if not name.endswith(".png") or not name.replace(".png", "").replace("-", "").replace("_", "").isalnum():
        raise HTTPException(status_code=404)
    path = team.ASSETS_DIR / name
    if not path.is_file():
        raise HTTPException(status_code=404)
    return FileResponse(path, media_type="image/png", headers={"Cache-Control": "public, max-age=86400"})


@app.get("/files/{task_id}/{sig}/{name}")
def files(task_id: int, sig: str, name: str):
    if not hmac.compare_digest(sig, slack.sign(task_id, name)) or "/" in name or "\\" in name:
        raise HTTPException(status_code=404)
    t = store.task(task_id)
    run_dir = ((t or {}).get("result") or "")
    try:
        import json
        run_dir = json.loads(run_dir).get("run_dir", "")
    except ValueError:
        run_dir = ""
    # A deep prospect keeps its file under packs/; any other workflow keeps what it made under files/.
    path = next((q for q in (Path(run_dir) / "packs" / name, Path(run_dir) / "files" / name) if q.is_file()),
                None) if run_dir else None
    if not path:
        raise HTTPException(status_code=404)
    return FileResponse(path, media_type=FILE_KINDS.get(path.suffix.lower(), "application/octet-stream"), filename=name)
