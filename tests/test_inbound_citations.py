"""The listings check (src/inbound/citations.py): which directory listing is the business's own, and which pages that
print its phone are worth a look. Zero network: a fake search answers; every business, phone and domain is invented
(the 865-555-01xx exchange, .example domains).

    .venv/Scripts/python.exe -m pytest tests/test_inbound_citations.py -q -p no:cacheprovider
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from inbound import citations  # noqa: E402

TRUTH = {"name": "Sample Home Buyers", "phone": "865-555-0123", "website": "https://sample-home-buyers.example",
         "address": "", "hide_address": True, "places": ["Knoxville", "Maryville", "Knox", "Knox County"]}


class FakeSerp:
    def __init__(self, answers):
        self.answers = answers
        self.asked = []

    def google(self, q, num=10, **kw):
        self.asked.append(q)
        for key, rows in self.answers.items():
            if key in q:
                return {"organic_results": rows}
        return {"organic_results": []}


def _row(result, directory):
    return next(r for r in result["rows"] if r["directory"] == directory)


def test_a_similar_name_elsewhere_is_not_our_listing():
    """Live 2026-12-08: a shorter version of our name on a Memphis Yelp page read as our Knoxville business, listed
    and consistent, and a "... Review" channel as its YouTube listing with the wrong name."""
    serp = FakeSerp({
        "yelp.com": [{"title": "Sample Buyers - Updated December 2026 - Memphis, Tennessee - Yelp",
                      "link": "https://m.yelp.com/biz/sample-buyers-memphis", "snippet": "Real estate services."}],
        "youtube.com": [{"title": "Sample Buyers Review - YouTube", "link": "https://www.youtube.com/@samplebuyersreview",
                         "snippet": "Videos about houses."}],
        "facebook.com": [{"title": "Sample Buyers | Maryville TN | Facebook",
                          "link": "https://www.facebook.com/samplebuyers", "snippet": "We buy houses for cash."}],
        "bbb.org": [{"title": "Sample Home Buyers | Better Business Bureau Profile", "link": "https://www.bbb.org/x",
                     "snippet": "Call (865) 555-0199."}],
    })
    r = citations.audit(serp, TRUTH, include_phone_search=False)
    yelp, yt = _row(r, "Yelp"), _row(r, "YouTube")
    assert yelp["status"] == "not found" and yelp["similar"] == "Sample Buyers"
    assert yt["status"] == "not found" and yt["similar"] == "Sample Buyers Review"
    fb = _row(r, "Facebook")
    assert fb["status"] in ("listed", "inconsistent") and not fb.get("similar"), "one of our towns ties it to us"
    bbb = _row(r, "Better Business Bureau")
    assert bbb["status"] == "inconsistent", "the exact name is ours whatever it shows; its phone differs"
    text = "\n".join(citations.summary(r))
    assert "Yelp: 'Sample Buyers' is a similar name" in text and "likely another business" in text


def test_phone_lookup_spam_is_counted_and_never_a_stray():
    """Live 2026-12-08: all 10 "our phone under another name" results were phone-lookup pages on storage buckets and
    throwaway domains."""
    spam = [{"title": "Who called me? 865-555-0123", "link": "https://s3-external-1.amazonaws.com/phone11ab/index.html?x",
             "snippet": "(865) 555-0123"},
            {"title": "865-555-0123 lookup", "link": "http://www.phonelookupab12cd.cfd/", "snippet": ""},
            {"title": "Number 8655550123", "link": "https://somethingodd.cyou/", "snippet": ""},
            {"title": "Reverse search", "link": "https://www.reversenumbers.example/8655550123", "snippet": ""}]
    real = [{"title": "Old Name House Co - Directory", "link": "https://dir.example.net/old-name",
             "snippet": "(865) 555-0123"}]
    serp = FakeSerp({'"865-555-0123"': spam + real})
    r = citations.audit(serp, TRUTH, directories=[("Yelp", "yelp.com", "why")], include_phone_search=True)
    assert [s["url"] for s in r["stray"]] == ["https://dir.example.net/old-name"]
    assert r["stray_junk"] == 4
    text = "\n".join(citations.summary(r))
    assert "4 phone lookup pages also print our phone" in text and "nothing to fix there" in text
    assert citations.junk("https://bucket.storage.googleapis.com/x") and not citations.junk("https://www.yelp.com/biz/x")


def test_what_ties_a_listing_to_the_business():
    hit = {"url": "https://dir.example.net/x", "title": "Sample Buyers", "snippet": "Call (865) 555-0123 today."}
    assert citations.shows_ours(hit, TRUTH) == "phone"
    assert citations.shows_ours(dict(hit, snippet="See sample-home-buyers.example"), TRUTH) == "site"
    assert citations.shows_ours(dict(hit, snippet="Serving Knox County"), TRUTH) == "place"
    assert citations.shows_ours(dict(hit, snippet="Serving Memphis"), TRUTH) == ""
    assert citations.shows_ours(dict(hit, snippet="Knoxvilleish"), TRUTH) == "", "a town counts as a whole word"
