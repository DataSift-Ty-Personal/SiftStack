"""Pull property ids into a DataSift account so its own unlimited skip trace runs, then read the phones back.

Input is any JSON list whose rows carry a `dataflik_id`: a pool from ai_pools.py, the `properties` index
behind the opensearch MCP, a SiftMap export, a saved cohort. Nothing outside DataSift is called (no
Tracerfy, no Trestle, no vendor spend). The route is d4d_call_list's, verified 2026-09-11 on 1,714 records
and 2026-09-30 on 30,000: add-properties-by-query with an ids-typed address list lands the records (async,
about 100-250 a minute on data+staging), attaches the list to ids that were already records, and the add
skip traces new records on its own on the unlimited plan at $0.

  python src/pull_by_ids.py --ids <pool.json> --list "<name>"                  # dry: the quote, nothing written
  python src/pull_by_ids.py --ids <pool.json> --list "<name>" --commit         # probe one, send the rest, wait
  python src/pull_by_ids.py --ids <pool.json> --list "<name>" --phase qa       # list count, untraced count
  python src/pull_by_ids.py --ids <pool.json> --list "<name>" --phase phones   # read DataSift's phones back

Which account
  default          your own: REISIFT_API_KEY in .env (the account the key belongs to)
  --key-env NAME   another account by its Open API key (.env NAME) plus --expect-email <the key owner's email>; the
                   search and the add route both take the key (verified 2026-11-05)
  --target EMAIL   staff only: an allowlisted account by a pasted bearer token in REISIFT_TARGET_JWT_FILE; the
                   token's email AND account id must match before anything is written

pull    the dry run asks DataSift's documented quote how many new records the pull would add and how much of
        the record allowance is left, and stops there. --commit refuses on that same quote (more than the
        allowance left, a shortfall, more new records than --approve), then probes one new id with a
        read-back and sends the rest in chunks. Ids that were already records go
        through the add route too (--existing add, the Sep 2026 route) or get the list one record at a
        time (--existing attach). Resumable: an id is never sent twice.
qa      how many records the list holds and how many the skip trace has not reached yet. Read-only.
skiptrace  trace the list's untraced records (an existing record that only gets the list is never traced).
        Guarded: a free estimate (a metered plan's estimate carries a cost and refuses) no wider than the
        list's own untraced count, and that count read before and after. Dry by default.
phones  read each record's owner phones, which is what DataSift's skip trace wrote. Read-only and about
        two records a second, so a 20,000 pool takes hours.

The add's own skip trace lags: 2 of 7 new records still sat at owner.skiptraced false with 0 attempts 10
minutes after landing (2026-11-05) and were traced within the hour. An untraced record reads like a no-hit
one, so qa and phones both count them. The skip-trace route ignores a uuid scope and once traced a whole account
(datasift_skiptrace.py); only a list-query scope confirmed by an estimate is safe there.

State lives in output/pull_by_ids/[<account>/]<ids folder>_<ids file stem>/. The folder is part of the
name because two pools both called investor.json once shared one state file: the second pool's probe read
the first pool's and was skipped (2026-11-05).
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import d4d_call_list as d4d  # noqa: E402
from d4d_call_list import Api, attach_to_record, env  # noqa: E402  (the uploader, loaded on first use)


def _sp():
    """siftmap_pull, loaded only for the staff --target path (a pasted token reaches SiftMap through its Map).
    The allowance comes off the documented quote on every path."""
    import siftmap_pull  # noqa: PLC0415
    return siftmap_pull

# Same allowlist as franklin_top30k.TARGETS: a pasted token may only ever write to one of these.
TARGETS = {"staging@example.com": "00000000-0000-0000-0000-000000000001",
           "data-staging@example.com": "00000000-0000-0000-0000-000000000002"}


class _SessionApi:
    """reisift_session.Session shaped like datasift_api_upload.Api, so d4d._call, attach_to_record and
    siftmap_pull.Map run on a pasted token. Session.call takes method/body as keywords and the method
    override as its own argument, and raises SessionError ("HTTP 429 on ...") where d4d._call's backoff
    expects ApiError; calling it the Api way raised a TypeError before the first write (caught 2026-11-05)."""

    def __init__(self, session):
        self.s, self.api_key = session, ""

    @property
    def token(self):
        return self.s.token

    def _mint(self):
        self.s._mint()

    def call(self, path, method="GET", body=None, _retry=True, headers=None):
        from datasift_api_upload import ApiError
        from reisift_session import SessionError
        try:
            return self.s.call(path, method=method, body=body,
                               method_override=(headers or {}).get("x-http-method-override"))
        except SessionError as e:
            hit = re.search(r"HTTP (\d{3})", str(e))
            if not hit:
                raise
            raise ApiError(int(hit.group(1)), method, path, str(e)) from e


class _MapSearch:
    """search_by_ids / poll_saved call `_request`; siftmap_pull.Map speaks a key and a pasted JWT alike."""

    def __init__(self, api):
        self.map = _sp().Map(api)

    def _request(self, path, method="POST", body=None):
        return self.map._post(path, body or {})


def clients(args) -> tuple:
    """(CRM client, SiftMap client) for the target: prod-account's default login, a --key-env key, or a --target token."""
    if args.target:
        if args.target not in TARGETS:
            raise SystemExit("REFUSING: %s is not an allowed target %s" % (args.target, sorted(TARGETS)))
        f = os.environ.get("REISIFT_TARGET_JWT_FILE", "").strip()
        if f and not os.environ.get("REISIFT_TARGET_JWT"):
            os.environ["REISIFT_TARGET_JWT"] = Path(f).read_text(encoding="utf-8").strip()
        try:
            from reisift_session import Session
        except ImportError:  # staff-only: the public release leaves it out
            raise SystemExit("--target is a staff path (a pasted token on another account) and is not in this "
                             "copy of SiftStack: use --key-env with the account's Open API key") from None
        s = Session(target_email=args.target)
        ident = s.verify_target()
        d4d.gate(ident.get("account") == TARGETS[args.target],
                 "token account %s is not %s (%s)" % (ident.get("account"), args.target, TARGETS[args.target]))
        api = _SessionApi(s)
        return api, _MapSearch(api)
    if not args.key_env:
        return Api(), d4d._siftmap()
    key = (os.environ.get(args.key_env) or env().get(args.key_env) or "").strip()
    d4d.gate(bool(key), "%s is not set; put the account's Open API key in .env" % args.key_env)
    from siftmap_standalone import SiftMapClient
    return Api(api_key=key), SiftMapClient(key, min_interval=0.5)


def verify_account(api, expect: str, commit: bool) -> None:
    """The key decides which account gets written, so the key's own user must be the one named before
    anything is. The published API answers who a key belongs to (GET /api/internal/user/, the key's
    own user); it has no route that lists an account's users, so --expect-email is the key owner's
    email, which is the stricter check of the two anyway."""
    r = d4d._call(api, "/api/internal/user/")
    own = str((r or {}).get("email") or "").strip().lower() if isinstance(r, dict) else ""
    ok = bool(expect) and expect.strip().lower() == own
    print("target account: the key belongs to %s; %s %s" % (
        own or "an unknown user", expect or "no --expect-email given", "matches" if ok else "does not match"))
    if commit:
        d4d.gate(ok, "refusing to write: --expect-email must be the email of the user the key belongs to")


def load_ids(path: Path) -> list:
    rows = json.loads(path.read_text(encoding="utf-8"))
    ids = []
    for r in rows:
        i = r.get("dataflik_id") if isinstance(r, dict) else r
        if i not in (None, "") and str(i) not in ids:
            ids.append(str(i))
    d4d.gate(bool(ids), "no dataflik_id in %s" % path)
    return ids


def saved_uuids(m, ids: list) -> tuple:
    """(id -> saved_uuid for ids already in the account, ids SiftMap does not know at all)."""
    saved, seen = {}, set()
    for i in range(0, len(ids), 100):
        for h in d4d.search_by_ids(m, ids[i:i + 100]):
            seen.add(str(h.get("id")))
            if h.get("saved") and h.get("saved_uuid"):
                saved[str(h.get("id"))] = h["saved_uuid"]
        if i and i % 5000 == 0:
            print("  checked %d of %d ids" % (i, len(ids)), flush=True)
    return saved, [i for i in ids if i not in seen]


def list_uuid(api, title: str) -> str:
    r = d4d._call(api, "/api/internal/list/?limit=999")
    rows = r.get("results") if isinstance(r, dict) else r
    return next((x.get("uuid") for x in rows or [] if (x.get("title") or "").strip().casefold()
                 == title.strip().casefold()), "")


def list_count(api, uuid: str, **must) -> int:
    r = d4d._call(api, "/api/internal/property/", "POST", headers={"x-http-method-override": "GET"},
                  body={"limit": 1, "offset": 0, "query": {"must": {"any_lists": [uuid], **must}}})
    return int(r.get("count", 0))


QUOTE_PATH = "/properties/add-properties-by-query/quote/"   # documented: the add, priced, nothing added
QUOTE_CHUNK = 250


def quote(m, ids: list[str], list_name: str, tag: str) -> dict:
    """The documented quote, chunk by chunk, on exactly the query the add will send."""
    out = {"total": 0, "in_account": 0, "new": 0, "billable": 0, "allowance_left": None, "shortfall": 0,
           "blocked": 0, "problem": ""}
    for i in range(0, len(ids), QUOTE_CHUNK):
        chunk = ids[i:i + QUOTE_CHUNK]
        q = m._request(QUOTE_PATH, "POST", {"query": d4d.add_query_body(chunk, list_name, tag)["query"]}) or {}
        if not isinstance(q, dict) or not isinstance(q.get("total"), int):
            out["problem"] = "the quote came back without a total: %s" % str(q)[:160]
            return out
        if q["total"] != len(chunk):
            out["problem"] = ("the quote counted %d of %d ids in one chunk, so the add would be cut short the "
                              "same way; nothing was pulled" % (q["total"], len(chunk)))
            return out
        out["total"] += q["total"]
        out["in_account"] += int(q.get("in_account") or 0)
        out["new"] += int(q.get("new") or 0)
        bill = q.get("billable")
        out["billable"] += int(bill if isinstance(bill, int) else (q.get("new") or 0))
        out["shortfall"] += int(q.get("shortfall") or 0) if isinstance(q.get("shortfall"), int) else 0
        out["blocked"] += int(q.get("blocked_count") or 0) if isinstance(q.get("blocked_count"), int) else 0
        left = (q.get("property_usage") or {}).get("allowance_left")
        if isinstance(left, (int, float)):
            out["allowance_left"] = left if out["allowance_left"] is None else min(out["allowance_left"], left)
    return out


def refusal(q: dict, approved: int) -> str:
    """Why the pull must not run on this quote, or "". Each line is the overspend it prevents."""
    if q.get("problem"):
        return q["problem"]
    if q["billable"] > approved:
        return ("the quote says %d new records would use the allowance and %d were approved; nothing was pulled"
                % (q["billable"], approved))
    if q["allowance_left"] is not None and q["billable"] > q["allowance_left"]:
        return ("the quote says %d new records and the account has %s left in its allowance; nothing was pulled"
                % (q["billable"], q["allowance_left"]))
    if q["shortfall"]:
        return "the quote reports a shortfall of %d records; nothing was pulled" % q["shortfall"]
    return ""


def phase_pull(args, run: Path, tag: str) -> None:
    ids = load_ids(Path(args.ids))
    api, m = clients(args)
    if args.key_env:
        verify_account(api, args.expect_email, args.commit)
    st = d4d._load(run / "state.json", {})
    new = dict(st.get("new_uuids") or {})
    sent = set(st.get("sent") or [])
    saved, unknown = saved_uuids(m, ids)
    if st.get("sent") and st.get("existing") is not None:
        # Who was already a record is decided once, before the first send. Recomputed after landing it
        # would relabel every new record as existing.
        existing = dict(st["existing"])
        new.update({i: u for i, u in saved.items() if i not in existing and i not in new})
    else:
        existing = {i: u for i, u in saved.items() if i not in new}
    todo = [i for i in ids if i not in saved and i not in unknown and i not in sent]
    send = todo + ([i for i in existing if i not in sent] if args.existing == "add" else [])
    q = quote(m, send, args.list_name, tag) if send else None
    print("pull: %d ids, %d already records, %d to pull, %d unknown to SiftMap, %d sent before" % (
        len(ids), len(existing), len(todo), len(unknown), len(sent)), flush=True)
    if q:
        print("quote: %d ids priced, %d new records would use the allowance, %s left in it%s" % (
            q["total"], q["billable"], "?" if q["allowance_left"] is None else "{:,}".format(int(q["allowance_left"])),
            (", %d blocked" % q["blocked"]) if q["blocked"] else ""), flush=True)
        d4d._save(run / "quote.json", dict(q, when=datetime.now().isoformat(timespec="seconds")))
    why = refusal(q, args.approve if args.approve is not None else len(todo)) if q else ""
    if not args.commit:
        print("DRY RUN. Would probe one id, pull %d, then put %d existing records on list %r + tag %r (%s). %s" % (
            len(todo), len(existing), args.list_name, tag, args.existing,
            ("It would refuse: " + why) if why else "Re-run with --commit."))
        return
    d4d.gate(not why, why)

    def save(**more):
        d4d._save(run / "state.json", {**st, "new_uuids": new, "sent": sorted(sent), "existing": existing,
                                       "unknown": unknown, "list": args.list_name, "tag": tag,
                                       "when": datetime.now().isoformat(timespec="seconds"), **more})

    d4d._ensure_title(api, "list", args.list_name, True)
    d4d._ensure_title(api, "tag", tag, True)
    if todo and not st.get("probed"):
        probe = todo.pop(0)
        resp = d4d.add_by_ids(api, [probe], args.list_name, tag, "A")
        sent.add(probe)
        print("  probe %s -> %s" % (probe, str(resp)[:120]), flush=True)
        landed = d4d.poll_saved(m, [probe], wait_min=args.probe_wait)
        d4d.gate(bool(landed), "probe id %s did not land in %s min; nothing batched" % (probe, args.probe_wait))
        rec = d4d._call(api, "/api/internal/property/%s/" % landed[probe])
        lists = [(x.get("title") if isinstance(x, dict) else x) for x in rec.get("lists") or []]
        ok = str(rec.get("dataflik_id")) == probe
        print("  read-back: dataflik_id match %s, on list %s" % (ok, args.list_name in lists), flush=True)
        d4d.gate(ok, "probe landed with a different dataflik_id")
        if args.list_name not in lists:
            attach_to_record(api, landed[probe], {"lists": [args.list_name], "tags": [tag]})
        new[probe] = landed[probe]
        st["probed"] = True
        save()
    if args.probe_only:
        # Probing every pool before any batch keeps each probe off the back of another pool's queue.
        print("probe only: %s; re-run --commit to send the other %d ids" % (
            "probed" if st.get("probed") else "no new id to probe", len(todo)), flush=True)
        return

    batch = list(todo)
    if args.existing == "add":
        batch += [i for i in existing if i not in sent]
    for n, i in enumerate(range(0, len(batch), args.chunk), 1):
        chunk = batch[i:i + args.chunk]
        resp = d4d.add_by_ids(api, chunk, args.list_name, tag, "A")
        sent.update(chunk)
        save()
        if n == 1 or n % 10 == 0 or i + args.chunk >= len(batch):
            print("  chunk %d: %d ids -> %s (%d sent)" % (n, len(chunk), str(resp)[:60], len(sent)), flush=True)
        time.sleep(2)

    if args.existing == "attach":
        attached = set(st.get("attached") or [])
        for u in existing.values():
            if u not in attached:
                attach_to_record(api, u, {"lists": [args.list_name], "tags": [tag]})
                attached.add(u)
                time.sleep(0.3)
        st["attached"] = sorted(attached)

    pending = [i for i in sent if i not in new and i not in existing]
    if pending:
        new.update(d4d.poll_saved(m, pending, wait_min=args.wait_min, every=60.0))
    still = [i for i in sent if i not in new and i not in existing]
    save(pending=still)
    print("pull: %d new records landed, %d existing sent through %s, %d new still landing (re-run --commit "
          "to keep waiting; nothing is re-sent)" % (len(new), len(existing), args.existing, len(still)), flush=True)


def phase_qa(args, run: Path) -> None:
    st = d4d._load(run / "state.json", {})
    api = clients(args)[0]
    uuid = list_uuid(api, args.list_name)
    d4d.gate(bool(uuid), "list %r does not exist on this account" % args.list_name)
    held, untraced = list_count(api, uuid), list_count(api, uuid, skiptraced=0)
    with_phone = list_count(api, uuid, phone=1)
    ids = len(load_ids(Path(args.ids)))
    print("qa: list %r holds %d of %d ids; %d with a phone; %d not skip traced yet; state: %d new landed, "
          "%d existing, %d still landing" % (args.list_name, held, ids, with_phone, untraced,
                                             len(st.get("new_uuids") or {}), len(st.get("existing") or {}),
                                             len(st.get("pending") or [])))
    d4d._save(run / "qa.json", {"list": args.list_name, "list_uuid": uuid, "held": held, "ids": ids,
                                "with_phone": with_phone, "untraced": untraced,
                                "when": datetime.now().isoformat(timespec="seconds")})


SKIP_TRACE = "/api/internal/property/skip-trace/"


def phase_skiptrace(args, run: Path) -> None:
    """Skip trace the list's records nobody has traced. Attaching a list to a record that already existed
    never triggers a trace, and on 2026-11-05 most of a 6,251-record list sat untraced for that reason.
    The route ignores a uuid scope and once traced a whole account (datasift_skiptrace.py), so the
    list-query scope must be confirmed by a free estimate no wider than an independent count first.

    The plan check rides on that estimate: on a metered plan it carries a cost, and a cost refuses. The
    account-wide skip trace stats this used to read are not a published route; the list's own untraced
    count (the published records search) says, before and after, what the trace reached on THIS list."""
    api = clients(args)[0]
    uuid = list_uuid(api, args.list_name)
    d4d.gate(bool(uuid), "list %r does not exist on this account" % args.list_name)
    body = {"query": {"must": {"any_lists": [uuid], "skiptraced": 0}}}
    want = list_count(api, uuid, skiptraced=0)
    est = d4d._call(api, SKIP_TRACE, "POST", dict(body, estimate=1))
    d4d.gate(isinstance(est, dict) and "number_of_records" in est, "unexpected estimate response: %s" % str(est)[:200])
    n, cost = int(est.get("number_of_records") or 0), float(est.get("cost") or 0)
    print("skiptrace: %d untraced on %r; the estimate covers %d at $%.2f" % (want, args.list_name, n, cost), flush=True)
    d4d.gate(cost == 0, "refusing: the estimate is not free (this is not the unlimited plan)")
    d4d.gate(n <= max(int(want * 1.02), want + 25),
             "refusing: the estimate (%d) is wider than the list's untraced records (%d), so the scope is not held" % (n, want))
    if not args.commit or n == 0:
        print("%s nothing sent" % ("DRY RUN." if n else "Nothing to trace:"))
        return
    resp = d4d._call(api, SKIP_TRACE, "POST", body)
    time.sleep(10)
    after = list_count(api, uuid, skiptraced=0)
    print("skiptrace: sent; response %s; untraced on the list %d -> %d (the trace runs in the background)" % (
        str(resp)[:120], want, after), flush=True)
    d4d._save(run / ("skiptrace_%s.json" % datetime.now().strftime("%Y%m%d_%H%M%S")),
              {"list": args.list_name, "untraced": want, "estimate": n, "response": resp,
               "untraced_after": after})


def phase_phones(args, run: Path) -> None:
    st = d4d._load(run / "state.json", {})
    d4d.gate(bool(st.get("new_uuids") or st.get("existing")), "pull --commit has not landed anything for %s" % args.ids)
    new = st.get("new_uuids") or {}
    uuids = {**(st.get("existing") or {}), **new}
    api = clients(args)[0]
    rows = []
    for i, u in uuids.items():
        try:
            rec = d4d._call(api, "/api/internal/property/%s/" % u)
        except Exception as e:  # noqa: BLE001
            print("  read failed %s: %s" % (u, str(e)[:100]))
            continue
        x = d4d._slim(rec, i, i in new)
        live = [p for p in x["phones"] if (p.get("status") or "").upper() not in d4d.BAD_STATUSES]
        ow = rec.get("owner") or {}
        x["skiptraced"], x["skiptrace_attempts"] = bool(ow.get("skiptraced")), ow.get("skiptrace_attempts") or 0
        x["live_phones"] = [d4d.fmt_phone(p.get("number") or "") for p in live]
        rows.append(x)
    d4d.gate(bool(rows), "no records read")
    d4d._save(run / "records.json", rows)
    with (run / "phones.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["dataflik_id", "new_record", "skiptraced", "owner", "street", "city", "zip", "live_phones",
                    "all_phones", "crm_url"])
        for x in rows:
            owner = " ".join(s for s in (x["owner_first"], x["owner_last"]) if s) or x["owner_company"]
            w.writerow([x["dataflik_id"], x["pulled"], x["skiptraced"], owner, x["street"], x["city"], x["zip"],
                        "; ".join(x["live_phones"]), len(x["phones"]), d4d.CRM_URL % x["uuid"]])
    for label, grp in (("new", [x for x in rows if x["pulled"]]), ("existing", [x for x in rows if not x["pulled"]])):
        if grp:
            hit = sum(1 for x in grp if x["live_phones"])
            untraced = sum(1 for x in grp if not x["skiptraced"])
            print("phones: %d %s records, %d with a live phone, %d phones total, %d not skip traced yet" % (
                len(grp), label, hit, sum(len(x["phones"]) for x in grp), untraced))
    print("wrote %s" % (run / "phones.csv"))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--ids", required=True, help="JSON list of rows carrying dataflik_id")
    ap.add_argument("--list", dest="list_name", required=True, help="DataSift list the records go on")
    ap.add_argument("--tag", default="", help="tag to add (default: the list name)")
    ap.add_argument("--target", default="", help="staff only: an allowlisted account email, token in REISIFT_TARGET_JWT_FILE")
    ap.add_argument("--key-env", default="", help="env var holding another account's Open API key (default: REISIFT_API_KEY)")
    ap.add_argument("--expect-email", default="",
                    help="with --key-env: the email of the user the key belongs to; writes refuse otherwise")
    ap.add_argument("--phase", default="pull", choices=["pull", "qa", "skiptrace", "phones"])
    ap.add_argument("--commit", action="store_true", help="pull: write to the account (dry by default)")
    ap.add_argument("--existing", default="add", choices=["add", "attach"],
                    help="how ids that are already records get the list")
    ap.add_argument("--probe-only", action="store_true", help="pull: land and read back one new id, then stop")
    ap.add_argument("--approve", type=int, default=None,
                    help="pull: the most new records the quote may say this adds (default: the ids to pull)")
    ap.add_argument("--chunk", type=int, default=250, help="ids per add call")
    ap.add_argument("--probe-wait", type=float, default=5.0, help="minutes to wait for the probe id")
    ap.add_argument("--wait-min", type=float, default=15.0, help="minutes to wait for the batch to land")
    args = ap.parse_args()
    d4d.gate(not (args.target and args.key_env), "pass --target or --key-env, not both")
    account = args.key_env.lower() or args.target.split("@")[0].replace("+", "_")
    ids_path = Path(args.ids).resolve()
    run = Path("output/pull_by_ids") / account / ("%s_%s" % (ids_path.parent.name, ids_path.stem))
    if args.phase == "pull":
        phase_pull(args, run, args.tag or args.list_name)
    elif args.phase == "qa":
        phase_qa(args, run)
    elif args.phase == "skiptrace":
        phase_skiptrace(args, run)
    else:
        phase_phones(args, run)
    return 0


if __name__ == "__main__":
    sys.exit(main())
