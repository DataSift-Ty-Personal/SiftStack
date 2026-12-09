"""Google Ads spend as a KPI source: dollars by day and campaign from the install's own account
(inbound/gads.py), so the KPI tracker can put cost per lead, appointment and contract beside the leads.

One event per campaign per day, kind spend, tool google_ads. A day has no time, so the event sits at noon on
the business clock (exact False) and lands in that day whatever window reads it; its id is the day and the
campaign, so a re-read of the same day folds into the same act (Google settles a day's cost over the next day
or two, and the later read wins).

Settings on the connection (cli.py kpisources connect google_ads google_ads --tool google_ads):
  customer_id   the ads account, when it is not the profile's ads.google_customer_id
  source        api (the default: read Google Ads) or snapshots (read only the daily snapshots the
                inbound_ads_watch stage keeps, no request to Google)
Keys stay in the environment (GOOGLE_ADS_DEVELOPER_TOKEN and the INBOUND_GOOGLE_* sign-in), never in a
connection's settings.
"""
from __future__ import annotations

import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from . import Adapter, Batch, Event, Provides, setting

SRC = Path(__file__).resolve().parents[2]
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

TOOL = "google_ads"


def _zone() -> ZoneInfo:
    try:
        return ZoneInfo(setting("AGENTS_KPI_TZ", "America/New_York"))
    except Exception:  # noqa: BLE001
        return ZoneInfo("America/New_York")


def noon(day: str) -> datetime:
    d = datetime.strptime(day, "%Y-%m-%d")
    return datetime(d.year, d.month, d.day, 12, 0, tzinfo=_zone()).astimezone(timezone.utc)


def _days(since: datetime, until: datetime) -> tuple[str, str]:
    z = _zone()
    return since.astimezone(z).date().isoformat(), (until.astimezone(z) - timedelta(seconds=1)).date().isoformat()


class GoogleAdsSpend(Adapter):
    id = "google_ads"
    tool = TOOL
    provides = (Provides("spend", "oauth", frozenset({"amount", "campaign"}), latency="daily", backfill_days=90),)
    terms_note = ""

    def settings_problems(self, settings: dict) -> list:
        out = []
        cid = str(settings.get("customer_id") or "")
        if cid and len(re.sub(r"\D", "", cid)) != 10:
            out.append("customer_id is the ten-digit Google Ads account id (123-456-7890)")
        if settings.get("source", "api") not in ("api", "snapshots"):
            out.append("source is api or snapshots")
        return out

    def _ads(self, conn: dict):
        from inbound import gads, profile
        cid = (conn.get("settings") or {}).get("customer_id")
        if gads.CLIENT is not None:
            return gads.CLIENT
        return gads.Ads(customer=cid or None, profile=profile.load())

    def check(self, conn: dict) -> list:
        """Read only: does the sign-in reach the account? Sends and writes nothing."""
        if (conn.get("settings") or {}).get("source") == "snapshots":
            return []
        from inbound import gads
        ads = self._ads(conn)
        if not ads.ready():
            return ["Google Ads is not connected (missing: %s)" % ", ".join(ads.missing())]
        h = gads.health(ads)
        return [] if h.get("ok") else [h.get("why") or "Google Ads did not answer"]

    def pull(self, conn: dict, since: datetime, until: datetime, kinds: tuple, now: datetime | None = None) -> Batch:
        b = Batch()
        if "spend" not in kinds:
            return b
        start, end = _days(since, until)
        rows: list[dict] = []
        if (conn.get("settings") or {}).get("source") == "snapshots":
            from inbound import history
            for snap in history.snapshots("google_ads", start):
                if snap["day"] > end:
                    continue
                for c in snap.get("campaigns") or []:
                    rows.append({"day": snap["day"], "campaign_id": str(c.get("id") or ""), "campaign": c.get("name", ""),
                                 "cost": float(c.get("spend") or 0)})
            b.notes.append("read from the daily snapshots the ads watch keeps")
        else:
            from inbound import gads
            ads = self._ads(conn)
            if not ads.ready():
                b.problems.append("Google Ads is not connected (missing: %s)" % ", ".join(ads.missing()))
                b.complete = False
                return b
            try:
                rows = gads.campaign_report(ads, start, end)
            except gads.AdsError as exc:
                b.problems.append("Google Ads could not be read (%s)" % str(exc)[:160])
                b.complete = False
                return b
        newest = None
        for r in rows:
            if not r.get("day") or float(r.get("cost") or 0) <= 0:
                continue
            at = noon(r["day"])
            newest = max(newest, at) if newest else at
            b.events.append(Event(kind="spend", at=at, source=conn["id"], source_id="gads:%s:%s" % (r["day"], r.get("campaign_id") or r.get("campaign")),
                                  tool=TOOL, amount=round(float(r["cost"]), 2), campaign=str(r.get("campaign") or "")[:80],
                                  exact=False, outcome="google ads spend"))
        b.last_at = newest
        b.through = until
        return b


ADAPTER = GoogleAdsSpend()
