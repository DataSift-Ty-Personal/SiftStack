"""AI answer visibility, weekly (stage kind `aivisibility`, Scout): 10 to 25 seller questions asked of Google's AI
Mode (through SerpApi) and of a model that searches the web live (through OpenRouter), and whether the business is
named (inbound/aivis.py).

The questions come from the avatars (aivis' question bank) and the keyword map's question rows (builder H's
inbound.fanout.load_map(), when the map exists). Each model answers once a week by default (runs 1), Google's AI
Mode once a question. An answer that links our site is counted apart from one that only names us; an answer that
names us is checked against the profile (the phone, the place, what we do), each wrong fact a finding with the
answer's own words; every question no engine names us in goes to the content plan as a content gap
(history.add_draft("content_gap", ...), one open draft a question); every page the answers cite is kept in the
week's snapshot, where the link prospect sweep reads it.

Plan mode says what it would ask and what it would cost, and asks nothing. Live, it asks, keeps the week's result in
the inbound history, and reports against the last check. It writes nothing to any account. The business name never
goes into a prompt.
"""
from __future__ import annotations

import difflib
import os

KNOWN = {"runs", "prompts", "max_usd", "usd_per_answer", "keyword_questions"}
DEFAULT_RUNS, DEFAULT_PROMPTS = 1, 10


def _engines() -> list[str]:
    """Google's AI Mode when the install has a SerpApi key, the web-searching model when it has an
    OpenRouter key; either alone is a smaller check, neither is none."""
    import model_registry
    out = []
    if os.environ.get("SERPAPI_KEY"):
        out.append("google_ai_mode")
    if os.environ.get("OPENROUTER_API_KEY"):
        out.append(model_registry.model("ai_visibility"))
    return out


def _competitors() -> list[str]:
    """The names the last rank grid saw on the map, so the answers can be read for them."""
    from inbound import history, profile
    p = profile.load()
    kws = ((p.get("keywords") or {}).get("core") or [])[:2]
    names: list[str] = []
    for kw in kws:
        g = history.last_grid(kw)
        if g:
            names += [v.get("name", "") for v in (g.get("places") or {}).values()]
    return sorted({n for n in names if n})[:30]


def _questions() -> list[dict]:
    """The keyword map's question rows (builder H's inbound.fanout.load_map(), intent "question", not skipped), the
    highest priority and volume first; [] before the keyword map exists."""
    try:
        from inbound import fanout
        rows = [r for r in fanout.load_map() or []
                if isinstance(r, dict) and r.get("intent") == "question" and r.get("status") != "skip"]
    except Exception:  # noqa: BLE001  (no keyword map module or no map yet: the avatars' questions stand alone)
        return []
    rows.sort(key=lambda r: (-(r.get("priority") or 0), -(r.get("volume") or 0), str(r.get("keyword") or "")))
    return rows[:20]


def _brief_facts() -> list[str]:
    """The business brief's facts (builder H's inbound.brief.facts()), read by the fact check for any phone they
    give; [] before the brief exists."""
    try:
        from inbound import brief
        return [str(f) for f in brief.facts() or []]
    except Exception:  # noqa: BLE001
        return []


def ai_mode_usd() -> float:
    from inbound import serp
    try:
        return float(os.environ.get("SERPAPI_USD") or serp.USD_PER_SEARCH)
    except ValueError:
        return serp.USD_PER_SEARCH


def settings(st) -> dict:
    get = (lambda k, d: st.get(k, d)) if st is not None and hasattr(st, "get") else (lambda k, d: d)
    return {"runs": int(get("runs", DEFAULT_RUNS)), "prompts": int(get("prompts", DEFAULT_PROMPTS)),
            "usd_per_answer": float(get("usd_per_answer", 0.02)), "max_usd": get("max_usd", None),
            "keyword_questions": bool(get("keyword_questions", True))}


def run_aivisibility(ctx) -> None:
    from inbound import aivis, history, profile
    p = profile.load()
    if not (p.get("business") or {}).get("name"):
        ctx.out.problem("the inbound business profile does not exist yet (team/inbound_profile.example.json shows the keys)")
        return
    if profile.is_example(p):
        ctx.out.problem("the inbound business profile is still the invented example; a real one does not exist yet")
        return
    engines = _engines()
    if not engines:
        ctx.out.problem("there is no SERPAPI_KEY or OPENROUTER_API_KEY, so the AI answer check has no way to ask")
        return
    st = settings(ctx.stage)
    runs = st["runs"]
    qs = _questions() if st["keyword_questions"] else []
    rows = aivis.prompt_rows(p, st["prompts"], questions=qs)
    n = aivis.answers_planned(engines, runs, len(rows))
    est = aivis.estimate(engines, runs, len(rows), model_usd=st["usd_per_answer"], ai_mode_usd=ai_mode_usd())
    ctx.out.found = n
    if not ctx.live:
        ctx.reserve(est)
        ctx.out.head = "Would ask %d seller questions of %s (%d answers, about $%.2f)." % (
            len(rows), " and ".join(aivis.engine_label(e) for e in engines), n, est)
        for r in rows:
            ctx.out.line(r["prompt"])
        return
    ok, why = ctx.budget(est)
    if not ok:
        ctx.out.problem("the AI answer check waits: %s" % why)
        return
    ctx.reserve(est)
    cap = float(st["max_usd"]) if st["max_usd"] is not None else max(round(est * 1.5, 2), 0.5)
    res = aivis.run(p, engines, runs=runs, limit=st["prompts"], competitors=_competitors(), max_usd=cap,
                    questions=qs, brief_facts=_brief_facts())
    ctx.settle(est, float(res.get("usd") or 0), "AI answer visibility")
    day = ctx.now.strftime("%Y-%m-%d")
    before = history.snapshots("aivis")
    history.snapshot("aivis", day, res["summary"])
    s = res["summary"]
    made, kept = aivis.draft_content_gaps(s.get("gaps") or [], history)
    ctx.out.acted = s["answers"]
    last = next((b for b in reversed(before) if b.get("day") != day), None)
    delta = ""
    if last and last.get("answers"):
        delta = " (was %.0f%% on %s)" % (float(last.get("share") or 0), last.get("day"))
    ctx.out.head = "AI answers name us in %d of %d (%.0f%%)%s: %s." % (s["named"], s["answers"], s["share"], delta, s["verdict"])
    for ln in aivis.lines(res)[1:]:
        ctx.out.line(ln)
    if s.get("gaps"):
        ctx.out.line("Content gaps handed to the content plan: %d new, %d already open." % (made, kept))
    for f in (s.get("findings") or [])[:3]:
        # The problem names the fact and the engine only (the board sorts a problem by its words, and an answer's
        # own words must not read as our code failing); the quote is a line (aivis.lines above).
        ctx.out.problem("An AI answer states a wrong %s about us (%s); for a person to correct where the answers read "
                        "it, if possible" % (f["fact"], f.get("engine") or "an engine"))
    if s["errors"]:
        ctx.out.problem("could not get %d of the AI answers (an engine refused or timed out)" % s["errors"])


def block_problems(st) -> list[str]:
    sid = getattr(st, "id", "") or "this stage"
    out = []
    params = getattr(st, "params", None) or {}
    for k in params:
        if k not in KNOWN:
            near = difflib.get_close_matches(k, sorted(KNOWN), n=1, cutoff=0.8)
            if near:
                out.append("stage %s: %r is not a setting; did you mean %s?" % (sid, k, near[0]))
    for k, hi in (("runs", 5), ("prompts", 25)):
        v = params.get(k)
        if v is not None and (isinstance(v, bool) or not isinstance(v, int) or v < 1 or v > hi):
            out.append("stage %s: %s must be a whole number from 1 to %d" % (sid, k, hi))
    v = params.get("keyword_questions")
    if v is not None and not isinstance(v, bool):
        out.append("stage %s: keyword_questions must be true or false" % sid)
    return out
