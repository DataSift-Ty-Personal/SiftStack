"""Staff credentials are not part of public SiftStack.

The owner's working copy keeps a staff-only module here. The public release puts this stand-in in its
place (tools/public_release.py, the overlay in the private release map), in src/account_blueprint/ and in
the account-blueprint skill alike, so neither copy can sign in with a password, act as another account,
or read a staff credential store, and the hidden staff flags do not exist.

The credential is the account's own Open API key (client.Client.from_api_key), the only one the
community path takes. Every function below answers "no staff credential". The token gate stays, so a
token client built by hand is still checked against its own claims and refused on any doubt.
"""
from __future__ import annotations

import base64
import json
import time

STORE = ""          # no staff credential store in the public build


def decode_claims(jwt: str) -> dict:
    body = jwt.split(".")[1]
    body += "=" * (-len(body) % 4)
    return json.loads(base64.urlsafe_b64decode(body))


def add_staff_arguments(ap) -> None:
    """No staff flags in the public build: the key flags are the whole command line. The one value the
    command line reads back keeps its default (cli.py passes it to apply.Options)."""
    ap.set_defaults(allow_staff_target=False)


def staff_target_client(a):
    return None


def stored_target_client(target: str):
    return None


def staff_export_client(a):
    return None


def export_fallback():
    return None


def verify_staff_target(client, bp: dict, target_email: str, opts, refuse, live_check) -> dict:
    """The target gate for a token: its own claims decide. `refuse` is apply.Refused (exit 3),
    `live_check` is apply's live read of the target account."""
    claims = client.claims()
    email = (claims.get("email") or "").strip().lower()
    if email != target_email.strip().lower():
        raise refuse("token email is %r, expected %r - REFUSING to write" % (email, target_email))
    account = str(claims.get("account") or "").lower()
    if not account:
        raise refuse("token has no account claim - REFUSING")
    src = str((bp.get("source") or {}).get("account_uuid") or "").lower()
    if account == src and not opts.allow_same_account:
        raise refuse("target account == blueprint source account %s. "
                     "A different email is not a different account; cloning an account onto "
                     "itself re-creates everything deleted since the export - REFUSING" % src[:8])
    left = int(claims.get("exp", 0)) - time.time()
    if left < opts.min_token_left_s:
        raise refuse("token has %.0f min left (< %d); paste a fresh one - REFUSING"
                     % (left / 60, opts.min_token_left_s // 60))
    flags = claims.get("feature_flags") or []
    if "staff" in flags and not opts.allow_staff_target:
        raise refuse("target token carries the staff flag (an internal account); "
                     "pass --allow-staff-target if that is intended - REFUSING")
    if claims.get("impersonated"):
        raise refuse("a token that acts as another account is not accepted here - REFUSING")
    live_check(client, account, src, opts)
    return {"email": claims.get("email"), "account": account, "user_id": claims.get("user_id"),
            "impersonated": False, "kind": client.kind,
            "valid_until": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(int(claims["exp"]))),
            "feature_flags": flags, "addons": claims.get("addons") or []}
