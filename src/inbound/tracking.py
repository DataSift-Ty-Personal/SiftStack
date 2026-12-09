"""Tracking for the seller funnel: the page script that keeps the ad click with the form, which match keys
each lead carries for Google and Meta, and the junk checks every lead gets before it counts.

Portable: stdlib only. Read by intake (junk_flags, ad_consent), the conversions stage (match keys), the ads
watch (coverage) and builder pages (capture_snippet).

capture_snippet() is one small script, no library. It keeps the click ids (gclid, gbraid, wbraid, fbclid,
msclkid), the utm_* tags, the avatar parameter "a", the landing URL and the referrer in the browser's own
storage for cookie_days (a later visit with no click keeps them; a new click replaces them), builds fbc
from fbclid as fb.1.<ms>.<fbclid>, reads Meta's _fbp and _fbc and Google's _gcl_aw cookies, makes one
event_id per form submit, and fills the hidden fields of every form on the page. With a Google tag id it
sets the enhanced conversions user data (email, phone) at submit. With a pixel id it fires PageView only:
the Lead goes to Meta server-side, and only for a lead that passed the junk checks (browser_lead=True adds
the browser Lead with the same event_id, for a site that wants both and lets Meta dedupe them).

junk_flags() names what is wrong with a lead, never deletes it: duplicate (the same phone or street in 30
days), out_of_area (the profile's counties, ZIPs, state; cities only when the profile names nothing else),
bad_phone (not a dialable US number), not_owner, listed_with_agent, test_or_bot. A fictional 555-01xx
number reads as a test only when the profile says production (business.production true), so a test
install's own sample leads are not flagged.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone

CLICK_IDS = ("gclid", "gbraid", "wbraid", "fbclid", "msclkid")
UTM = ("utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content")
HIDDEN_FIELDS: list[str] = list(CLICK_IDS) + list(UTM) + ["a", "fbc", "fbp", "gcl_aw", "landing_url", "referrer",
                                                          "event_id", "client_user_agent"]
FLAGS = ("duplicate", "out_of_area", "bad_phone", "not_owner", "listed_with_agent", "test_or_bot")
FLAG_WORDS = {
    "duplicate": "a repeat of a lead in the last 30 days",
    "out_of_area": "outside the service area",
    "bad_phone": "the phone number is not a real number",
    "not_owner": "says they are not the owner",
    "listed_with_agent": "mentions a realtor or a listing",
    "test_or_bot": "looks like a test or a bot",
}
DUPLICATE_DAYS = 30
SKIP_RECENT = ("test", "empty", "duplicate", "unfetched")
GOOGLE_KEYS = ("gclid", "gbraid", "wbraid", "email", "phone")
META_KEYS = ("lead_id", "fbc", "fbp", "email", "phone", "name", "location", "external_id", "user_agent", "ip")

_SNIPPET = """<script>
(function () {
  var DAYS = __SIFT_DAYS__;
  var KEY = "sift_attr";
  var PIXEL = "__SIFT_PIXEL__";
  var GTAG = "__SIFT_GTAG__";
  var CLICK = __SIFT_CLICK__;
  var TAGS = __SIFT_TAGS__;
  var FIELDS = __SIFT_FIELDS__;
  var MS = DAYS * 86400000;
  function now() { return new Date().getTime(); }
  function cookie(name) {
    var parts = document.cookie ? document.cookie.split("; ") : [];
    for (var i = 0; i < parts.length; i++) {
      var eq = parts[i].indexOf("=");
      if (eq > 0 && parts[i].slice(0, eq) === name) {
        try { return decodeURIComponent(parts[i].slice(eq + 1)); } catch (e) { return parts[i].slice(eq + 1); }
      }
    }
    return "";
  }
  function setCookie(name, value) {
    document.cookie = name + "=" + encodeURIComponent(value) + "; max-age=" + Math.round(MS / 1000) +
      "; path=/; SameSite=Lax" + (window.location.protocol === "https:" ? "; Secure" : "");
  }
  function load() {
    var raw = "";
    try { raw = window.localStorage.getItem(KEY) || ""; } catch (e) {}
    if (!raw) { raw = cookie(KEY); }
    try {
      var o = JSON.parse(raw || "{}");
      if (o && o._exp && o._exp > now()) { return o; }
    } catch (e) {}
    return {};
  }
  function save(o) {
    o._exp = now() + MS;
    var s = JSON.stringify(o);
    try { window.localStorage.setItem(KEY, s); } catch (e) {}
    try { setCookie(KEY, s); } catch (e) {}
  }
  var q = null;
  try { q = new URLSearchParams(window.location.search); } catch (e) { q = null; }
  function qp(n) { return q ? (q.get(n) || "") : ""; }
  var st = load(), fresh = false, i, v;
  for (i = 0; i < CLICK.length; i++) { if (qp(CLICK[i])) { fresh = true; } }
  for (i = 0; i < TAGS.length; i++) { if (qp(TAGS[i])) { fresh = true; } }
  if (fresh) {
    for (i = 0; i < CLICK.length; i++) { delete st[CLICK[i]]; }
    for (i = 0; i < TAGS.length; i++) { delete st[TAGS[i]]; }
    delete st.fbc;
    st.click_at = now();
    st.landing_url = window.location.href.slice(0, 1000);
    st.referrer = (document.referrer || "").slice(0, 500);
  }
  for (i = 0; i < CLICK.length; i++) { v = qp(CLICK[i]); if (v) { st[CLICK[i]] = v.slice(0, 500); } }
  for (i = 0; i < TAGS.length; i++) { v = qp(TAGS[i]); if (v) { st[TAGS[i]] = v.slice(0, 200); } }
  if (st.fbclid && !st.fbc) { st.fbc = "fb.1." + (st.click_at || now()) + "." + st.fbclid; }
  if (!st.landing_url) {
    st.landing_url = window.location.href.slice(0, 1000);
    st.referrer = (document.referrer || "").slice(0, 500);
  }
  save(st);
  function newEventId() { return "ev." + now() + "." + Math.random().toString(36).slice(2, 10); }
  function values(eventId) {
    var out = {}, k;
    for (k in st) {
      if (Object.prototype.hasOwnProperty.call(st, k) && k.charAt(0) !== "_" && k !== "click_at") { out[k] = String(st[k]); }
    }
    var fbc = cookie("_fbc"); if (fbc) { out.fbc = fbc; }
    var fbp = cookie("_fbp"); if (fbp) { out.fbp = fbp; }
    var aw = cookie("_gcl_aw"); if (aw) { out.gcl_aw = aw; }
    out.client_user_agent = (window.navigator.userAgent || "").slice(0, 500);
    if (eventId) { out.event_id = eventId; }
    return out;
  }
  function fill(form, vals) {
    for (var j = 0; j < FIELDS.length; j++) {
      var name = FIELDS[j];
      if (!Object.prototype.hasOwnProperty.call(vals, name)) { continue; }
      var el = form.querySelector('input[name="' + name + '"]');
      if (!el) {
        el = document.createElement("input");
        el.type = "hidden";
        el.name = name;
        form.appendChild(el);
      }
      if (el.type === "hidden" || !el.value) { el.value = vals[name]; }
    }
  }
  function fillAll() {
    var vals = values(""), forms = document.getElementsByTagName("form");
    for (var j = 0; j < forms.length; j++) { fill(forms[j], vals); }
  }
__SIFT_GTAG_SETUP__
__SIFT_PIXEL_SETUP__
  function onSubmit(ev) {
    var form = ev.target;
    if (!form || form.tagName !== "FORM") { return; }
    var eventId = newEventId();
    fill(form, values(eventId));
__SIFT_GTAG_SUBMIT__
__SIFT_LEAD_SUBMIT__
  }
  document.addEventListener("submit", onSubmit, true);
  document.addEventListener("focusin", function (ev) {
    var f = ev.target && ev.target.form;
    if (f) { fill(f, values("")); }
  }, true);
  if (document.readyState === "loading") { document.addEventListener("DOMContentLoaded", fillAll); } else { fillAll(); }
})();
</script>"""

_GTAG_SETUP = """  if (GTAG) {
    window.dataLayer = window.dataLayer || [];
    if (typeof window.gtag !== "function") {
      window.gtag = function () { window.dataLayer.push(arguments); };
      var g = document.createElement("script");
      g.async = true;
      g.src = "https://www.googletagmanager.com/gtag/js?id=" + encodeURIComponent(GTAG);
      (document.head || document.documentElement).appendChild(g);
      window.gtag("js", new Date());
      window.gtag("config", GTAG, {"allow_enhanced_conversions": true});
    }
  }"""

_GTAG_SUBMIT = """    if (GTAG && typeof window.gtag === "function") {
      var em = form.querySelector('input[type="email"], input[name*="email"]');
      var ph = form.querySelector('input[type="tel"], input[name*="phone"]');
      var ud = {};
      if (em && em.value) { ud.email = String(em.value).trim().toLowerCase(); }
      if (ph && ph.value) {
        var d = String(ph.value).replace(/[^0-9]/g, "");
        if (d.length === 10) { ud.phone_number = "+1" + d; }
        else if (d.length === 11 && d.charAt(0) === "1") { ud.phone_number = "+" + d; }
      }
      if (ud.email || ud.phone_number) { window.gtag("set", "user_data", ud); }
    }"""

_PIXEL_SETUP = """  if (PIXEL && !window.fbq) {
    var n = window.fbq = function () { if (n.callMethod) { n.callMethod.apply(n, arguments); } else { n.queue.push(arguments); } };
    if (!window._fbq) { window._fbq = n; }
    n.push = n; n.loaded = true; n.version = "2.0"; n.queue = [];
    var t = document.createElement("script");
    t.async = true;
    t.src = "https://connect.facebook.net/en_US/fbevents.js";
    (document.head || document.documentElement).appendChild(t);
    window.fbq("init", PIXEL);
    window.fbq("track", "PageView");
  }"""

_LEAD_SUBMIT = """    if (PIXEL && typeof window.fbq === "function") { window.fbq("track", "Lead", {}, {"eventID": eventId}); }"""


def capture_snippet(*, pixel_id: str = "", google_tag_id: str = "", cookie_days: int = 90,
                    browser_lead: bool = False) -> str:
    """The page script, ready to paste before </body> (or into a site's footer code). A pixel id that is not
    digits or a Google tag id that is not an AW-, G- or GT- id is left out rather than written into a page."""
    pixel = str(pixel_id or "").strip()
    pixel = pixel if re.fullmatch(r"[0-9]{5,20}", pixel) else ""
    gtag = str(google_tag_id or "").strip().upper()
    gtag = gtag if re.fullmatch(r"(AW|G|GT)-[A-Z0-9]{4,24}", gtag) else ""
    try:
        days = max(1, min(395, int(cookie_days)))
    except (TypeError, ValueError):
        days = 90
    parts = {
        "__SIFT_DAYS__": str(days),
        "__SIFT_PIXEL__": pixel,
        "__SIFT_GTAG__": gtag,
        "__SIFT_CLICK__": json.dumps(list(CLICK_IDS)),
        "__SIFT_TAGS__": json.dumps(list(UTM) + ["a"]),
        "__SIFT_FIELDS__": json.dumps(HIDDEN_FIELDS),
        "__SIFT_GTAG_SETUP__": _GTAG_SETUP if gtag else "",
        "__SIFT_PIXEL_SETUP__": _PIXEL_SETUP if pixel else "",
        "__SIFT_GTAG_SUBMIT__": _GTAG_SUBMIT if gtag else "",
        "__SIFT_LEAD_SUBMIT__": _LEAD_SUBMIT if (pixel and browser_lead) else "",
    }
    out = _SNIPPET
    for k, v in parts.items():
        out = out.replace(k, v)
    return "\n".join(line for line in out.split("\n") if line.strip())


# ---------------------------------------------------------------------- what a lead carries
def _attr(body: dict) -> dict:
    a = (body or {}).get("attribution")
    return a if isinstance(a, dict) else {}


def _answers(body: dict) -> dict:
    a = (body or {}).get("answers")
    return a if isinstance(a, dict) else {}


def _email_ok(v) -> bool:
    e = str(v or "").strip()
    return bool(re.fullmatch(r"[^@\s]+@[^@\s]+[.][^@\s]+", e))


def _digits(v) -> str:
    d = re.sub(r"[^0-9]", "", str(v or ""))
    if len(d) == 11 and d.startswith("1"):
        d = d[1:]
    return d


def ad_consent(body: dict) -> str:
    """The person's own answer on ad data use: granted, denied or unknown. Read from what the form or the
    site's consent banner kept, never assumed. A form's consent to calls and texts is a different thing and
    is not read as ad consent."""
    b = body or {}
    c = b.get("consent") if isinstance(b.get("consent"), dict) else {}
    a = _attr(b)
    for raw in (c.get("ad_user_data"), c.get("ads"), b.get("ad_user_data"), a.get("ad_user_data")):
        if raw in (None, ""):
            continue
        w = str(raw).strip().lower()
        if w in ("granted", "true", "yes", "1", "on", "accepted", "agree"):
            return "granted"
        if w in ("denied", "false", "no", "0", "off", "declined", "rejected"):
            return "denied"
    return "unknown"


def match_keys(body: dict) -> dict:
    """The keys a lead carries that let each platform match it to the ad: {"google": [...], "meta": [...],
    "consent": "granted|denied|unknown"}. Names only, never a value."""
    b = body or {}
    a = _attr(b)
    email = _email_ok(b.get("email"))
    phone = len(_digits(b.get("phone"))) == 10
    google = [k for k in ("gclid", "gbraid", "wbraid") if a.get(k)]
    if email:
        google.append("email")
    if phone:
        google.append("phone")
    meta = []
    if a.get("lead_id") or (b.get("source_form") == "meta_lead_ad" and b.get("external_id")):
        meta.append("lead_id")
    if a.get("fbc") or a.get("fbclid"):
        meta.append("fbc")
    if a.get("fbp"):
        meta.append("fbp")
    if email:
        meta.append("email")
    if phone:
        meta.append("phone")
    if b.get("first_name") or b.get("last_name"):
        meta.append("name")
    if b.get("city") or b.get("state") or b.get("zip"):
        meta.append("location")
    if b.get("record_uuid"):
        meta.append("external_id")
    if a.get("client_user_agent"):
        meta.append("user_agent")
    if a.get("client_ip"):
        meta.append("ip")
    return {"google": google, "meta": meta, "consent": ad_consent(b)}


def _channel(body: dict) -> str:
    return str((body or {}).get("channel_detail") or (body or {}).get("channel") or "")


def coverage(bodies: list[dict]) -> dict:
    """The share of leads carrying each key, by platform, plus the same among the leads each paid channel
    brought (a Google Ads lead with no click id is the gap that matters most)."""
    rows = [b for b in (bodies or []) if isinstance(b, dict)]
    n = len(rows)
    keys = [match_keys(b) for b in rows]

    def share(count: int, of: int) -> float:
        return round(count / of, 2) if of else 0.0

    out = {"leads": n,
           "google": {k: share(sum(1 for m in keys if k in m["google"]), n) for k in GOOGLE_KEYS},
           "meta": {k: share(sum(1 for m in keys if k in m["meta"]), n) for k in META_KEYS},
           "consent": {w: share(sum(1 for m in keys if m["consent"] == w), n) for w in ("granted", "denied", "unknown")},
           "by_channel": {}}
    g_rows = [m for b, m in zip(rows, keys) if _channel(b) == "google_ads"]
    m_rows = [m for b, m in zip(rows, keys) if _channel(b) == "meta"]
    out["by_channel"]["google_ads"] = {
        "leads": len(g_rows),
        "click_id": share(sum(1 for m in g_rows if any(k in m["google"] for k in ("gclid", "gbraid", "wbraid"))), len(g_rows)),
        "email": share(sum(1 for m in g_rows if "email" in m["google"]), len(g_rows)),
        "phone": share(sum(1 for m in g_rows if "phone" in m["google"]), len(g_rows))}
    out["by_channel"]["meta"] = {
        "leads": len(m_rows),
        "lead_id": share(sum(1 for m in m_rows if "lead_id" in m["meta"]), len(m_rows)),
        "fbc": share(sum(1 for m in m_rows if "fbc" in m["meta"]), len(m_rows)),
        "fbp": share(sum(1 for m in m_rows if "fbp" in m["meta"]), len(m_rows)),
        "email_or_phone": share(sum(1 for m in m_rows if "email" in m["meta"] or "phone" in m["meta"]), len(m_rows))}
    return out


def _pct(v: float) -> str:
    return "%d%%" % round((v or 0) * 100)


def coverage_line(cov: dict, days: int = 30) -> str:
    """The coverage in one plain line for the watch and the ads review."""
    n = (cov or {}).get("leads") or 0
    if not n:
        return "Match keys: no leads in the last %d days to check." % days
    g = cov["by_channel"]["google_ads"]
    m = cov["by_channel"]["meta"]
    parts = []
    if g["leads"]:
        parts.append("Google Ads leads with a click id %s of %d" % (_pct(g["click_id"]), g["leads"]))
    if m["leads"]:
        parts.append("Meta leads with a lead id or fbc %s of %d" % (_pct(max(m["lead_id"], m["fbc"])), m["leads"]))
    parts.append("email on %s, phone on %s" % (_pct(cov["google"]["email"]), _pct(cov["google"]["phone"])))
    parts.append("ad consent recorded on %s" % _pct(1 - cov["consent"]["unknown"]))
    return "Match keys over %d days (%d lead%s): %s." % (days, n, "" if n == 1 else "s", "; ".join(parts))


# ---------------------------------------------------------------------- junk checks
_SUFFIX = {"street": "st", "road": "rd", "avenue": "ave", "av": "ave", "drive": "dr", "lane": "ln", "court": "ct",
           "circle": "cir", "boulevard": "blvd", "place": "pl", "parkway": "pkwy", "highway": "hwy",
           "terrace": "ter", "trail": "trl", "pike": "pk", "way": "way", "north": "n", "south": "s", "east": "e",
           "west": "w"}
_TEST_DOMAINS = {"example.com", "example.org", "example.net", "test.com", "mailinator.com", "invalid", "test"}
_TEST_NAMES = {"test", "testing", "tester", "asdf", "asdfg", "qwerty", "zxcv", "lorem", "ipsum", "xxx", "aaa"}
_LISTING = re.compile(r"\b(listed with|already listed|is listed|it'?s listed|currently listed|on the mls|"
                      r"under contract with|listing agreement|my listing)\b", re.I)
_AGENT = re.compile(r"\b(realtor|real estate agent|listing agent|my agent|our agent)\b", re.I)
_NEGATE = {"no", "not", "dont", "don't", "without", "never", "didnt", "didn't", "avoid", "skip", "instead",
           "rather", "hate", "nor", "zero"}
_NOT_OWNER = re.compile(r"\b(i'?m not the owner|i am not the owner|not the owner|don'?t own (it|the house|this house))\b", re.I)
# Someone selling for a family member (a parent who died, an estate, a power of attorney) is not the owner of
# record and is often the best lead there is, so "not the owner" never flags them. avatars.says_inherited
# decides when that module is here; this list covers the community skill that carries this file without it,
# and the family and legal-authority words a death does not need (tests hold the two in step).
_ON_BEHALF = re.compile(
    r"\binherit\w*|\bprobat\w*|\bexecut(?:or|ors|rix)\b|\badministrat(?:or|rix) of\b|\bpersonal representative\b|"
    r"\bheirs?\b|(?<!real )(?<!real-)\bestates?\b|\bpassed away\b|\bpassed\b|\bdied\b|\bdying\b|\bdeceased\b|"
    r"\bfuneral\w*|\bwidow\w*|\bhospice\b|\bobituar\w*|\bno will\b|\bintestate\b|"
    r"\bpower of attorney\b|\bpoa\b|\bguardian\w*|\bconservator\w*|\btrustee\b|\bon behalf of\b|"
    r"\b(?:my|our|her|his)\s+(?:late\s+)?(?:mom|mother|mama|dad|father|papa|parents?|grand\w+|granny|nana|aunt|"
    r"uncle|husband|wife|spouse|brother|sister|son|daughter|family|in-laws?)\b|"
    r"\b(?:mom|mother|dad|father|parents?|grand\w+|aunt|uncle)(?:'s|s'|s|')\s+(?:house|home|place|property)\b|"
    r"\bfamily (?:house|home|property|farm|place)\b", re.I)
_LINK = re.compile(r"(https?://|www[.])", re.I)


def street_key(street: str) -> str:
    """A street line folded so '123 Example Street' and '123 example st.' compare equal."""
    toks = re.sub(r"[^a-z0-9 ]", " ", str(street or "").lower()).split()
    return " ".join(_SUFFIX.get(t, t) for t in toks)


def _when(v) -> datetime | None:
    if isinstance(v, datetime):
        return v if v.tzinfo else v.replace(tzinfo=timezone.utc)
    s = str(v or "").strip()
    if not s:
        return None
    try:
        w = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    return w if w.tzinfo else w.replace(tzinfo=timezone.utc)


def _counting_run(d: str) -> bool:
    """Digits that count straight up or straight down by one, wrapping past 9 to 0: what a person types into a
    form to get past it, never a number they answer."""
    steps = {(int(b) - int(a)) % 10 for a, b in zip(d, d[1:])}
    return steps in ({1}, {9})


def phone_ok(phone) -> bool:
    """A dialable US number: ten digits, area code and exchange starting 2 to 9, neither an N11 code, not all
    one digit and not a counting run (up or down by one)."""
    d = _digits(phone)
    if len(d) != 10:
        return False
    npa, nxx = d[:3], d[3:6]
    if npa[0] in "01" or nxx[0] in "01":
        return False
    if npa[1:] == "11" or nxx[1:] == "11":
        return False
    if len(set(d)) == 1 or _counting_run(d):
        return False
    return True


def fictional_phone(phone) -> bool:
    """555-0100 to 555-0199: numbers set aside for fiction and tests."""
    d = _digits(phone)
    return len(d) == 10 and d[3:6] == "555" and d[6:8] == "01"


def _production(profile: dict | None) -> bool:
    p = profile or {}
    biz = p.get("business") if isinstance(p.get("business"), dict) else {}
    return p.get("production") is True or biz.get("production") is True


def _area(profile: dict | None) -> dict:
    a = (profile or {}).get("service_area")
    return a if isinstance(a, dict) else {}


def _norm_place(v) -> str:
    s = re.sub(r"[^a-z ]", " ", str(v or "").lower())
    s = re.sub(r"\b(county|parish|co)\b", " ", s)
    return " ".join(s.split())


def _out_of_area(body: dict, profile: dict | None) -> bool:
    area = _area(profile)
    counties = {_norm_place(c) for c in area.get("counties") or [] if _norm_place(c)}
    zips = {re.sub(r"[^0-9]", "", str(z))[:5] for z in area.get("zips") or [] if re.sub(r"[^0-9]", "", str(z))}
    cities = {_norm_place(c) for c in area.get("cities") or [] if _norm_place(c)}
    state = str(area.get("state") or "").strip().upper()
    county_answer = _norm_place(_answers(body).get("county"))
    if county_answer:
        if county_answer in ("somewhere else", "somewhereelse", "other", "none of these"):
            return True
        if counties and county_answer not in counties:
            return True
    b_state = str(body.get("state") or "").strip().upper()
    if state and len(b_state) == 2 and b_state != state:
        return True
    b_zip = re.sub(r"[^0-9]", "", str(body.get("zip") or ""))[:5]
    if zips and len(b_zip) == 5 and b_zip not in zips:
        return True
    b_city = _norm_place(body.get("city"))
    if cities and not counties and not zips and b_city and b_city not in cities:
        return True
    return False


def _free_text(body: dict) -> str:
    b = body or {}
    return " ".join(str(b.get(k) or "") for k in ("situation", "message", "heard_about", "asking", "condition",
                                                  "timeline", "occupancy"))


def _agent_mentioned(text: str) -> bool:
    if _LISTING.search(text):
        return True
    for m in _AGENT.finditer(text):
        before = re.sub(r"[^a-z' ]", " ", text[:m.start()].lower()).split()[-4:]
        if not (set(before) & _NEGATE):
            return True
    return False


def _recent_bodies(recent) -> list[tuple[dict, str]]:
    out = []
    for r in recent or []:
        if not isinstance(r, dict):
            continue
        body = r.get("body") if isinstance(r.get("body"), dict) else (r.get("lead") if isinstance(r.get("lead"), dict) else r)
        out.append((body, str(r.get("status") or body.get("status") or "")))
    return out


def _duplicate(body: dict, recent) -> bool:
    phone = _digits(body.get("phone"))
    phone = phone if len(phone) == 10 else ""
    street = street_key(body.get("street"))
    zip5 = re.sub(r"[^0-9]", "", str(body.get("zip") or ""))[:5]
    if not phone and not street:
        return False
    at = _when(body.get("received_at")) or datetime.now(timezone.utc)
    since = at - timedelta(days=DUPLICATE_DAYS)
    for other, status in _recent_bodies(recent):
        if other is body or status in SKIP_RECENT:
            continue
        if other.get("key") and other.get("key") == body.get("key") and \
                other.get("received_at") == body.get("received_at"):
            continue                                       # the same lead read back
        w = _when(other.get("received_at"))
        if w is None or w < since or w > at:
            continue
        o_phone = _digits(other.get("phone"))
        if phone and o_phone == phone:
            return True
        o_street = street_key(other.get("street"))
        if street and o_street == street:
            o_zip = re.sub(r"[^0-9]", "", str(other.get("zip") or ""))[:5]
            if not (zip5 and o_zip and zip5 != o_zip):
                return True
    return False


def _test_or_bot(body: dict, profile: dict | None) -> bool:
    b = body or {}
    names = re.sub(r"[^a-z ]", " ", ("%s %s %s" % (b.get("first_name") or "", b.get("last_name") or "",
                                                   b.get("full_name") or "")).lower()).split()
    if names and set(names) & _TEST_NAMES:
        return True
    raw_name = "%s %s %s" % (b.get("first_name") or "", b.get("last_name") or "", b.get("full_name") or "")
    if _LINK.search(raw_name) or re.search(r"[.](com|net|org|ru|xyz)\b", raw_name.lower()):
        return True
    if len(_LINK.findall(str(b.get("message") or ""))) >= 2:
        return True
    if _production(profile):
        if fictional_phone(b.get("phone_given") or b.get("phone")):
            return True
        e = str(b.get("email") or "").strip().lower()
        if "@" in e:
            local, _, domain = e.partition("@")
            if domain in _TEST_DOMAINS or local in ("test", "testing", "fake", "noemail", "none"):
                return True
    return False


def on_behalf_of_family(text: str) -> bool:
    """True when the words say the person is selling for family or an estate ("it was my mom's, she passed
    away", "I'm the executor", "I have power of attorney for my dad"): such a seller is never "not the owner"."""
    t = " ".join(str(text or "").replace(chr(0x2019), "'").replace(chr(0x2018), "'").split())
    if not t:
        return False
    try:
        from . import avatars
        if avatars.says_inherited(t):
            return True
    except ImportError:
        pass
    return bool(_ON_BEHALF.search(t))


def junk_flags(body: dict, profile: dict | None = None, recent: list[dict] | None = None) -> list[str]:
    """What is wrong with a lead, in the fixed order of FLAGS. recent: leads already kept (history rows with
    a body, or bodies), for the 30-day repeat check. Nothing is deleted: a flagged lead is still kept and
    called; it just does not count as a clean lead or go to the ads as one."""
    b = body or {}
    out = []
    if _duplicate(b, recent):
        out.append("duplicate")
    if _out_of_area(b, profile):
        out.append("out_of_area")
    given = str(b.get("phone_given") or b.get("phone") or "").strip()
    if given and re.search(r"[0-9]", given) and not phone_ok(given):
        out.append("bad_phone")
    owner = str(_answers(b).get("owner") or "").strip().lower()
    said_no = owner in ("no", "no.", "nope") or owner.startswith("no,") or owner.startswith("no ")
    if (said_no or _NOT_OWNER.search(_free_text(b))) and not on_behalf_of_family("%s %s" % (_free_text(b), owner)):
        out.append("not_owner")
    if _agent_mentioned(_free_text(b)):
        out.append("listed_with_agent")
    if _test_or_bot(b, profile):
        out.append("test_or_bot")
    return out


def quality(body: dict, profile: dict | None = None, recent: list[dict] | None = None, now: datetime | None = None) -> dict:
    """The lead's quality block: {"junk": bool, "flags": [...], "checked_at": iso}."""
    flags = junk_flags(body, profile, recent)
    at = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"junk": bool(flags), "flags": flags, "checked_at": at}


def junk_words(flags: list[str]) -> str:
    """The flags in plain words for a note, or 'clean'."""
    return "; ".join(FLAG_WORDS.get(f, f.replace("_", " ")) for f in flags or []) or "clean"
