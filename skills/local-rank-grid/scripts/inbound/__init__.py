"""The inbound team's engine: local SEO, paid ads, content and lead intake for a company that buys
houses from homeowners.

Two layers live here. The portable core (geo, serp, rankgrid, textrules, compliance, keywords,
siteaudit, schema_ld, nap, adsexport, metaspec, reviews, pagecheck, cutplan, ytmeta, roi, dataforseo,
mapgap, onpage, linkgraph, brief, fanout) uses the standard library and requests only and imports
nothing else from SiftStack, so the community skills
ship the very same files (tools/sync_inbound_skills.py copies them; a test pins the copies). The
integration layer (profile, googleapi, gbp, gsc, gads, meta, pagespeed, intake, history, drafts) is
what the agents brain uses to reach the install's own accounts and its DataSift CRM.

Nothing in this package posts, spends, sends or writes to an account on its own: every outward step
is a plan until a stage is live on a live box and a person releases the batch (docs/inbound-team.md).
"""
