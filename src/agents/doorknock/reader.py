"""One small model read of a typed message the fixed rules could not decide.

It answers four questions: is this a result, a note, a question or just chatter; which house; which result;
when to go back. It must also copy out the words it relied on, and the code checks those words are really
in the message. Anything it invents is thrown away, and what it cannot read becomes a question to the
person. It never writes anything: what it returns is acted on by the same rules as everything else.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import date

import model_registry

from .. import config, store
from . import settings as st_mod

log = logging.getLogger(__name__)

ASK = None                 # tests: (system, user) -> (text, tokens in, tokens out)
KINDS = ("result", "note", "question", "chatter")
DAILY = 400

SYSTEM = """You read one message typed by a person who is knocking on doors for a home buyer. Answer with one JSON object
and nothing else:
{"kind": "result|note|question|chatter", "house": "", "result": "", "back": "", "words": ""}

kind: result = they are reporting a visit to a house. note = they give a fact about a house without a visit.
question = they ask you something. chatter = talk between teammates that needs nothing from you.
house: the house's number on the list below, as a number. Empty when the message does not say which house.
result: one of the codes below, only for kind result. Empty when no code fits.
back: the date to go back as YYYY-MM-DD, only when the message says to go back, call or try again on a day. Else empty.
words: copied exactly from the message, the few words that tell you the result (or the question). Never change a letter.

Codes:
none = nobody answered. packet = nobody answered and they left a packet, card, note or letter.
talked = they talked to the owner or the owner's husband or wife, with no clear yes or no.
interested = the owner wants an offer, wants to sell or wants to hear more.
not_interested = the owner said no or will not sell.
someone = someone else answered (renter, child, relative, neighbor). vacant = the house is empty.
wrong = they could not find it or it was the wrong house. died = the OWNER has died (not a relative of the owner).
stop = the owner told them never to come back or to stop contact.
When two fit, pick the one that says more about the owner. When you are not sure which house, leave house empty."""


def _ask(system: str, user: str) -> tuple[str, int, int]:
    import anthropic
    model = model_registry.model("door_words")
    client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
    kw = dict(model=model, max_tokens=400, system=system, messages=[{"role": "user", "content": user}])
    off = model_registry.thinking_off(model)
    try:
        msg = client.messages.create(timeout=20, **kw, **({"thinking": off} if off else {}))
    except anthropic.BadRequestError:
        msg = client.messages.create(timeout=20, **dict(kw, max_tokens=2000))
    u = getattr(msg, "usage", None)
    text = "".join(getattr(b, "text", "") for b in msg.content if getattr(b, "type", "") == "text").strip()
    return text, int(getattr(u, "input_tokens", 0) or 0), int(getattr(u, "output_tokens", 0) or 0)


def available() -> bool:
    return bool(ASK or (config.USE_LLM and config.ANTHROPIC_API_KEY))


def _quoted(words: str, message: str) -> bool:
    squash = lambda t: " ".join(re.sub(r"[^a-z0-9' ]", " ", t.lower()).split())  # noqa: E731
    w = squash(words)
    return bool(w) and w in squash(message)


def read(text: str, stops: list[dict], today: date) -> dict | None:
    """{"kind", "house" (a list number or 0), "result", "back" (a date or None)}, or None when it could not
    be read. Every field is checked here; a value that does not hold is dropped, never guessed at."""
    if not available():
        return None
    key = "door:reads:%s" % today.isoformat()
    n = int(store.kv_get(key) or 0)
    if n >= DAILY:
        return None
    store.kv_set(key, str(n + 1))
    houses = "\n".join("%d. %s" % (int(s.get("n") or 0), s.get("street") or "") for s in stops) or "(no list is open)"
    user = "Today is %s.\nThe list:\n%s\n\nThe message:\n%s" % (today.strftime("%A, %Y-%m-%d"), houses, text[:2000])
    try:
        raw, tin, tout = (ASK or _ask)(SYSTEM, user)
    except Exception as exc:  # noqa: BLE001  (unreachable or refused: the caller asks the person instead)
        log.warning("door knock: the message could not be read by the model (%s)", str(exc)[:160])
        return None
    _book(tin, tout)
    m = re.search(r"\{.*\}", raw or "", re.S)
    try:
        got = json.loads(m.group(0)) if m else None
    except ValueError:
        got = None
    if not isinstance(got, dict) or got.get("kind") not in KINDS:
        return None
    out = {"kind": got["kind"], "house": 0, "result": "", "back": None}
    try:
        h = int(str(got.get("house") or "0").strip() or 0)
    except ValueError:
        h = 0
    if any(int(s.get("n") or 0) == h for s in stops):
        out["house"] = h
    if got["kind"] == "result" and got.get("result") in st_mod.RESULTS and _quoted(str(got.get("words") or ""), text):
        out["result"] = got["result"]
    try:
        d = date.fromisoformat(str(got.get("back") or "")[:10])
        if 0 < (d - today).days <= 60:
            out["back"] = d
    except ValueError:
        pass
    return out


def _book(tin: int, tout: int) -> None:
    try:
        p = model_registry.PRICES.get(model_registry.model("door_words")) or model_registry.DEAREST
        store.add_spend(0, (tin * p[0] + tout * p[1]) / 1e6, "door-knock message read")
    except Exception:  # noqa: BLE001  (the ledger is never worth losing a knock over)
        pass
