"""Workflows the team runs on request: one module each, registered here in one line.

    workflow name (as in team/roster.yaml) -> module in this package

A module exposes two functions:

    run(task: dict) -> dict        does the work. `task` is the queue row: id, agent, workflow,
                                   record_uuid, subject, and its payload (store.payload_of(task)),
                                   which carries `details` (free text from whoever asked) and
                                   `inputs` (the workflow's declared inputs from the roster).
    render(task: dict, result: dict) -> str
                                   the Slack text for the result; "" posts nothing.

Rules every workflow follows (the same ones the autopilot stages follow):
  * It reads through the Open API key only (crm_key_client / autopilot.crm), never a password.
  * It writes nothing to DataSift, sends nothing and pays nobody unless the box is live
    (config.live()) AND the workflow's own spend class allows it. In dry mode it works out what it
    would do and says so.
  * A file it produces goes in the task's run folder under `files/` and is linked with
    slack.file_url(task_id, name), which signs the link.
  * It never raises for an ordinary miss (no record, no comps): it returns a result that says so.

The fixed handlers in worker.HANDLERS and the autopilot's playbook stages are found before this
table, so a name can live in only one place.
"""
from __future__ import annotations

import importlib

REGISTRY: dict[str, str] = {
    "book_appointment": "book_appointment",
    "release_batch": "release_batch",    # queued only by a named person's confirm in Slack (agents/release.py)
    # Scripts from Slack (2026-11-13)
    "run_script": "run_script",  # any src/*.py command line: run here, or staged for a named person (commands.py)
    # Roma, Sales Assistant (wave 4, 2026-11-13)
    "quick_screen": "quick_screen",      # a lead screened: comps inside a pasted boundary or a radius, a go or no-go
    "underwrite": "underwrite",          # the walkthrough package; photos and no comps = the rehab on its own
    "walkthrough_video": "walkthrough_video",  # a walkthrough video read into the one repair number, kept for buyers with a room index
    "offer_sheet": "offer_sheet",        # the one-tab wholesale offer from a saved pack and a walk
    "deal_buyers": "deal_buyers",        # the top buyers for one contracted house, with the decision maker
    "buyer_search": "buyer_search",      # the data team's buyer model rebuilt on this account's own SiftMap reads
    "lender_package": "lender_package",  # the eight-piece private lender set from a deal spec
    "mls_offers": "mls_offers",          # every active listing in a market: a cash and a creative offer, the agent to call
    # Atlas, Analysis (wave 4, 2026-11-13)
    "market_report": "market_report",  # Market Finder over the documented API, scored, the county workbook
    "idle_records": "idle_records",    # one list's idle records ranked, with the owners who hold several
    "list_pull": "list_pull",          # ids pulled in by id: quoted first, the first record read back
    "visual_distress": "visual_distress",  # DataSift Visual Distress on a list or tag: quoted, by approval
    "land_desk": "land_desk",          # the Builder Land Desk rendered from a finished analysis on the box
    "buildable_lots": "buildable_lots",  # vacant lots screened for buildability, owners, offers, a pull list (2026-11-23)
    "account_setup": "account_setup",  # the blueprint planned, checked or applied on the install's own key
    # Diggs, Research (wave 4, 2026-11-13)
    "skip_trace": "skip_trace",                # the autopilot's own retrace waterfall, scoped to one ask
    "phone_score": "phone_score",              # the autopilot's own scorer, scoped to one ask
    "entity_principals": "entity_principals",  # the person behind a company: reverse address, then BusinessV2
    "probate_property": "probate_property",    # the decedent's house on the county roll, owner-of-record guard
    "buyer_registry": "buyer_registry",        # deed-verified buyers, one bounded slice per ask
    # Quinn, Operations (wave 4, 2026-11-13)
    "call_coaching": "call_coaching",      # graded review packs (plan 6.7): queued by coaching_picks or an ask
    "kpi_report": "kpi_report",            # the week's KPIs against team/kpi.yaml, with a workbook
    "qa_batch": "qa_batch",                # a staged batch checked before release; it never releases
    "outreach_health": "outreach_health",  # limits broken, touch audit, caller ID lines to rest, batches waiting
    "returned_mail": "returned_mail",      # a scanned stack of returned envelopes read; each address flagged on its record
    "agency_results": "agency_results",    # the calling agency's results file written back by Record ID
    "doorknock_route": "doorknock_route",  # the week's door knocks as a printable route sheet
}


def handler(name: str):
    """(run, render) for a registered workflow, or None."""
    module = REGISTRY.get(name)
    if not module:
        return None
    mod = importlib.import_module("%s.%s" % (__package__, module))
    return mod.run, mod.render


def problems() -> list[str]:
    """A registered workflow whose module does not import or lacks run/render. The selftest fails on any."""
    out = []
    for name, module in REGISTRY.items():
        try:
            mod = importlib.import_module("%s.%s" % (__package__, module))
            for fn in ("run", "render"):
                if not callable(getattr(mod, fn, None)):
                    out.append("%s: %s.%s is missing" % (name, module, fn))
        except Exception as exc:  # noqa: BLE001
            out.append("%s: %s could not be loaded (%s)" % (name, module, str(exc)[:120]))
    return out
