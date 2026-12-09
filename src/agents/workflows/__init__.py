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
    # The inbound team (2026-12-04). Nova, Inbound Director:
    "inbound_lead": "inbound_lead",      # one inbound lead: matched, credited to its channel, written on a live box, call now
    "inbound_report": "inbound_report",  # the inbound scoreboard for a period, with a CSV and a page
    "inbound_doctor": "inbound_doctor",  # what the inbound team can and cannot do on this install, in the order to fix it
    "channel_roi": "channel_roi",        # cost per lead, appointment, contract and deal by channel
    "budget_plan": "budget_plan",        # a monthly inbound budget split from the break-even cost per lead
    "landing_brief": "landing_brief",    # a seller landing page scored on the rubric, or a brief for a new one
    "site_brief": "site_brief",          # the business brief every draft reads: each fact with its source, the voice, what it never says, the owner's questions
    # Penn, Paid Ads:
    "ppc_plan": "ppc_plan",              # a Google search campaign as a Google Ads Editor file, everything paused
    "keyword_plan": "keyword_plan",      # the seller keyword universe, Keyword Planner volumes when connected
    "meta_plan": "meta_plan",            # a Meta campaign in the Housing special ad category, for a person to build
    "ad_copy": "ad_copy",                # copy for one channel and angle, every line checked before it is shown
    "ads_review": "ads_review",          # how the ads are doing, from the APIs or a report posted in the thread
    "competitor_ads": "competitor_ads",  # competitors' ads and how long they ran: Transparency Center, Ad Library
    "ad_conversion_now": "ad_conversion_now",  # a DataSift status change sent to the ads at once (the optional sequence's webhook)
    "seller_avatars": "seller_avatars",  # the seven seller avatars ranked for the market, each one's words on every channel
    "seller_seed": "seller_seed",        # who sold houses to investors here, from the deeds: avatar shares; an opt-in paid trace for a Meta audience
    # Scout, Local SEO:
    "rank_grid": "rank_grid", "local_competitors": "local_competitors", "seo_audit": "seo_audit",
    "gbp_audit": "gbp_audit", "review_desk": "review_desk", "citation_audit": "citation_audit",
    "schema_markup": "schema_markup", "gsc_report": "gsc_report",
    "ai_visibility": "ai_visibility",    # are we named when a homeowner asks an AI assistant who buys houses here
    "seo_plan": "seo_plan",              # the SEO content plan: a cluster per seller avatar, the gaps, 90 days, the links
    "link_prospects": "link_prospects",  # local pages worth a link, found, read and scored
    "link_outreach": "link_outreach",    # a personal email per chosen prospect, staged for a person to release
    # Scout, round 4:
    "map_gap": "map_gap",                # the three above us on the map, compared on about thirty checks, the plan, what moved
    "keyword_map": "keyword_map",        # every seller search in the area: local volume or no data, one main keyword per page, have, weak or missing, the four tests
    "page_tuneup": "page_tuneup",        # one page checked against the rules for its type and its main keyword
    "internal_links": "internal_links",  # orphan pages and the links worth adding, with the exact words
    # Remy, Content and Video:
    "content_calendar": "content_calendar", "video_plan": "video_plan", "youtube_metadata": "youtube_metadata",
    "cut_plan": "cut_plan", "case_study": "case_study", "page_draft": "page_draft",
    "video_blog": "video_blog",          # a finished YouTube video made into a blog post the same week, plus its pack
    "article_writer": "article_writer",  # a full blog post or contributor article, checked in code, staged for a person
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
