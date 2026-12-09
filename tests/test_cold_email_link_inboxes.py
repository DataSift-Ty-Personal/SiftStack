"""The homeowner cold email campaign never takes the inboxes kept apart for link outreach (2026-12-07).

campaign.body_for and setup_accounts used to take every inbox in the Instantly workspace, so rebuilding the homeowner
campaign or its inbox settings would have swept the link inboxes in, and the link release refuses an inbox two
campaigns share. With no link inboxes named, nothing changes. Zero network: a fake Instantly client.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "src", ROOT / "src" / "cold_email"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import campaign  # noqa: E402
import linkreplies  # noqa: E402
import setup_accounts  # noqa: E402


class FakeInstantly:
    def accounts(self):
        return [{"email": "sam@example.com"}, {"email": "Links@Example.net"}, {"email": "jo@example.com"}]


def _no_profile_links(monkeypatch):
    monkeypatch.setenv("INBOUND_PROFILE_JSON", "{}")


def test_link_inboxes_come_from_the_setting_when_the_profile_names_none(monkeypatch):
    _no_profile_links(monkeypatch)
    monkeypatch.setenv("INBOUND_LINK_ACCOUNTS", "links@example.net, not-an-inbox")
    assert linkreplies.link_inboxes() == {"links@example.net"}


def test_the_profile_list_wins_over_the_setting(monkeypatch):
    monkeypatch.setenv("INBOUND_PROFILE_JSON", '{"links": {"sending_accounts": ["outreach@example.org"]}}')
    monkeypatch.setenv("INBOUND_LINK_ACCOUNTS", "links@example.net")
    assert linkreplies.link_inboxes() == {"outreach@example.org"}


def test_the_homeowner_inboxes_leave_out_the_link_inboxes(monkeypatch):
    _no_profile_links(monkeypatch)
    monkeypatch.setenv("INBOUND_LINK_ACCOUNTS", "links@example.net")
    got = [a["email"] for a in setup_accounts.homeowner_accounts(FakeInstantly())]
    assert got == ["sam@example.com", "jo@example.com"]


def test_with_no_link_inboxes_every_inbox_is_the_homeowner_campaigns(monkeypatch):
    _no_profile_links(monkeypatch)
    monkeypatch.delenv("INBOUND_LINK_ACCOUNTS", raising=False)
    assert len(setup_accounts.homeowner_accounts(FakeInstantly())) == 3


def test_the_campaign_body_lists_only_the_homeowner_inboxes(monkeypatch):
    _no_profile_links(monkeypatch)
    monkeypatch.setenv("INBOUND_LINK_ACCOUNTS", "links@example.net")
    monkeypatch.setattr(campaign, "address", lambda: "PO Box 100, Knoxville, TN 37901")
    monkeypatch.setattr(campaign.emailcopy, "audit", lambda addr: [])
    body = campaign.body_for(FakeInstantly(), "Agency queue email 1")
    assert body["email_list"] == ["jo@example.com", "sam@example.com"]
