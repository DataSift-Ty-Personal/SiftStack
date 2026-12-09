"""Connect the inbound team to Google: one sign-in for Business Profile, Search Console, Google Ads and
the Data Manager API (offline conversions).

    python deploy/inbound_google_connect.py --client-env <a .env with a Desktop OAuth client>
    python deploy/inbound_google_connect.py --client-id <id> --client-secret <secret> [--no-ads]
    python deploy/inbound_google_connect.py --check          # the saved sign-in still works (reads only)
    python deploy/inbound_google_connect.py ... --fly        # also set the three secrets on the brain

What it does, in one run:
  1. opens Google's consent page: sign in with the Google account that MANAGES the business's Business
     Profile (and owns the Search Console property and the Ads account), then Allow;
  2. checks what the sign-in can see: the Business Profile accounts and locations, the Search Console
     properties, whether the Data Manager API answers (the conversions path), and (with a developer token)
     the Ads accounts it can reach for reports;
  3. saves INBOUND_GOOGLE_CLIENT_ID, INBOUND_GOOGLE_CLIENT_SECRET and INBOUND_GOOGLE_REFRESH_TOKEN to this
     repo's .env and, with --fly, to the brain's Fly app (on stdin, never on a command line);
  4. prints the location id and property to put in the profile (business.gbp_location, gsc_site).

Its own settings, never the KPI tracker's AGENTS_GOOGLE_* sign-in. The OAuth client is a Google Cloud
"Desktop app" client in a project with these APIs enabled: My Business Account Management, My Business
Business Information, Business Profile Performance, Google My Business (v4 reviews and posts), Search
Console, Google Ads, and the Data Manager API. Business Profile API access must be approved for the
project first (Google's request form); until then the Business Profile checks answer 403 and say so.

Conversions (the qualified lead and every later stage) go to Google through the Data Manager API with the
datamanager scope, asked whenever the Ads scope is (--no-ads leaves both out). A sign-in made before
2026-12-07 does not carry that scope: run this again to send conversions (the old sign-in still reads
reports). Standard library only.
"""
from __future__ import annotations

import argparse
import http.server
import json
import os
import secrets
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DEFAULT_APP = "siftstack-agents"
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
SCOPES_BASE = ["https://www.googleapis.com/auth/business.manage",
               "https://www.googleapis.com/auth/webmasters.readonly"]
SCOPE_ADS = "https://www.googleapis.com/auth/adwords"
SCOPE_DATAMANAGER = "https://www.googleapis.com/auth/datamanager"
DATAMANAGER_CHECK = "https://datamanager.googleapis.com/v1/requestStatus:retrieve?requestId=siftstack-connect-check"
TOKENINFO = "https://oauth2.googleapis.com/tokeninfo?access_token="
KEYS = ("INBOUND_GOOGLE_CLIENT_ID", "INBOUND_GOOGLE_CLIENT_SECRET", "INBOUND_GOOGLE_REFRESH_TOKEN")


def say(msg: str = "") -> None:
    print(msg, flush=True)


def read_env(path: Path) -> dict:
    out = {}
    try:
        text = path.read_text(encoding="utf-8-sig")
    except OSError:
        return out
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def save_env(path: Path, values: dict) -> None:
    """Each key's line replaced where it stands, or added at the end; every other line kept."""
    try:
        raw = path.read_bytes().decode("utf-8-sig")
    except OSError:
        raw = ""
    nl = "\r\n" if "\r\n" in raw else "\n"
    lines = raw.splitlines()
    done = set()
    for i, line in enumerate(lines):
        key = line.split("=", 1)[0].strip() if "=" in line and not line.lstrip().startswith("#") else ""
        if key in values:
            lines[i] = "%s=%s" % (key, values[key])
            done.add(key)
    rest = [k for k in values if k not in done]
    if rest:
        if lines and lines[-1].strip():
            lines.append("")
        lines.append("# Inbound team: Google Business Profile, Search Console, Google Ads (deploy/inbound_google_connect.py)")
        lines += ["%s=%s" % (k, values[k]) for k in rest]
    path.write_bytes((nl.join(lines) + nl).encode("utf-8"))


def post_form(url: str, form: dict) -> dict:
    req = urllib.request.Request(url, data=urllib.parse.urlencode(form).encode(), method="POST",
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as exc:
        try:
            body = json.loads(exc.read().decode())
        except ValueError:
            body = {}
        raise SystemExit("Google refused the sign-in (%s): %s" % (exc.code, body.get("error_description") or body.get("error") or ""))


def get(url: str, token: str, headers: dict | None = None) -> tuple[int, dict]:
    req = urllib.request.Request(url, headers=dict({"Authorization": "Bearer " + token}, **(headers or {})))
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, json.loads(exc.read().decode() or "{}")
        except ValueError:
            return exc.code, {}


def sign_in(client_id: str, client_secret: str, scopes: list[str], port: int = 0) -> str:
    state, got = secrets.token_urlsafe(16), {}

    class Back(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            got.update({k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).items()})
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"Signed in. You can close this tab and go back to the terminal.")

        def log_message(self, *args):
            return

    try:
        srv = http.server.HTTPServer(("127.0.0.1", port or 8767), Back)
    except OSError:
        srv = http.server.HTTPServer(("127.0.0.1", 0), Back)
    srv.timeout = 300
    redirect = "http://localhost:%d" % srv.server_address[1]
    url = AUTH_URL + "?" + urllib.parse.urlencode({"client_id": client_id, "redirect_uri": redirect, "response_type": "code",
                                                   "scope": " ".join(scopes), "access_type": "offline", "prompt": "consent",
                                                   "state": state})
    say("Opening Google's sign-in page. Pick the account that manages the Business Profile, then Allow.")
    say("If Google says the app isn't verified: Advanced, then Go to the app. If no browser opens, paste this:\n%s\n" % url)
    try:
        webbrowser.open(url)
    except Exception:  # noqa: BLE001
        pass
    while "code" not in got and "error" not in got:
        srv.handle_request()
    srv.server_close()
    if got.get("error") or got.get("state") != state:
        raise SystemExit("Sign-in did not finish: %s" % (got.get("error") or "the answer did not match this request"))
    tok = post_form(TOKEN_URL, {"code": got["code"], "client_id": client_id, "client_secret": client_secret,
                                "redirect_uri": redirect, "grant_type": "authorization_code"})
    if not tok.get("refresh_token"):
        raise SystemExit("Google gave no refresh token; revoke the app at https://myaccount.google.com/permissions and run again")
    return tok["refresh_token"]


def access(client_id: str, client_secret: str, refresh: str) -> str:
    return post_form(TOKEN_URL, {"client_id": client_id, "client_secret": client_secret, "refresh_token": refresh,
                                 "grant_type": "refresh_token"})["access_token"]


def check(token: str, dev_token: str = "") -> None:
    code, j = get("https://mybusinessaccountmanagement.googleapis.com/v1/accounts", token)
    if code == 200:
        accounts = j.get("accounts") or []
        say("Business Profile: %d account(s)" % len(accounts))
        for a in accounts[:5]:
            c2, locs = get("https://mybusinessbusinessinformation.googleapis.com/v1/%s/locations?readMask=name,title&pageSize=100"
                           % a["name"], token)
            for loc in (locs.get("locations") or [])[:10]:
                say("  %s  location %s   -> business.gbp_account=%s, business.gbp_location=%s"
                    % (loc.get("title"), loc.get("name"), a["name"], loc.get("name")))
    elif code == 403:
        say("Business Profile: 403. The Google Cloud project needs Business Profile API access approved (Google's "
            "request form), and the APIs enabled. Everything else still works.")
    else:
        say("Business Profile: HTTP %s" % code)
    code, j = get("https://searchconsole.googleapis.com/webmasters/v3/sites", token)
    if code == 200:
        sites = [s.get("siteUrl") for s in j.get("siteEntry") or []]
        say("Search Console: %s" % (", ".join(sites) or "no properties for this account"))
        if sites:
            say("  -> set INBOUND_GSC_SITE (or business.gsc_site) to one of these")
    else:
        say("Search Console: HTTP %s" % code)
    check_datamanager(token)
    if dev_token:
        # The same version src/inbound/gads.py pins (GOOGLE_ADS_API_VERSION overrides both); v22 was retired.
        ver = os.environ.get("GOOGLE_ADS_API_VERSION") or "v24"
        code, j = get("https://googleads.googleapis.com/%s/customers:listAccessibleCustomers" % ver, token,
                      {"developer-token": dev_token})
        say("Google Ads: %s" % (", ".join(j.get("resourceNames") or []) if code == 200 else "HTTP %s %s" % (code, str(j)[:120])))
    else:
        say("Google Ads: no GOOGLE_ADS_DEVELOPER_TOKEN, so the Ads check is skipped")


def check_datamanager(token: str) -> None:
    """Whether the sign-in can send conversions: the scope is on the token and the API answers. Reads only (a
    status check for a request id that does not exist)."""
    code, info = get(TOKENINFO + urllib.parse.quote(token), token)
    scopes = str(info.get("scope") or "").split() if code == 200 else []
    if code == 200 and SCOPE_DATAMANAGER not in scopes:
        say("Data Manager: this sign-in does not carry the datamanager scope, so conversions cannot go to Google. "
            "Run this again without --no-ads (a sign-in made before 2026-12-07 must be redone for conversions).")
        return
    code, j = get(DATAMANAGER_CHECK, token)
    err = j.get("error") if isinstance(j.get("error"), dict) else {}
    reasons = [str(d.get("reason") or "") for d in err.get("details") or [] if isinstance(d, dict)]
    if code == 403 and "SERVICE_DISABLED" in reasons:
        say("Data Manager: the API is not turned on in the sign-in's Google Cloud project. Cloud console, APIs and "
            "services, Library, Data Manager API, Enable; then wait a few minutes and run --check.")
    elif code == 403:
        say("Data Manager: 403 (%s). Run this again so the sign-in carries the datamanager scope."
            % (str(err.get("message") or "")[:120] or "no reason given"))
    elif code in (200, 400, 404):
        say("Data Manager: the API answers, so conversions can go to Google (each conversion action's id goes in "
            "the conversions stage's google_actions).")
    else:
        say("Data Manager: HTTP %s %s" % (code, str(err.get("message") or "")[:120]))


def fly_set(app: str, values: dict) -> None:
    env = {k: v for k, v in os.environ.items() if k != "FLY_API_TOKEN"}     # the repo token reaches one app only
    stdin = "\n".join("%s=%s" % (k, v) for k, v in values.items()) + "\n"
    r = subprocess.run(["fly", "secrets", "import", "-a", app], input=stdin, capture_output=True, text=True, env=env, timeout=240)
    say("Fly secrets on %s: %s" % (app, "set" if r.returncode == 0 else "FAILED: %s" % (r.stderr or r.stdout)[:200]))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--client-env", help="a .env holding a Desktop OAuth client (INBOUND_GOOGLE_*, AGENTS_GOOGLE_* or GOOGLE_ADS_*)")
    ap.add_argument("--client-id")
    ap.add_argument("--client-secret")
    ap.add_argument("--no-ads", action="store_true",
                    help="leave the Google Ads and Data Manager scopes out (no ad reports, no conversions)")
    ap.add_argument("--check", action="store_true", help="test the saved sign-in only")
    ap.add_argument("--fly", action="store_true", help="also set the three secrets on the brain's Fly app")
    ap.add_argument("--app", default=DEFAULT_APP)
    a = ap.parse_args(argv)
    env = read_env(REPO / ".env")
    dev = os.environ.get("GOOGLE_ADS_DEVELOPER_TOKEN") or env.get("GOOGLE_ADS_DEVELOPER_TOKEN", "")
    if a.check:
        if not all(env.get(k) for k in KEYS):
            raise SystemExit("no saved inbound Google sign-in in .env; run without --check first")
        check(access(env[KEYS[0]], env[KEYS[1]], env[KEYS[2]]), dev)
        return 0
    src = read_env(Path(a.client_env)) if a.client_env else {}
    cid = a.client_id or src.get("INBOUND_GOOGLE_CLIENT_ID") or src.get("AGENTS_GOOGLE_CLIENT_ID") or src.get("GOOGLE_ADS_CLIENT_ID")
    csec = a.client_secret or src.get("INBOUND_GOOGLE_CLIENT_SECRET") or src.get("AGENTS_GOOGLE_CLIENT_SECRET") or src.get("GOOGLE_ADS_CLIENT_SECRET")
    if not (cid and csec):
        raise SystemExit("no OAuth client: pass --client-env <file> or --client-id and --client-secret")
    scopes = SCOPES_BASE + ([] if a.no_ads else [SCOPE_ADS, SCOPE_DATAMANAGER])
    refresh = sign_in(cid, csec, scopes)
    check(access(cid, csec, refresh), dev)
    values = {KEYS[0]: cid, KEYS[1]: csec, KEYS[2]: refresh}
    save_env(REPO / ".env", values)
    say("Saved the sign-in to %s" % (REPO / ".env"))
    if a.fly:
        fly_set(a.app, values)
    return 0


if __name__ == "__main__":
    sys.exit(main())
