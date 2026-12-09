"""Reviews: read them from Google (the Business Profile API or SerpApi's public reviews), measure them
against the competitors on the map, and keep every reply and every review request inside the rules.

Portable: standard library only, no SiftStack imports (the community skills carry this file).

The rules a draft must pass, and why:
- A reply never confirms anything private about the seller. A house sale from an estate, a divorce, a
  foreclosure or a tax problem is the seller's business; a public reply that says "sorry for your
  loss" or names the street tells the whole town. Replies thank, address the experience, and invite a
  call when something went wrong.
- No incentive, ever, in a request or a reply: Google's policy forbids paying for reviews in any form,
  and the FTC rule on fake reviews (effective October 2024) makes conditional incentives illegal.
- No gating: the same request goes to every seller, never only the happy ones (Google forbids asking
  selectively, and a satisfaction screen before the link is gating).
- No stars asked for ("leave us five stars"), no wording that tells the seller what to write.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from . import textrules

STARS = {"ONE": 1, "TWO": 2, "THREE": 3, "FOUR": 4, "FIVE": 5}
REPLY_WORDS = 80          # the same ceiling compliance.LIMITS["review_reply_words"] holds a reply to
PRIVATE = re.compile(r"\b(probate|(?<!real )estate|inherit\w*|passed away|your (late|loss)|loss of|condolence\w*|funeral|"
                     r"divorce\w*|foreclos\w*|behind on|tax (lien|sale|debt)|lien|bankrupt\w*|evict\w*|"
                     r"code violation\w*|condemn\w*|hoard\w*|death|died|widow\w*)\b", re.I)
INCENTIVE = re.compile(r"\b(gift card|\$\s?\d+|discount|coupon|reward|raffle|drawing|chance to win|free (gift|dinner)|"
                       r"in exchange|we'?ll (pay|send you)|bonus|credit toward|cash for (a|your) review)\b", re.I)
GATING = re.compile(r"\b(if you (were|are) (happy|satisfied|pleased)|if you had a (great|good|positive)|"
                    r"5[- ]?star|five[- ]?star|only if|unhappy\? (call|text|email)|not happy\? (call|text|email)|"
                    r"before you (review|post)|rate us (a )?(5|five))\b", re.I)
STREET = re.compile(r"\b\d{2,6}\s+[A-Z][a-z]+(\s+[A-Z][a-z]+)*\s+(St|Street|Rd|Road|Ave|Avenue|Dr|Drive|Ln|Lane|Ct|Court|"
                    r"Blvd|Way|Pike|Hwy|Cir|Circle|Pl|Place|Trl|Trail)\b")


def _iso(value: str) -> str:
    v = str(value or "")
    for fmt in ("%Y-%m-%dT%H:%M:%S.%fZ", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%d"):
        try:
            return datetime.strptime(v, fmt).replace(tzinfo=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        except ValueError:
            continue
    return v


def from_serpapi(answer: dict) -> list[dict]:
    """google_maps_reviews rows in one shape: id, rating, text, at, author, reply."""
    out = []
    for r in answer.get("reviews") or []:
        out.append({"id": str(r.get("review_id") or r.get("link") or ""), "rating": int(r.get("rating") or 0),
                    "text": str(r.get("snippet") or (r.get("extracted_snippet") or {}).get("original") or ""),
                    "at": _iso(r.get("iso_date") or r.get("date") or ""), "author": (r.get("user") or {}).get("name", ""),
                    "reply": str((r.get("response") or {}).get("snippet") or ""), "replied": bool(r.get("response"))})
    return out


def from_gbp(rows: list[dict]) -> list[dict]:
    """Business Profile API (v4) reviews in the same shape. 'name' keeps the API path for the reply."""
    out = []
    for r in rows or []:
        rep = r.get("reviewReply") or {}
        out.append({"id": str(r.get("reviewId") or r.get("name") or ""), "name": r.get("name", ""),
                    "rating": STARS.get(str(r.get("starRating")), 0), "text": str(r.get("comment") or ""),
                    "at": _iso(r.get("createTime") or ""), "author": (r.get("reviewer") or {}).get("displayName", ""),
                    "reply": str(rep.get("comment") or ""), "replied": bool(rep.get("comment"))})
    return out


def stats(reviews: list[dict], days: int = 90, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    cutoff = (now - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    rated = [r for r in reviews if r.get("rating")]
    recent = [r for r in rated if r.get("at", "") >= cutoff]
    dist = {s: sum(1 for r in rated if r["rating"] == s) for s in range(1, 6)}
    last = max((r.get("at", "") for r in rated), default="")
    return {"count": len(rated), "average": round(sum(r["rating"] for r in rated) / len(rated), 2) if rated else None,
            "recent": len(recent), "per_month": round(len(recent) / (days / 30.0), 1),
            "replied_share": round(100.0 * sum(1 for r in rated if r.get("replied")) / len(rated), 1) if rated else 0.0,
            "last_review": last[:10], "distribution": dist,
            "unreplied_low": sum(1 for r in rated if r["rating"] <= 3 and not r.get("replied"))}


def gap(ours: dict, theirs: list[dict]) -> list[str]:
    """How the business's reviews compare with the competitors that own the map pack."""
    if not theirs:
        return []
    top = max(theirs, key=lambda d: d.get("reviews") or 0)
    lines = []
    if (ours.get("count") or 0) < (top.get("reviews") or 0):
        lines.append("%s has %s reviews to our %s" % (top.get("name"), top.get("reviews"), ours.get("count") or 0))
    avg = [t.get("rating") for t in theirs if t.get("rating")]
    if avg and ours.get("average") and ours["average"] < sum(avg) / len(avg):
        lines.append("our average %.1f is below the map pack's %.1f" % (ours["average"], sum(avg) / len(avg)))
    if ours.get("per_month") is not None and ours["per_month"] < 2:
        lines.append("about %.1f new reviews a month; the map rewards a steady flow" % ours["per_month"])
    return lines


def check_reply(text: str, review: dict | None = None) -> list[str]:
    out = list(textrules.common_problems(text))
    t = text or ""
    if not t.strip():
        return ["the reply is empty"]
    if len(t) > 4096:
        out.append("over Google's 4,096 character limit")
    if len(t.split()) > REPLY_WORDS:
        out.append("long for a review reply (%d words; keep it to %d or fewer)" % (len(t.split()), REPLY_WORDS))
    m = PRIVATE.search(t)
    if m:
        out.append("names something private about the seller ('%s'); a public reply never confirms it" % m.group(0))
    if STREET.search(t) or textrules.ZIP5.search(t):
        out.append("names a street or ZIP code")
    if INCENTIVE.search(t):
        out.append("mentions an incentive")
    if textrules.URL.search(t):
        out.append("carries a link")
    author = (review or {}).get("author", "")
    if author and len(author.split()) > 1 and author.split()[-1].lower() in t.lower() and len(author.split()[-1]) > 2:
        out.append("uses the reviewer's last name; first name only")
    return out


def check_request(text: str) -> list[str]:
    """A review request (text or email) after a closing."""
    out = list(textrules.common_problems(text))
    if INCENTIVE.search(text or ""):
        out.append("offers an incentive (against Google policy and the FTC rule)")
    if GATING.search(text or ""):
        out.append("gates or steers the review (asks only happy sellers, or asks for stars)")
    if PRIVATE.search(text or ""):
        out.append("names something private about the sale ('%s')" % PRIVATE.search(text).group(0))
    if "{link}" not in (text or "") and not textrules.URL.search(text or ""):
        out.append("no review link")
    return out


REQUEST_TEXTS = [
    "Hi {first}, it's {sender}. Thanks again for trusting us with the house. If you have a minute, would you "
    "share how it went? It helps other homeowners here know what to expect: {link}",
    "Hi {first}, {sender} here. I hope the move went smoothly. Would you mind leaving a quick review of your "
    "experience with us? Honest words help the next family decide: {link}",
    "{first}, thank you for working with us. If you're up for it, a short review of how the sale went would "
    "mean a lot: {link}",
]


ENTITY_WORDS = re.compile(r"\b(llc|inc|corp|co|company|trust|estate|properties|holdings|homes|group|partners|"
                          r"bank|church|ministries|fund|lp|ltd|team|google|user)\b", re.I)


def first_name(raw: str) -> str:
    """A first name fit to greet someone by, or "" when there is none: an initial, a company, a trust
    or a placeholder like "A Google User" gets no name rather than a wrong one."""
    s = (raw or "").strip()
    if not s or ENTITY_WORDS.search(s):
        return ""
    tok = s.split()[0].strip(".,")
    if len(tok) < 2 or not tok.replace("'", "").replace("-", "").isalpha():
        return ""
    return tok[:1].upper() + tok[1:].lower()


def request_text(first: str, sender: str, link: str, variant: int = 0) -> str:
    """The review request after a closing. With no first name the greeting drops the name, and with
    no sender the "it's ..." clause goes, so nothing reads "Hi there" or "it's us"."""
    t = REQUEST_TEXTS[variant % len(REQUEST_TEXTS)]
    name = first_name(first)
    who = (sender or "").strip()
    if not who:
        t = t.replace(", it's {sender}.", ".").replace(", {sender} here.", ".")
    if not name:
        t = t.replace("Hi {first}.", "Hi.").replace("Hi {first},", "Hi,").replace("{first}, thank you", "Thank you")
    return t.replace("{first}", name).replace("{sender}", who).replace("{link}", link or "{link}")


REPLY_GUIDE = """Write a reply to a Google review of a local company that buys houses from homeowners.
Rules: thank the reviewer by first name only; 2 to 4 short sentences; plain, warm, local; never mention
the property, the street, the price, or anything about the seller's circumstances (no estate, loss,
divorce, foreclosure, debts, repairs they could not afford); no links, no phone numbers unless the
review is unhappy (then invite them to call the office and give no number in the reply itself; the
profile shows it); never argue, never blame; no incentives; no em dashes; no emoji. For an unhappy
review: acknowledge, say what the company will do, invite a direct conversation. Return the reply only."""


def reply_prompt(review: dict, business_name: str, sender: str = "") -> tuple[str, str]:
    stars = review.get("rating") or 0
    user = ("Business: %s\nSigned by: %s\nStars: %s\nReviewer first name: %s\nReview text: %s"
            % (business_name, sender or "the team", stars, (review.get("author") or "").split(" ")[0],
               (review.get("text") or "(no text, stars only)")[:1500]))
    return REPLY_GUIDE, user


def template_reply(review: dict, sender: str = "") -> str:
    """A safe reply with no model at all, for when drafting is off or a draft failed its checks."""
    name = first_name(review.get("author") or "")
    stars = review.get("rating") or 0
    sign = ("\n" + sender.strip()) if (sender or "").strip() else ""
    to = (", " + name) if name else ""
    if stars >= 4:
        return "Thank you%s. It was a pleasure working with you, and we appreciate you taking the time to share this.%s" % (to, sign)
    if stars == 3:
        return ("Thank you for the feedback%s. We'd like to hear what we could have done better, so please give "
                "our office a call when you have a minute.%s" % (to, sign))
    opener = ("%s, we're" % name) if name else "We're"
    return ("%s sorry this wasn't the experience you expected. We take this seriously and would like to make "
            "it right, so please call our office so we can talk it through directly.%s" % (opener, sign))
