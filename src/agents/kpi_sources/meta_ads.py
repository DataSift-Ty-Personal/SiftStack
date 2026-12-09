"""Meta ads spend as a KPI source: dollars by day and campaign from the install's own ad account
(inbound/meta.py), beside the leads, so the KPI tracker can put a cost on each one.

One event per campaign per day, kind spend, tool meta_ads, at noon on the business clock (exact False); its
id is the day and the campaign, so a re-read folds into the same act.

Settings on the connection (cli.py kpisources connect meta_ads meta_ads --tool meta_ads):
  ad_account    the ad account ('act_123'), when it is not the profile's ads.meta_ad_account
  source        api (the default: read the Graph API) or snapshots (the daily snapshots the inbound_ads_watch
                stage keeps, no request to Meta)
The token stays in the environment (META_ACCESS_TOKEN), never in a connection's settings.
"""
from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

from . import Adapter, Batch, Event, Provides
from .google_ads import _days, noon

SRC = Path(__file__).resolve().parents[2]
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

TOOL = "meta_ads"


class MetaAdsSpend(Adapter):
    id = "meta_ads"
    tool = TOOL
    provides = (Provides("spend", "api_key", frozenset({"amount", "campaign"}), latency="daily", backfill_days=90),)

    def settings_problems(self, settings: dict) -> list:
        out = []
        acct = str(settings.get("ad_account") or "")
        if acct and not acct.replace("act_", "").isdigit():
            out.append("ad_account is the ad account's number, written act_123 or 123")
        if settings.get("source", "api") not in ("api", "snapshots"):
            out.append("source is api or snapshots")
        return out

    def _account(self, conn: dict) -> str:
        from inbound import meta, profile
        return meta.account_id((conn.get("settings") or {}).get("ad_account")
                               or (profile.load().get("ads") or {}).get("meta_ad_account"))

    def check(self, conn: dict) -> list:
        """Read only: is the token alive and does it reach the ad account?"""
        if (conn.get("settings") or {}).get("source") == "snapshots":
            return []
        from inbound import meta
        g = meta.client()
        th = meta.token_health(g)
        if not th.get("ok"):
            return [th.get("why") or "the Meta token does not work"]
        if not self._account(conn):
            return ["no Meta ad account is named (the profile's ads.meta_ad_account or the connection's ad_account)"]
        return []

    def pull(self, conn: dict, since: datetime, until: datetime, kinds: tuple, now: datetime | None = None) -> Batch:
        b = Batch()
        if "spend" not in kinds:
            return b
        start, end = _days(since, until)
        rows: list[dict] = []
        if (conn.get("settings") or {}).get("source") == "snapshots":
            from inbound import history
            for snap in history.snapshots("meta", start):
                if snap["day"] > end:
                    continue
                for c in snap.get("campaigns") or []:
                    rows.append({"day": snap["day"], "campaign_id": str(c.get("id") or ""), "campaign": c.get("name", ""),
                                 "spend": float(c.get("spend") or 0)})
            b.notes.append("read from the daily snapshots the ads watch keeps")
        else:
            from inbound import meta
            g = meta.client()
            account = self._account(conn)
            if not g.ready() or not account:
                b.problems.append("Meta is not connected (%s)" % ("META_ACCESS_TOKEN" if not g.ready() else "no ad account named"))
                b.complete = False
                return b
            try:
                rows = meta.insights(g, account, start, end, level="campaign", daily=True)
            except meta.MetaError as exc:
                b.problems.append("Meta could not be read (%s)" % str(exc)[:160])
                b.complete = False
                return b
        newest = None
        for r in rows:
            day = r.get("day") or r.get("start") or ""
            if not day or float(r.get("spend") or 0) <= 0:
                continue
            at = noon(day)
            newest = max(newest, at) if newest else at
            b.events.append(Event(kind="spend", at=at, source=conn["id"], source_id="meta:%s:%s" % (day, r.get("campaign_id") or r.get("campaign")),
                                  tool=TOOL, amount=round(float(r["spend"]), 2), campaign=str(r.get("campaign") or "")[:80],
                                  exact=False, outcome="meta ads spend"))
        b.last_at = newest
        b.through = until
        return b


ADAPTER = MetaAdsSpend()
