"""The install's business profile: who the business is, where it works, how to reach its accounts.

Read, first found wins, from: INBOUND_PROFILE_JSON (the whole profile as one JSON string, how the
Fly box carries it as a secret), the file named by INBOUND_PROFILE, config/inbound_profile.json on a
workstation (gitignored), then <AGENTS_DATA_DIR>/inbound/profile.json (the brain's volume, /data on Fly;
config/ is not copied into the brain image). team/inbound_profile.example.json shows every key with an
invented business. Nothing in this file is ever committed with real values: a profile names a real
company and its phone.

Keys (all optional except business.name; the doctor says what each missing one blocks):
  business: name, site, phone, public_email, schema_type, description, logo, image, founded,
            service_area_business (default true), address {street, city, state, zip}, lat, lng,
            place_id, cid, gbp_location ("locations/123"), gbp_account ("accounts/456"),
            review_link, same_as [profile URLs], service_name, owner_first_name
  service_area: state, counties [..], cities [..], neighborhoods [..], center {lat, lng}, radius_miles
  keywords: core [..], situations [..], extra [..]
  competitors: [names or domains]
  ads: google_customer_id, google_login_customer_id, meta_ad_account ("act_..."), meta_page_id,
       meta_pixel_id, monthly_budget, target_cpl, target_cost_per_contract, average_fee
  tracking_numbers: {ten digits: channel}
  voice: sender_first_name, brand_line
"""
from __future__ import annotations

import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_FILE = ROOT / "config" / "inbound_profile.json"
EXAMPLE_FILE = ROOT / "team" / "inbound_profile.example.json"


def volume_file() -> Path:
    return Path(os.environ.get("AGENTS_DATA_DIR") or ROOT / "output" / "agents") / "inbound" / "profile.json"


def load(path: str | Path | None = None, *, example_ok: bool = False) -> dict:
    """The profile, or {} when none is set up. example_ok falls back to the invented example (tests,
    demos); a live run never does, so the invented business can never reach a real account."""
    raw = (os.environ.get("INBOUND_PROFILE_JSON") or "").strip()
    if raw and not path:
        try:
            return _normal(json.loads(raw))
        except ValueError:
            return {}
    candidates = [Path(path)] if path else []
    if os.environ.get("INBOUND_PROFILE"):
        candidates.append(Path(os.environ["INBOUND_PROFILE"]))
    candidates += [DEFAULT_FILE, volume_file()]
    for candidate in candidates:
        if candidate.exists():
            try:
                return _normal(json.loads(candidate.read_text(encoding="utf-8")))
            except ValueError:
                return {}
    if example_ok and EXAMPLE_FILE.exists():
        return _normal(json.loads(EXAMPLE_FILE.read_text(encoding="utf-8")))
    return {}


def _normal(p: dict) -> dict:
    p = dict(p or {})
    for k in ("business", "service_area", "keywords", "ads", "voice", "tracking_numbers"):
        p.setdefault(k, {})
    p.setdefault("competitors", [])
    p["business"].setdefault("service_area_business", True)
    return p


def is_example(p: dict) -> bool:
    return bool((p.get("business") or {}).get("example"))


# Said once on the ops board while no profile is set up, however many inbound stages wait on it.
WAITING = ("The inbound team waits for its business profile: copy team/inbound_profile.example.json to "
           "config/inbound_profile.json and fill it in; the secret sync sends it to the box (docs/inbound-team.md)")


def ready(p: dict | None = None) -> bool:
    """A real business profile is set up: it names the business and is not the invented example."""
    p = load() if p is None else p
    b = (p or {}).get("business") or {}
    return bool(str(b.get("name") or "").strip()) and not b.get("example")


def doctor(p: dict) -> list[tuple[str, str]]:
    """(missing piece, what it blocks), in the order to fix them."""
    b, area, ads = p.get("business") or {}, p.get("service_area") or {}, p.get("ads") or {}
    out = []
    if not b.get("name"):
        out.append(("business.name", "everything: no profile is set up"))
    if is_example(p):
        out.append(("a real profile", "this is the invented example business; nothing live may run on it"))
    if not b.get("site"):
        out.append(("business.site", "the site audit, schema markup and the landing page checks"))
    if not b.get("phone"):
        out.append(("business.phone", "NAP checks, the rank grid's phone match, schema markup"))
    if not (b.get("place_id") or b.get("cid")):
        out.append(("business.place_id", "a sure rank grid match and the public review watch (name matching is weak)"))
    if not ((b.get("lat") and b.get("lng")) or (area.get("center") or {}).get("lat")):
        out.append(("business lat/lng or service_area.center", "the rank grid has nowhere to stand"))
    if not (area.get("counties") or area.get("cities")):
        out.append(("service_area.counties or cities", "keywords by place, schema areaServed, location pages"))
    if not b.get("gbp_location"):
        out.append(("business.gbp_location", "Google Business Profile reviews replies, posts and insights by API"))
    if not b.get("review_link"):
        out.append(("business.review_link", "review requests after a closing"))
    if not ads.get("google_customer_id"):
        out.append(("ads.google_customer_id", "Google Ads reporting, search terms, offline conversions"))
    if not ads.get("meta_ad_account"):
        out.append(("ads.meta_ad_account", "Meta ads reporting and lead forms"))
    if not (ads.get("target_cost_per_contract") or ads.get("target_cpl")):
        out.append(("ads.target_cost_per_contract", "budget advice (channels are reported but not judged)"))
    return out


def places(p: dict) -> list[str]:
    area = p.get("service_area") or {}
    return [x for x in list(area.get("cities") or []) + list(area.get("counties") or [])
            + list(area.get("neighborhoods") or []) if x]


def public(p: dict) -> dict:
    """The profile with account ids and private contacts removed: safe to show in Slack or a report."""
    q = json.loads(json.dumps(p))
    q.pop("ads", None)
    q.pop("tracking_numbers", None)
    b = q.get("business") or {}
    for k in ("gbp_location", "gbp_account", "cid"):
        b.pop(k, None)
    if b.get("service_area_business", True):
        (b.get("address") or {}).pop("street", None)
    return q
