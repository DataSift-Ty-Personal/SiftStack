"""visual_distress: DataSift's Visual Distress model on a list, a tag or one house, quoted first.

Atlas's workflow (team/roster.yaml, spend class `paid`: DataSift charges each record a run takes, so
the employee shows the quote and the operator approves the exact count). The engine is
src/visual_distress_api.py, the same code the command line, the autopilot stage and the community
skill run, here riding the brain's budgeted DataSift client.

Inputs:
  address         one house: its score, the parts that drove it, the photo date and the Street View
                  link (a read, never a run)
  list, tag       the records to score or read, by title
  approved_count  the record count the operator approved from this workflow's own quote; 0 (the
                  default) asks for the quote only
  top             how many of the highest scores the reply names (default 10)

The order of every run, and why:
  1. The plan: the records the list or tag holds (single family), minus everything DataSift analysed
     in the last 365 days, scored or not, so nothing is paid for twice.
  2. The quote (estimate and dry_run together: nothing charged, no activity). A job the quote
     prices short is refused before anything runs.
  3. Nothing is scored unless this task may spend (config.task_live) and the approved count equals
     the quote's count. Approved 0 is how the operator learns the count to approve.
  4. Each job carries expected_count, so DataSift itself refuses a selection that changed. The jobs
     are queued, not waited on (a big list is several jobs, and the people lane must not sit on
     them); the reply says how many started and when to ask again.
  5. With nothing left to score, the reply is the read: the scores read back, the full result for
     the top ones, and the ranked CSV and workbook.

Nothing here texts, calls or mails anyone, and no reply ever describes a house's condition to a
seller: the score is for the team.
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

from .. import config, store

SRC = Path(__file__).resolve().parents[2]
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import visual_distress_api as vd  # noqa: E402

API = None      # the selftest injects a fake engine client; otherwise the brain's budgeted client
NAME = "visual_distress"


def _api():
    if API is not None:
        return API
    from ..autopilot.crm import CRM  # noqa: PLC0415
    from ..autopilot.visualdistress import client_on  # noqa: PLC0415
    return client_on(CRM())


def _folder(task: dict) -> Path:
    d = config.RUNS_DIR / ("%s-%d" % (NAME, int(task["id"])))
    (d / "files").mkdir(parents=True, exist_ok=True)
    return d


def _int(v, default: int) -> int:
    try:
        return int(float(str(v if v not in (None, "") else default).replace(",", "")))
    except ValueError:
        return default


def _say(*_a) -> None:
    return None


def _top(n: int) -> list[dict]:
    rows = (vd._load(vd.OUT / "scores.json", {}) or {}).get("rows") or []
    out = []
    for r in rows[:n]:
        f = r.get("full") or {}
        out.append({"score": r.get("score"), "band": r.get("band"), "address": r.get("address"),
                    "why": vd.reasons(f), "flags": vd.flags(f), "photo_date": f.get("photo_date"),
                    "link": vd.RECORD_LINK % r["uuid"],
                    "street_view": (vd.PANO_LINK % f["pano_id"]) if f.get("pano_id") else ""})
    return out


def _report_files(folder: Path, summary: dict) -> list[str]:
    names = []
    for key in ("csv", "xlsx"):
        src = summary.get(key)
        if src and Path(src).is_file():
            dst = folder / "files" / Path(src).name
            shutil.copyfile(src, dst)
            names.append(dst.name)
    return names


def run(task: dict) -> dict:
    inputs = store.payload_of(task).get("inputs") or {}
    folder = _folder(task)
    vd.OUT = Path(config.DATA_DIR) / NAME          # the ledger and caches live on the volume
    live = config.task_live(task)
    approved = _int(inputs.get("approved_count"), 0)
    top = max(1, min(25, _int(inputs.get("top"), 10)))
    base = {"run_dir": str(folder), "live": live, "approved": approved, "files": []}
    api = _api()
    address = str(inputs.get("address") or "").strip()
    try:
        if address:
            got = vd.phase_record(api, address=address, say=_say)
            return dict(base, ok=True, mode="record", record=got)
        lists = [str(inputs.get("list")).strip()] if inputs.get("list") else []
        tags = [str(inputs.get("tag")).strip()] if inputs.get("tag") else []
        if not (lists or tags):
            return dict(base, ok=False, mode="refused", problem="name a list or a tag to score, or an address to read")
        sel = vd.Selection(lists=lists, tags=tags)
        q = vd.phase_quote(api, sel, say=_say)
        base.update(selection=q["selection"], quote={k: q[k] for k in (
            "records", "already_scored", "analysed_recently", "to_score", "jobs", "cost", "cost_per_record",
            "balance", "estimated_minutes")})
        if q["to_score"] and (approved <= 0 or not live):
            return dict(base, ok=True, mode="quote")
        if q["to_score"]:
            # Queued, not waited on: a big list is several DataSift jobs, and the people lane must not
            # sit on them. Ask again once they finish and the reply is the read.
            ran = vd.phase_run(api, sel, approve=approved, max_usd=float(q["cost"] or 0), wait=False, say=_say)
            return dict(base, ok=True, mode="started", run=ran)
        vd.phase_collect(api, sel, full=max(top, 25), say=_say)
        summary = vd.phase_report(sel, say=_say)
        base["files"] = _report_files(folder, summary)
        base.update(summary={k: summary.get(k) for k in ("records", "bands", "p50", "p75", "p90", "full", "flagged")},
                    top=_top(top))
        return dict(base, ok=True, mode="scored" if q["to_score"] else "read")
    except vd.Refused as exc:
        return dict(base, ok=False, mode="refused", problem=str(exc))


def render(task: dict, result: dict) -> str:
    mode = result.get("mode")
    if mode == "refused" or not result.get("ok"):
        return "Visual Distress refused: %s." % str(result.get("problem") or "no reason given").rstrip(".")
    if mode == "record":
        r = result.get("record") or {}
        if r.get("score") is None:
            return ("That house has no Visual Distress score yet. Score it with a list or tag it is on, so it rides "
                    "in a batch: DataSift asks for 20 or more records a job.")
        full = r.get("full") or {}
        parts = ["Visual Distress %s (%s)." % (r.get("score"), r.get("band"))]
        if r.get("reasons"):
            parts.append("Driven by: %s." % ", ".join(r["reasons"]))
        if full.get("photo_date"):
            parts.append("Street View photo from %s." % str(full["photo_date"])[:7])
        if r.get("flags"):
            parts.append("Check it by eye: %s." % "; ".join(r["flags"]))
        if full.get("pano_id"):
            parts.append("Photo: %s" % (vd.PANO_LINK % full["pano_id"]))
        parts.append("Record: %s" % r.get("link"))
        return "\n".join(parts)
    q = result.get("quote") or {}
    head = ("Visual Distress for %s: %d single-family records, %d already scored, %d analysed in the last year." % (
        result.get("selection") or "that selection", q.get("records", 0), q.get("already_scored", 0),
        q.get("analysed_recently", 0)))
    if mode == "quote":
        why = ("This box is not live for Slack asks, so nothing was scored." if result.get("approved", 0) > 0
               else "Nothing was scored.")
        return ("%s Scoring the other %d costs %s (%s a record) and takes up to %.0f minutes. %s To run it, approve "
                "%d records and ask again with that count, or run: python src/visual_distress_api.py run --commit "
                "--approve %d" % (head, q.get("to_score", 0), vd.money(q.get("cost")), vd.money(q.get("cost_per_record")),
                                  q.get("estimated_minutes") or 0, why, q.get("to_score", 0), q.get("to_score", 0)))
    if mode == "started":
        ran = result.get("run") or {}
        jobs = len(ran.get("jobs") or [])
        return ("%s Started scoring %d records in %d DataSift job%s, %s (up to %.0f minutes). Ask again once they "
                "finish and I'll send the ranked list with photo dates and Street View links." % (
                    head, ran.get("to_score", 0), jobs, "" if jobs == 1 else "s", vd.money(ran.get("cost")),
                    q.get("estimated_minutes") or 0))
    s = result.get("summary") or {}
    bands = s.get("bands") or {}
    lines = [head,
             "Bands: " + ", ".join("%s %d" % (k, v) for k, v in bands.items()) +
             (". Your top tenth starts at %s." % s.get("p90") if s.get("p90") is not None else ".")]
    for i, t in enumerate(result.get("top") or [], 1):
        bits = ["%d. %s: %s" % (i, t.get("address") or "a record", t.get("score"))]
        if t.get("why"):
            bits.append("(%s)" % ", ".join(t["why"]))
        if t.get("flags"):
            bits.append("check: %s" % "; ".join(t["flags"]))
        bits.append(t.get("link") or "")
        lines.append(" ".join(b for b in bits if b))
    if result.get("files"):
        lines.append("The ranked list with photo dates and Street View links is attached.")
    return "\n".join(lines)
