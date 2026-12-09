"""Drafts for the inbound team, written by a model and held to the compliance rules in code.

Every draft goes: model -> the free cleanup (dashes out) -> compliance.check for its channel. A draft
with a BLOCK finding is sent back once with the findings named; if it still fails, the caller's template
(or nothing) is used and the findings are returned, so a person sees why. The model never decides what
is allowed: the rules do.

The model is the registry's "inbound_drafts" job (src/model_registry.py). No key, or INBOUND_DRAFTS=off,
means templates only; nothing is guessed.

Every prompt carries the house rules, then the part of the business brief that fits the job
(inbound/brief.text_for, chosen from the channel), then the caller's own instructions. A brief that cannot be
read adds nothing and never stops a draft.
"""
from __future__ import annotations

import json
import os
import re

try:
    import model_registry
except ImportError:                  # pragma: no cover (a skill folder without the registry)
    model_registry = None            # type: ignore

from . import compliance, textrules

ASK = None          # tests set a fake: ASK(system, user) -> (text, tokens_in, tokens_out)


def enabled() -> bool:
    if ASK:
        return True
    return ((os.environ.get("INBOUND_DRAFTS") or "on").lower() != "off" and model_registry is not None
            and bool(os.environ.get("ANTHROPIC_API_KEY")))


def _model() -> str:
    """The registry's model for the job; there is deliberately no fallback id here (the one-model-file
    rule), so without the registry drafting is off and the templates stand."""
    return model_registry.model("inbound_drafts")


def _ask_claude(system: str, user: str, max_tokens: int = 1500) -> tuple[str, int, int]:
    import anthropic
    client = anthropic.Anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY", ""))
    model = _model()
    base = dict(model=model, system=system, messages=[{"role": "user", "content": user}])
    off = model_registry.thinking_off(model) if model_registry else None
    try:
        msg = client.messages.create(max_tokens=max_tokens, **({"thinking": off} if off else {}), **base)
    except anthropic.BadRequestError:
        msg = client.messages.create(max_tokens=max_tokens * 3, **base)
    u = getattr(msg, "usage", None)
    tin, tout = int(getattr(u, "input_tokens", 0) or 0), int(getattr(u, "output_tokens", 0) or 0)
    if getattr(msg, "stop_reason", "") in ("refusal", "max_tokens"):
        return "", tin, tout
    text = "".join(getattr(b, "text", "") for b in msg.content if getattr(b, "type", "") == "text").strip()
    return text, tin, tout


def cost(tin: int, tout: int) -> float:
    if not model_registry:
        return 0.0
    p_in, p_out = model_registry.price(_model())[:2]
    return (tin * p_in + tout * p_out) / 1e6


HOUSE = """House rules for every word you write:
- Plain, warm, local, fifth-grade reading level. Complete sentences, no fragments, no hype.
- Never use the em dash or en dash; use commas, periods, colons or parentheses.
- Never write: opportunity, solution, reach out, seamless, unleash, elevate, leverage, utilize, streamline,
  robust, tailored, no obligation, act now, limited time, top dollar, highest price, guaranteed offer.
- Never say the reader is in a hard situation (no "behind on payments?", "facing foreclosure?",
  "inherited a house?", "going through a divorce?"). Describe what the company does instead.
- Never offer to stop or delay a foreclosure. Never claim to be a person or an AI.
- No emoji, no ALL CAPS, no exclamation marks in headlines, no prices or dollar figures.
- Only state facts you were given; never invent a number, a review, a name or a result."""

# The brief's purpose for each copy channel (inbound/brief.text_for); anything else gets the general block.
PURPOSE_BY_CHANNEL = {
    "gbp_post": "gbp", "gbp_description": "gbp", "review_reply": "review", "review_request": "review",
    "email": "email", "email_subject": "email", "sms": "email", "google_ad": "ad", "meta_ad": "ad",
    "meta_headline": "ad", "landing_page": "page", "video_title": "video",
}


def purpose_of(channel: str) -> str:
    return PURPOSE_BY_CHANNEL.get(str(channel or ""), "general")


def brief_block(purpose: str = "general") -> str:
    """The brief's block for a prompt, with the blank line before it, or '' (no brief, or it failed to load)."""
    try:
        from . import brief
        text = brief.text_for(purpose or "general")
    except Exception:  # noqa: BLE001  (a broken brief never stops a draft)
        return ""
    return ("\n\n" + text) if text else ""


def draft(system: str, user: str, channel: str, *, facts: dict | None = None, extra: dict | None = None,
          fallback: str = "", max_tokens: int = 1500) -> dict:
    """One compliant draft for a channel: {'text', 'source' (model|template|none), 'findings',
    'usd'}. A model draft that still blocks after one redraft is replaced by the fallback."""
    if not enabled():
        return _fallback(fallback, channel, facts, extra, "drafting is off or no model key")
    ask = ASK or _ask_claude
    usd = 0.0
    prompt = user
    findings: list = []
    full = HOUSE + brief_block(purpose_of(channel)) + "\n\n" + system
    for attempt in range(2):
        try:
            text, tin, tout = ask(full, prompt) if ASK else ask(full, prompt, max_tokens)
        except Exception as exc:  # noqa: BLE001  (a model failure never stops a stage; the template stands)
            return _fallback(fallback, channel, facts, extra, "the model call failed: %s" % str(exc)[:100], usd)
        usd += cost(tin, tout)
        text = textrules.clean((text or "").strip().strip('"'))
        findings = compliance.check(text, channel, facts=facts, extra=extra)
        if text and not compliance.blocking(findings):
            return {"text": text, "source": "model", "findings": [str(f) for f in findings], "usd": round(usd, 5)}
        prompt = (user + "\n\nYour last draft broke these rules; write it again without them:\n- "
                  + "\n- ".join(str(f) for f in compliance.blocking(findings)) + "\n\nLast draft:\n" + text)
    return _fallback(fallback, channel, facts, extra, "the model's drafts kept breaking the rules", usd, findings)


def _fallback(text: str, channel: str, facts, extra, why: str, usd: float = 0.0, model_findings=None) -> dict:
    if not text:
        return {"text": "", "source": "none", "findings": [str(f) for f in (model_findings or [])], "why": why,
                "usd": round(usd, 5)}
    f = compliance.check(text, channel, facts=facts, extra=extra)
    return {"text": text, "source": "template", "findings": [str(x) for x in f], "why": why, "usd": round(usd, 5)}


def draft_json(system: str, user: str, *, max_tokens: int = 3000, purpose: str = "") -> tuple[dict | list | None, float]:
    """A structured draft (an ad set, a content calendar). Returns (parsed JSON or None, usd). The caller
    checks every string inside with compliance before it is used. purpose picks the brief's block (general
    when not given)."""
    if not enabled():
        return None, 0.0
    ask = ASK or _ask_claude
    full = HOUSE + brief_block(purpose or "general") + "\n\n" + system + "\nReturn JSON only, no prose."
    try:
        raw, tin, tout = ask(full, user) if ASK else ask(full, user, max_tokens)
    except Exception:  # noqa: BLE001
        return None, 0.0
    m = re.search(r"(\{.*\}|\[.*\])", raw or "", re.S)
    if not m:
        return None, cost(tin, tout)
    try:
        return json.loads(m.group(1)), cost(tin, tout)
    except ValueError:
        return None, cost(tin, tout)
