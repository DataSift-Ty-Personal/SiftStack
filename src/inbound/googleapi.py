"""One Google sign-in for the inbound team: Business Profile, Search Console and Google Ads.

Its own settings, never the KPI tracker's (the KPI sheet writes its Google Sheet whenever the shared
AGENTS_GOOGLE_* sign-in exists, and that sign-in carries only the Sheets and Drive scopes):
  INBOUND_GOOGLE_CLIENT_ID, INBOUND_GOOGLE_CLIENT_SECRET, INBOUND_GOOGLE_REFRESH_TOKEN
deploy/inbound_google_connect.py runs the browser consent once and saves them. The scopes asked for:
  business.manage     Google Business Profile (reviews, replies, posts, performance)
  webmasters.readonly Search Console (queries, pages, positions)
  adwords             Google Ads reports and search terms (Ads also needs the account's developer token
                      in GOOGLE_ADS_DEVELOPER_TOKEN)
  datamanager         offline conversions through Google's Data Manager API (no developer token; asked
                      with adwords, and a sign-in made before 2026-12-07 lacks it and must be redone)
A missing setting is not an error here: ready() says no and every caller reports what is missing.
"""
from __future__ import annotations

import os
import threading
import time

import requests

TOKEN_URL = "https://oauth2.googleapis.com/token"
SCOPES = {
    "gbp": "https://www.googleapis.com/auth/business.manage",
    "gsc": "https://www.googleapis.com/auth/webmasters.readonly",
    "ads": "https://www.googleapis.com/auth/adwords",
    "datamanager": "https://www.googleapis.com/auth/datamanager",
}


class GoogleAuthError(RuntimeError):
    pass


class Google:
    """Access tokens from the refresh token, kept until a minute before they expire."""

    def __init__(self, client_id: str | None = None, client_secret: str | None = None,
                 refresh_token: str | None = None, session: requests.Session | None = None):
        self.client_id = client_id if client_id is not None else os.environ.get("INBOUND_GOOGLE_CLIENT_ID", "")
        self.client_secret = client_secret if client_secret is not None else os.environ.get("INBOUND_GOOGLE_CLIENT_SECRET", "")
        self.refresh_token = refresh_token if refresh_token is not None else os.environ.get("INBOUND_GOOGLE_REFRESH_TOKEN", "")
        self.http = session or requests.Session()
        self._token = ""
        self._until = 0.0
        self._lock = threading.Lock()

    def ready(self) -> bool:
        return bool(self.client_id and self.client_secret and self.refresh_token)

    def missing(self) -> list[str]:
        return [n for n, v in (("INBOUND_GOOGLE_CLIENT_ID", self.client_id),
                               ("INBOUND_GOOGLE_CLIENT_SECRET", self.client_secret),
                               ("INBOUND_GOOGLE_REFRESH_TOKEN", self.refresh_token)) if not v]

    def token(self) -> str:
        with self._lock:
            if self._token and time.time() < self._until - 60:
                return self._token
            if not self.ready():
                raise GoogleAuthError("Google is not connected for the inbound team (%s)" % ", ".join(self.missing()))
            r = self.http.post(TOKEN_URL, data={"client_id": self.client_id, "client_secret": self.client_secret,
                                                "refresh_token": self.refresh_token, "grant_type": "refresh_token"},
                               timeout=30)
            if r.status_code != 200:
                raise GoogleAuthError("Google refused the sign-in (HTTP %s): %s" % (r.status_code, r.text[:160]))
            j = r.json()
            self._token = j.get("access_token", "")
            self._until = time.time() + float(j.get("expires_in") or 3000)
            return self._token

    def request(self, method: str, url: str, *, headers: dict | None = None, retries: int = 3, **kw) -> requests.Response:
        """One authorized call. A 401 refreshes the token once; a 429 or 5xx waits and tries again."""
        h = dict(headers or {})
        timeout = kw.pop("timeout", 60)
        for attempt in range(retries):
            h["Authorization"] = "Bearer %s" % self.token()
            r = self.http.request(method, url, headers=h, timeout=timeout, **kw)
            if r.status_code == 401 and attempt == 0:
                self._token = ""
                continue
            if r.status_code in (429, 500, 502, 503, 504) and attempt < retries - 1:
                time.sleep(min(30, 3 * (attempt + 1) ** 2))
                continue
            return r
        return r
