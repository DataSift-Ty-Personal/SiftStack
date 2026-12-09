"""What each stage of a seller lead is worth to the ads, and which bidding step the account has earned.

Portable: stdlib only. Read by the conversions stage (the values it sends), the ads watch and the ads
review (the step lines), and the budget plan.

Stage values. A conversion's value is the fee times the share of leads at that stage that end in a closed
deal, so Google and Meta learn which clicks become deals, not just which become form fills:
  qualified 6%, appointment 18%, offer 30%, contract 75%, closed 100%
At a $15,000 average fee that is qualified $900, appointment $2,700, offer $4,500, contract $11,250 and
closed $15,000. A business with its own close rates puts them in the profile (ads.stage_close_rates).

The Google bidding ladder (verified 2026-12-07), one primary goal at a time:
  1. under 15 conversions in 30 days: Maximize clicks with a cost per click cap
  2. 15 or more: Maximize conversions on Lead (forms plus calls of 60 seconds or more)
  3. 30 or more: Target cost per lead at the 30-day actual
  4. 30 or more Qualified Lead uploads in 30 days: Qualified Lead as the only primary goal
  5. 15 or more value-bearing conversions near the deal: Maximize conversion value
Move a target 15 to 20% at a time, at most once every 14 days.

Meta: the Conversion leads goal needs instant forms, about 200 leads a month and daily uploads; until then
the campaign optimizes for leads and every stage still goes back.
"""
from __future__ import annotations

STAGES = ("qualified", "appointment", "offer", "contract", "closed")
CLOSE_RATES = {"qualified": 0.06, "appointment": 0.18, "offer": 0.30, "contract": 0.75, "closed": 1.0}
TARGET_MOVE = "move a target 15 to 20% at a time, at most once every 14 days"
META_CONVERSION_LEADS_MIN = 200       # leads a month on instant forms before Conversion leads has enough to learn

STEPS: list[dict] = [
    {"step": 1, "strategy": "Maximize clicks with a cost per click cap", "goal": "Lead",
     "metric": "", "need": 0,
     "why": "under 15 conversions in 30 days Google has too little to bid on, so it buys clicks inside a cap"},
    {"step": 2, "strategy": "Maximize conversions on Lead (forms plus calls of 60 seconds or more)", "goal": "Lead",
     "metric": "conversions_30d", "need": 15,
     "why": "15 conversions in 30 days is enough for Google to bid on the lead itself"},
    {"step": 3, "strategy": "Target cost per lead at the 30-day actual", "goal": "Lead",
     "metric": "conversions_30d", "need": 30,
     "why": "30 conversions in 30 days lets a target hold the cost a lead steady"},
    {"step": 4, "strategy": "Qualified Lead as the only primary goal", "goal": "Qualified Lead",
     "metric": "qualified_30d", "need": 30,
     "why": "30 qualified leads sent back in 30 days lets Google bid on the leads worth calling, not every form"},
    {"step": 5, "strategy": "Maximize conversion value on the stage values", "goal": "the stage values",
     "metric": "value_30d", "need": 15,
     "why": "15 value-bearing conversions near the deal let Google bid for the clicks that become deals"},
]
METRIC_WORDS = {"conversions_30d": "conversions in 30 days", "qualified_30d": "qualified leads sent back in 30 days",
                "value_30d": "value-bearing conversions near the deal (appointment or later) in 30 days"}


def _num(v) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def rates_of(rates: dict | None = None) -> dict[str, float]:
    """CLOSE_RATES with any valid override (a share above 0 and at most 1) laid over it."""
    out = dict(CLOSE_RATES)
    for k, v in (rates or {}).items():
        r = _num(v)
        if k in out and 0 < r <= 1:
            out[k] = r
    return out


def stage_values(fee: float, rates: dict | None = None) -> dict[str, float]:
    """Each stage's value: the fee times its close rate, to the dollar. {} with no fee."""
    f = _num(fee)
    if f <= 0:
        return {}
    return {stage: float(round(f * rate)) for stage, rate in rates_of(rates).items()}


def _step(n: int) -> dict:
    return STEPS[max(1, min(5, n)) - 1]


def google_step(counts: dict) -> dict:
    """The step the account has earned and what unlocks the next.
    counts: conversions_30d (all conversions in 30 days), qualified_30d (Qualified Lead uploads in 30 days),
    value_30d (value-bearing conversions near the deal in 30 days), cpa_30d (the 30-day cost a conversion).
    Returns {"step", "strategy", "next", "unlock", "have", "need"} plus "rule" (how far a target may move)."""
    c = counts or {}
    conv = int(_num(c.get("conversions_30d")))
    qual = int(_num(c.get("qualified_30d")))
    val = int(_num(c.get("value_30d")))
    cpa = _num(c.get("cpa_30d"))
    step = 1
    if conv >= 15:
        step = 2
    if conv >= 30:
        step = 3
    if qual >= 30:
        step = max(step, 4)
    if step >= 4 and val >= 15:
        step = 5
    have_of = {"conversions_30d": conv, "qualified_30d": qual, "value_30d": val}
    cur = _step(step)
    strategy = cur["strategy"]
    if step == 3 and cpa > 0:
        strategy = "Target cost per lead at $%s (the 30-day actual)" % "{:,.0f}".format(cpa)
    if step >= 5:
        nxt, have, need, unlock = "", val, 15, ""
    else:
        n = _step(step + 1)
        have, need = have_of[n["metric"]], int(n["need"])
        nxt = n["strategy"]
        unlock = "%d %s (%d so far)" % (need, METRIC_WORDS[n["metric"]], have)
    return {"step": step, "strategy": strategy, "next": nxt, "unlock": unlock, "have": int(have), "need": need,
            "goal": cur["goal"], "rule": TARGET_MOVE if step >= 3 else ""}


def google_line(counts: dict) -> str:
    """The step in one plain line for a report."""
    g = google_step(counts)
    if not g["next"]:
        return "Google bidding: step 5 of 5, %s. Keep it there; %s." % (g["strategy"], TARGET_MOVE)
    return "Google bidding: step %d of 5, %s. Next: %s, at %s." % (g["step"], g["strategy"], g["next"], g["unlock"])


def meta_goal(counts: dict) -> dict:
    """The Meta goal the lead volume supports. counts: leads_30d, instant_form (true when the campaign runs
    Meta's own lead form). Returns {"goal", "next", "unlock"}."""
    c = counts or {}
    leads = int(_num(c.get("leads_30d")))
    instant = bool(c.get("instant_form"))
    if instant and leads >= META_CONVERSION_LEADS_MIN:
        return {"goal": "Conversion leads (Meta bids on the qualified stages sent back)", "next": "",
                "unlock": "", "have": leads, "need": META_CONVERSION_LEADS_MIN}
    if not instant:
        unlock = "Meta's instant form; with a website form keep optimizing for leads and send every stage back"
    else:
        unlock = ("about %d leads a month on the instant form (%d in 30 days); keep sending every stage daily"
                  % (META_CONVERSION_LEADS_MIN, leads))
    return {"goal": "Leads", "next": "Conversion leads", "unlock": unlock, "have": leads,
            "need": META_CONVERSION_LEADS_MIN}


def meta_line(counts: dict) -> str:
    """'Meta goal: Leads. Conversion leads needs about 200 leads a month on the instant form (57 in 30 days);
    keep sending every stage daily.'"""
    m = meta_goal(counts)
    if not m["next"]:
        return "Meta goal: %s." % m["goal"]
    return "Meta goal: %s. %s needs %s." % (m["goal"], m["next"], m["unlock"])
