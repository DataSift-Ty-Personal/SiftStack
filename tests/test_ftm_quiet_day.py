"""A day with nothing new is proven quiet or it stays red.

Until 2026-12-03 any run that found no new notice was EMPTY, so Thanksgiving, a Sunday and two ordinary
days read red in one week, and the same red is what a dead scrape says. Now the searches have to prove
it: every one opened, with rows on its grid, and every row settled. Zero network; the web page is a fake.

Run: python -m pytest tests/test_ftm_quiet_day.py
"""
import asyncio
import os
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import ftm_runner as R  # noqa: E402
import scraper  # noqa: E402

SEARCHES = [SimpleNamespace(saved_search_name=n, county=c, notice_type=t) for n, c, t in (
    ("Foreclosure V2 Knox", "Knox", "foreclosure"), ("Probate V2 Knox", "Knox", "probate"))]


def row(rows=20, settled=None, opened=0, **kw):
    return dict({"reached": True, "pages": 1, "rows": rows, "notices": 0,
                 "settled": rows if settled is None else settled, "opened": opened}, **kw)


def stats(**over):
    base = {"Foreclosure V2 Knox": row(37, opened=2), "Probate V2 Knox": row(32)}
    base.update(over)
    return base


# ── the proof ─────────────────────────────────────────────────────────


def test_every_search_read_to_the_last_row_is_a_quiet_day():
    said, why = R._quiet_day(SEARCHES, stats())
    assert not why and said.startswith("nothing new: 2 opened today and thrown out")
    assert "the rest handled before (69 rows read on 2 searches)" in said
    said, why = R._quiet_day(SEARCHES, {"Foreclosure V2 Knox": row(37), "Probate V2 Knox": row(32)})
    assert not why and said == "nothing new: every notice was handled before (69 rows read on 2 searches)"
    # A slow site: the first page is read at 10 rows and again at 50. Rows are never called notices.
    said, why = R._quiet_day(SEARCHES, {"Foreclosure V2 Knox": row(47), "Probate V2 Knox": row(42)})
    assert not why and "89 rows read" in said


@pytest.mark.parametrize("broken, words", [
    ({}, "never opened"),                                          # missing from the dropdown
    (row(0), "nothing on it"),                                     # a two-week window is never empty
    (row(32, settled=30), "2 of its 32 notices could not be read"),  # the gate, a timeout, a lost grid
    (row(32, window_failed=True), "date window"),
    (dict(row(32), reached=False), "never opened"),
])
def test_a_search_that_was_not_read_in_full_proves_nothing(broken, words):
    said, why = R._quiet_day(SEARCHES, stats(**{"Probate V2 Knox": broken}))
    assert said == "" and words in why and why.startswith("Probate V2 Knox"), "the search is named"


def test_many_notices_opened_and_none_kept_is_a_broken_filter_not_a_quiet_day():
    said, why = R._quiet_day(SEARCHES, stats(**{"Foreclosure V2 Knox": row(37, opened=R.ALL_DROPPED_SUSPECT)}))
    assert said == "" and "check the filters" in why


def test_no_searches_prove_nothing():
    assert R._quiet_day([], {}) == ("", "no search was run")


# ── the stage ─────────────────────────────────────────────────────────


def args(**kw):
    base = dict(commit=True, no_upload=False, counties=None, types=None, since=None, no_proxy=True, max_notices=0,
                mode="daily", backfill_months=0, backfill_offset=0, deep_heirs=False)
    base.update(kw)
    return SimpleNamespace(**base)


@pytest.fixture
def stage(monkeypatch):
    """The real notices stage over a scrape that finds nothing, with what it saved recorded."""
    saved = {"seen": None, "last_run": 0}

    def run(search_stats, **kw):
        async def scrape_all(**kwargs):
            scraper.SEARCH_STATS.clear()
            scraper.SEARCH_STATS.update(search_stats)
            kwargs["seen_ids"]["584357"] = "2026-12-01"          # opened today and thrown out
            return []
        monkeypatch.setattr(scraper, "scrape_all", scrape_all)
        monkeypatch.setattr(scraper, "load_seen_ids", lambda: {"580928": "2026-11-13"})
        monkeypatch.setattr(scraper, "save_seen_ids", lambda seen: saved.update(seen=dict(seen)))
        monkeypatch.setattr(scraper, "save_last_run_date", lambda: saved.update(last_run=saved["last_run"] + 1))
        monkeypatch.setattr(scraper, "SUBSCRIPTION", {})
        monkeypatch.setattr(scraper, "DAILY_WINDOW_NOTE", [])
        monkeypatch.setattr(R.config, "SAVED_SEARCHES", SEARCHES)
        return R._stage_notices(args(**kw)), saved
    yield run
    scraper.SEARCH_STATS.clear()


def test_a_proven_quiet_day_is_ok_and_keeps_what_it_threw_out(stage):
    res, saved = stage(stats())
    assert res.status == "ok" and res.records == 0 and res.detail.startswith("nothing new")
    assert saved["seen"] == {"580928": "2026-11-13", "584357": "2026-12-01"}, "a notice thrown out is not opened again tomorrow"
    assert saved["last_run"] == 1


def test_a_dry_run_saves_nothing(stage):
    res, saved = stage(stats(), commit=False)
    assert res.status == "ok" and saved == {"seen": None, "last_run": 0}


def test_an_unproven_day_stays_empty_and_says_why(stage):
    res, saved = stage(stats(**{"Probate V2 Knox": row(32, settled=0)}))
    assert res.status == "empty" and "0 notices scraped" in res.detail
    assert "Probate V2 Knox: 32 of its 32 notices could not be read" in res.detail
    assert saved == {"seen": None, "last_run": 0}


def test_a_backfill_month_is_never_called_quiet(stage):
    res, _ = stage(stats(), backfill_months=1)
    assert res.status == "empty"


# ── the counting, on the real results page ────────────────────────────


class Row:
    def __init__(self, page, i):
        self.page, self.i = page, i

    async def evaluate(self, js):
        nid, day = self.page.rows[self.i]
        return "Published: %s" % day if "innerText" in js else '<a href="Details.aspx?SID=%s&amp;ID=%s">' % (self.page.sid, nid)


class Button:
    def __init__(self, page, i):
        self.page, self.i = page, i

    async def evaluate_handle(self, js):
        return Row(self.page, self.i)

    async def click(self):
        self.page.clicks += 1
        if self.page.rows[self.i][0] in self.page.broken:
            raise scraper.PwTimeout("the notice never loaded")
        self.page.url = "https://example.com/Details.aspx?ID=%s" % self.page.rows[self.i][0]


class Page:
    """A results grid of (notice id, published day); ids in `broken` never open."""

    def __init__(self, rows, broken=(), sid="n4nzyyrajobdj1vkn5dgt32v"):
        self.rows, self.broken, self.url = rows, set(broken), "https://example.com/Search.aspx"
        self.sid, self.clicks = sid, 0

    async def wait_for_selector(self, *a, **k):
        return True

    async def wait_for_load_state(self, *a, **k):
        return None

    async def wait_for_function(self, *a, **k):
        return True

    async def query_selector_all(self, sel):
        return [Button(self, i) for i in range(len(self.rows))]

    async def query_selector(self, sel):
        return object()                          # the notice's words are already visible: no gate to solve

    async def go_back(self):
        self.url = "https://example.com/Search.aspx"


@pytest.fixture
def read_page(monkeypatch):
    async def nothing(*a, **k):
        return None

    async def parsed(page, county, notice_type, key):
        words = "" if page.url.endswith("ID=99") else "IN THE JUVENILE COURT, a notice that is not a foreclosure"
        return SimpleNamespace(raw_text=words, date_published="", notice_type=notice_type, source_url=page.url, address="")
    monkeypatch.setattr(scraper, "delay", nothing)
    monkeypatch.setattr(scraper, "parse_notice_page", parsed)
    monkeypatch.setattr(scraper, "is_valid_foreclosure", lambda n: False)
    monkeypatch.setattr(scraper.config, "SCRAPE_BACKEND", "playwright")

    def run(page, seen):
        scraper.SEARCH_STATS.clear()
        kept = asyncio.run(scraper._scrape_results_page(page, SEARCHES[0], None, None, seen, {}))
        return kept, scraper.SEARCH_STATS["Foreclosure V2 Knox"]
    yield run
    scraper.SEARCH_STATS.clear()


def test_rows_handled_before_and_rows_opened_today_are_both_settled(read_page):
    seen = {"11": "2026-11-27", "12": "2026-11-27"}
    kept, st = read_page(Page([("11", "11/27/2026"), ("12", "11/27/2026"), ("13", "12/1/2026")]), seen)
    assert kept == [] and (st["rows"], st["settled"], st["opened"]) == (3, 3, 1)
    assert "13" in seen


def test_a_session_id_that_starts_with_a_digit_is_never_read_as_the_notice_id(read_page):
    page = Page([("11", "11/27/2026"), ("12", "11/27/2026")], sid="4nzyyrajobdj1vkn5dgt32v0")
    _, st = read_page(page, {"11": "2026-11-27", "12": "2026-11-27"})
    assert page.clicks == 0, "handled notices are skipped from the grid, not opened again"
    assert (st["rows"], st["settled"], st["opened"]) == (2, 2, 0)


def test_a_row_that_never_opens_is_not_settled(read_page):
    _, st = read_page(Page([("11", "11/27/2026"), ("14", "12/1/2026")], broken={"14"}), {"11": "2026-11-27"})
    assert (st["rows"], st["settled"], st["opened"]) == (2, 1, 0)


def test_a_page_with_no_words_on_it_was_not_read(read_page):
    _, st = read_page(Page([("99", "12/1/2026")]), {})
    assert (st["rows"], st["settled"], st["opened"]) == (1, 0, 0)
