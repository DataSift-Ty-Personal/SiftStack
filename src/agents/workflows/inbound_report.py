"""inbound_report: the inbound scoreboard for a period (Nova's workflow).

Leads by channel from the inbound history (a Business Profile call apart from a web visit, organic search,
an AI referral, Bing or Apple Maps, a directory, YouTube, a referral, beside the paid channels), the ad
spend Penn's daily ads watch keeps, cost per lead, appointment, contract and deal, speed to lead, and the
trends the history holds for the rank grids, the reviews and site health, with what changed on the period
before and what to do next. Beside them: each paid channel's figures against what's normal for a market this
size (a verdict only past 20 leads), leads and qualified leads by seller avatar with the spend an ad set or ad
group name ties to each, the junk share from the intake's quality check against the 15% normal, and the
newest lead month old enough (120 days) to read as a cohort. The same report the weekly stage posts
(agents/autopilot/inbound_nova.py), for any period, with the full channel table, the avatar table and the
normal ranges as files.

Read only and free: it reads the inbound history, the call log copy and at most a capped number of the
leads' records (for their stage), and writes nothing to the account.
"""
from __future__ import annotations

from datetime import datetime

from .. import config, slack, store

CRM = None              # the selftest injects a fake; otherwise the budgeted Open API key client, when the box has a key
NOW = None              # the selftest pins the clock; otherwise the report ends now
NAME = "inbound_report"


def _folder(task: dict):
    d = config.RUNS_DIR / ("%s-%d" % (NAME, int(task["id"])))
    (d / "files").mkdir(parents=True, exist_ok=True)
    return d


def run(task: dict) -> dict:
    from ..autopilot import inbound_nova as nova
    inputs = store.payload_of(task).get("inputs") or {}
    days = nova.period_days(inputs.get("period"), 7)
    folder = _folder(task)
    crm = nova.crm_or_none(CRM)
    rep = nova.build_report(days, now=NOW, crm=crm, pol=nova.policy_or_none(), max_reads=80)
    stem = "Inbound_Report_%dd_%s" % (days, datetime.now().strftime("%Y%m%d"))
    nova.write_csv(folder / "files" / ("%s.csv" % stem), rep["rows"])
    (folder / "files" / ("%s.md" % stem)).write_text(nova.report_markdown(rep, "Inbound scoreboard, last %d days" % days),
                                                     encoding="utf-8")
    notes = [] if crm is not None else ["DataSift is not connected on this box, so every lead counts as a lead only "
                                        "(no appointments or contracts read)"]
    return {"ok": True, "days": days, "head": rep["head"], "lines": rep["lines"], "problems": rep["problems"],
            "notes": notes, "leads": rep["leads"], "spend": rep["spend"], "files": ["%s.csv" % stem, "%s.md" % stem],
            "run_dir": str(folder)}


def render(task: dict, result: dict) -> str:
    lines = [result.get("head") or "Inbound scoreboard."] + list(result.get("lines") or [])
    for n in result.get("notes") or []:
        lines.append("Note: %s." % n)
    for p in (result.get("problems") or [])[:3]:
        lines.append("Problem: %s." % p.rstrip("."))
    links = [(n, slack.file_url(task["id"], n)) for n in result.get("files") or []]
    shown = [("%s: %s" % (n, u)) if u else n for n, u in links]
    if shown:
        lines.append("Every channel, in full: " + "; ".join(shown))
    return "\n".join(lines)
