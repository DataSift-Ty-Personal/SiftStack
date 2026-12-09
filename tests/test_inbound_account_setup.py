"""The inbound team's DataSift setup (src/inbound/account_setup.py), the business profile and lead hook
secret in the secret sync, and the install's inbound step. Zero network: a fake account."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "src", ROOT / "deploy"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from inbound import account_setup as acs  # noqa: E402
from inbound import intake  # noqa: E402


class FakeAccount:
    """The four list routes, the user route and the four create routes, as DataSift answers them."""

    def __init__(self, lists=(), tags=(), fields=(), groups=(), refuse_fields=False):
        self.lists = [{"title": t, "uuid": "list-%d" % i} for i, t in enumerate(lists)]
        self.tags = [{"title": t, "uuid": "tag-%d" % i} for i, t in enumerate(tags)]
        self.fields = [{"label": lab, "uuid": "field-%d" % i, "field_type": kind} for i, (lab, kind) in enumerate(fields)]
        self.groups = [{"id": 100 + i, "label": g} for i, g in enumerate(groups)]
        self.refuse_fields = refuse_fields
        self.writes = []

    def call(self, path, method="GET", body=None):
        if method == "GET":
            if path.startswith("/api/internal/list/"):
                return {"results": list(self.lists)}
            if path.startswith("/api/internal/tag/"):
                return {"results": list(self.tags)}
            if path.startswith("/api/internal/custom-fields/group/"):
                return list(self.groups)
            if path.startswith("/api/internal/custom-fields/"):
                return {"results": list(self.fields)}
            if path.startswith("/api/internal/user/"):
                return {"first_name": "Pat", "last_name": "Sample"}
            raise AssertionError("unexpected read %s" % path)
        self.writes.append((method, path, body))
        assert method == "POST", "the setup only ever creates"
        if path == "/api/internal/list/":
            row = {"title": body["title"], "uuid": "list-new-%d" % len(self.lists)}
            self.lists.append(row)
            return row
        if path == "/api/internal/tag/":
            row = {"title": body["title"], "uuid": "tag-new-%d" % len(self.tags)}
            self.tags.append(row)
            return row
        if self.refuse_fields:
            raise RuntimeError("HTTP 403: You do not have permission to perform this action.")
        if path == "/api/internal/custom-fields/group/":
            row = {"id": 200 + len(self.groups), "label": body["label"]}
            self.groups.append(row)
            return row
        if path == "/api/internal/custom-fields/":
            assert body["group_id"] in {g["id"] for g in self.groups}
            row = {"label": body["label"], "uuid": "field-new-%d" % len(self.fields), "field_type": body["field_type"]}
            self.fields.append(row)
            return row
        raise AssertionError("unexpected write %s" % path)


def said(lines):
    return lambda text: lines.append(str(text))


def test_wanted_is_what_the_intake_writes():
    w = acs.wanted()
    assert w["list"] == intake.LIST == "Inbound"
    tags = w["tags"]
    assert tags[0] == "Inbound" and "Inbound - Google Ads" in tags and "Inbound - GBP Call" in tags
    assert "Inbound - Unknown" in tags and "Text Consent" in tags and "Story Permission" in tags
    assert len(tags) == len({t.lower() for t in tags}) == 1 + len(intake.TAG_NAMES) + 2
    for key in intake.TAG_NAMES:
        assert intake.tag_for(key) in tags
    labels = [lab for lab, _ in w["fields"]]
    assert labels[:9] == list(intake.FIELDS.values())
    assert {grp for lab, grp in w["fields"] if lab in intake.FIELDS.values()} == {"Inbound Leads"}
    assert {lab for lab, grp in w["fields"] if grp == "Deal Source"} == set(intake._deal_labels().values())


def test_story_tag_follows_its_setting(monkeypatch):
    monkeypatch.setenv("INBOUND_STORY_CONSENT_TAG", "Story OK")
    assert "Story OK" in acs.wanted()["tags"] and "Story Permission" not in acs.wanted()["tags"]


def test_a_plan_writes_nothing_and_names_every_piece():
    acct, out = FakeAccount(), []
    assert acs.run(acct, commit=False, say=said(out)) == 0
    assert acct.writes == []
    text = "\n".join(out)
    assert "Inbound setup: 0 of 38 pieces are there." in text
    assert "list  Inbound (to make)" in text and "tag   Inbound - Meta Ads (to make)" in text
    assert "field Lead Source, text, in the group Inbound Leads (to make)" in text
    assert "Nothing was written" in text and "DataSift account: Pat Sample" in text


def test_commit_makes_everything_once_and_reads_it_back():
    acct, out = FakeAccount(), []
    assert acs.run(acct, commit=True, say=said(out)) == 0
    kinds = [path for _, path, _ in acct.writes]
    assert kinds.count("/api/internal/list/") == 1
    assert kinds.count("/api/internal/tag/") == 26
    assert kinds.count("/api/internal/custom-fields/group/") == 2
    assert kinds.count("/api/internal/custom-fields/") == 11
    assert all(body["field_type"] == "text" for _, path, body in acct.writes if path == "/api/internal/custom-fields/")
    assert "Read back: the list, all 26 tags and all 11 fields are there." in "\n".join(out)
    again = []
    before = len(acct.writes)
    assert acs.run(acct, commit=True, say=said(again)) == 0
    assert len(acct.writes) == before and "Nothing to make." in "\n".join(again)


def test_what_exists_is_left_alone_and_matched_without_case():
    acct = FakeAccount(lists=["inbound"], tags=["INBOUND", "inbound - google ads"],
                       fields=[("lead source", "select"), ("Deal Channel", "text")], groups=["Deal Source"])
    out = []
    assert acs.run(acct, commit=True, say=said(out)) == 0
    titles = [body.get("title") or body.get("label") for _, _, body in acct.writes]
    assert "Inbound" not in titles and "Inbound - Google Ads" not in titles
    assert "Lead Source" not in titles and "Deal Channel" not in titles and "Deal Source" not in titles
    assert all(method == "POST" for method, _, _ in acct.writes), "nothing that exists is changed"
    assert any("Lead Source" in line and "there, but a select field" in line and "change it to Text" in line for line in out)


def test_a_refused_field_route_says_the_app_steps_and_still_makes_the_rest():
    acct, out = FakeAccount(refuse_fields=True), []
    assert acs.run(acct, commit=True, say=said(out)) == 2
    assert acct.lists and len(acct.tags) == 26 and not acct.fields
    text = "\n".join(out)
    assert "could not make the field group Inbound Leads" in text and "Settings, then Custom Fields" in text
    assert "Read back: still missing" in text and "the field Lead Source" in text


def test_no_key_is_said_not_guessed():
    out = []
    assert acs.run(None, commit=True, say=said(out)) == 3
    assert "REISIFT_API_KEY" in out[0]


# ---------------------------------------------------------------------- the secret sync
def _profile(tmp_path, data):
    (tmp_path / "config").mkdir(exist_ok=True)
    (tmp_path / "config" / "inbound_profile.json").write_text(
        data if isinstance(data, str) else json.dumps(data, indent=2), encoding="utf-8")


def test_the_profile_travels_as_one_line_and_never_the_example(tmp_path):
    import sync_agents_secrets as sync
    assert sync.inbound_profile({}, tmp_path)[0] == ""
    _profile(tmp_path, {"business": {"name": "Sample Realty Group", "phone": "555-010-0100"}})
    prof, where = sync.inbound_profile({}, tmp_path)
    assert where == "config/inbound_profile.json" and "\n" not in prof
    assert json.loads(prof)["business"]["name"] == "Sample Realty Group"
    _profile(tmp_path, {"business": {"name": "Demo Co", "example": True}})
    prof, why = sync.inbound_profile({}, tmp_path)
    assert prof == "" and "example" in why
    _profile(tmp_path, {"business": {"phone": "555-010-0100"}})
    assert "business.name" in sync.inbound_profile({}, tmp_path)[1]
    _profile(tmp_path, "{not json")
    assert "not valid JSON" in sync.inbound_profile({}, tmp_path)[1]
    env = {"INBOUND_PROFILE_JSON": json.dumps({"business": {"name": "Set In Env"}})}
    prof, where = sync.inbound_profile(env, tmp_path)
    assert json.loads(prof)["business"]["name"] == "Set In Env" and where == "INBOUND_PROFILE_JSON in .env"


def test_the_lead_hook_secret_is_made_once(tmp_path):
    import sync_agents_secrets as sync
    env_file = tmp_path / ".env"
    env_file.write_text("ANTHROPIC_API_KEY=x\n", encoding="utf-8")
    env = {}
    assert sync.ensure_inbound_hook_secret(env_file, env) is True
    first = env["INBOUND_HOOK_SECRET"]
    assert len(first) >= 30 and ("INBOUND_HOOK_SECRET=%s\n" % first) in env_file.read_text(encoding="utf-8")
    assert sync.ensure_inbound_hook_secret(env_file, env) is False and env["INBOUND_HOOK_SECRET"] == first
    assert env_file.read_text(encoding="utf-8").count("INBOUND_HOOK_SECRET=") == 1


# ---------------------------------------------------------------------- the install's inbound step
def test_the_install_step(monkeypatch, tmp_path):
    import agents_up
    import sync_agents_secrets as sync
    rows = []
    plan = agents_up.Plan(commit=True)
    plan.say = lambda step, state, detail="": rows.append((step, state, detail))
    monkeypatch.setattr(sync, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(sync.inbound_profile, "__defaults__", (tmp_path,))
    agents_up.inbound_step(plan, {}, "https://sample-team.fly.dev", True)
    assert rows == [("inbound", "skipped", rows[0][2])] and "business profile" in rows[0][2]

    _profile(tmp_path, {"business": {"name": "Sample Realty Group"}})
    rows.clear()
    agents_up.inbound_step(plan, {"INBOUND_HOOK_SECRET": "zz-not-shown-zz"}, "https://sample-team.fly.dev", True)
    assert [r[:2] for r in rows] == [("inbound", "ok"), ("leads", "ok"), ("crm", "later")]
    assert "<INBOUND_HOOK_SECRET from .env>" in rows[1][2] and "zz-not-shown-zz" not in " ".join(r[2] for r in rows)

    calls = []
    monkeypatch.setattr(agents_up, "sh", lambda cmd, timeout=180, env=None: (calls.append(cmd) or 0,
                        "Inbound setup: 12 of 38 pieces are there.\nRead back: the list, all 26 tags and all 11 fields are there."))
    rows.clear()
    agents_up.inbound_step(plan, {"REISIFT_API_KEY": "k"}, "https://sample-team.fly.dev", True)
    assert rows[-1][:2] == ("crm", "done") and calls[-1][-2:] == ["setup", "--commit"]
    monkeypatch.setattr(agents_up, "sh", lambda cmd, timeout=180, env=None: (calls.append(cmd) or 2,
                        "Read back: still missing the field Lead Source."))
    rows.clear()
    agents_up.inbound_step(plan, {"REISIFT_API_KEY": "k"}, "https://sample-team.fly.dev", False)
    assert rows[-1][:2] == ("crm", "FAILED") and calls[-1][-1] == "setup"
