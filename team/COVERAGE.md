<!-- GENERATED from team/roster.yaml + docs/agents.json by `python src/agents/cli.py team`. Do not edit by hand. -->

# Org chart coverage

Every agent on docs/agents.json (the public org chart), the team workflow that runs it, and the employee who owns that workflow. 136 agents: 126 run by a workflow, 3 platform, 7 retired, 0 not yet assigned.

## Atlas (Analysis)

| Workflow | Status | Org-chart agents it runs |
|---|---|---|
| ftm_pull | own box, daily | Scheduled FTM Runner (ftmrun), FTM Scheduler (ftmsched), Egress Proxy Resolver (proxy), Notice Scraper (scraper), Turnstile Gate Runner (gate), Notice Parser (parser), Foreclosure Filter (fcfilter), Address Standardizer (addr), Property Enricher (prop), Tax Enricher (tax), Obituary Enricher (obit), API Uploader (apiupload) |
| county_pull | own box, daily | Knox FTM Puller (knoxftm), Lien Resolver (lien), Foreclosure Consolidator (consolidate), API Uploader (apiupload) |
| courthouse_import | by hand today | Courthouse Photo Importer (photo), PDF Importer (pdfimp), Dropbox Watcher (dropbox) |
| market_report | live | Market Finder Extractor (finder), County Market Report Generator (report) |
| list_pull | live | Agency Test Pools (aipools) |
| visual_distress | live | Visual Distress Scorer (visualdistress) |
| idle_records | live | Obituary Opportunity Ranker (obitrank), Dream 100 Ranker (dream100), D4D Call List (d4dcalls) |
| sold_cleanup | own box, daily | SiftMap Sold Tagger (siftmap) |
| account_setup | live | Schema Setup (schema), Preset Manager (presets), Sequence Builder (sequences), Account Blueprint Export (bpexport), Account Blueprint Apply (bpapply), Upload Wizard Driver (wizard) |
| land_desk | live | Builder Land Desk (builderland) |
| buildable_lots | live | Buildable Lot Finder (vacantland) |
| doorknock_route | live | none: not on the org chart yet |
| ftm_assign | autopilot stage | none: not on the org chart yet |
| top1000_assign | autopilot stage | none: not on the org chart yet |
| ftm_auction | autopilot stage | none: not on the org chart yet |
| ftm_reactivate | autopilot stage | none: not on the org chart yet |
| ladder_check | autopilot stage | none: not on the org chart yet |
| dpd_live | autopilot stage | none: not on the org chart yet |
| visual_distress_refresh | autopilot stage | Visual Distress Scorer (visualdistress) |
| conventions_check | autopilot stage | none: not on the org chart yet |
| hot_auction_tasks | autopilot stage | none: not on the org chart yet |
| second_chances | autopilot stage | none: not on the org chart yet |
| probate_honest | autopilot stage | none: not on the org chart yet |
| lost_deal_audit | autopilot stage | none: not on the org chart yet |
| neighborhood_suppression | autopilot stage | none: not on the org chart yet |
| tax_watch | autopilot stage | Tax Enricher (tax) |
| business_audit | autopilot stage | none: not on the org chart yet |
| tax_sale_results | autopilot stage | none: not on the org chart yet |
| top1000_refresh | autopilot stage | none: not on the org chart yet |
| top1000_feeds | autopilot stage | none: not on the org chart yet |

## Diggs (Research)

| Workflow | Status | Org-chart agents it runs |
|---|---|---|
| deep_prospect | live | Research Agent (researchagent), Single-Record Deep Prospect (dprecord), Dream 100 Deep Prospect (dream100dp), Deep Prospecting v5 (dp5) |
| skip_trace | live | Tracerfy Skip Trace (tracerfy) |
| phone_score | live | Phone Validator (phone) |
| entity_principals | live | Entity Researcher (entity) |
| probate_property | live | Probate Property Finder (probfind) |
| buyer_registry | live | Buyer Sweep (sweep), Dispo Buyer Registry (dispobuyers), Dispo Skiptrace (disposkip), Buyer Prospector (prospector) |
| vendor_directory | by hand today | Vendor Directory Builder (vendordir), Contractor Call Sheet (callsheet) |
| ftm_death_screen | autopilot stage | none: not on the org chart yet |
| ftm_skip_screen | autopilot stage | none: not on the org chart yet |
| top1000_death_screen | autopilot stage | none: not on the org chart yet |
| ftm_native_trace | autopilot stage | none: not on the org chart yet |
| top1000_native_trace | autopilot stage | none: not on the org chart yet |
| ftm_retrace | autopilot stage | Tracerfy Skip Trace (tracerfy) |
| top1000_retrace | autopilot stage | Tracerfy Skip Trace (tracerfy) |
| ftm_exhausted | autopilot stage | Tracerfy Skip Trace (tracerfy) |
| ftm_score | autopilot stage | Phone Validator (phone) |
| top1000_score | autopilot stage | Phone Validator (phone) |
| ftm_deep_prospect | autopilot stage | none: not on the org chart yet |
| ftm_return_mail | autopilot stage | none: not on the org chart yet |
| ftm_no_numbers | autopilot stage | none: not on the org chart yet |
| ftm_refresh | autopilot stage | none: not on the org chart yet |
| top1000_trace_refresh | autopilot stage | none: not on the org chart yet |
| research_queue | autopilot stage | none: not on the org chart yet |
| obituary_lane | autopilot stage | Obituary Mail Campaign (obitcamp), Obituary Mail Export (obitmail) |
| estate_owner_swap | autopilot stage | Research Agent (researchagent) |
| phone_cleanup | autopilot stage | none: not on the org chart yet |
| complete_records | autopilot stage | none: not on the org chart yet |

## Roma (Sales Assistant)

| Workflow | Status | Org-chart agents it runs |
|---|---|---|
| book_appointment | live | none: not on the org chart yet |
| quick_screen | live | Comp Package Engine (comp) |
| underwrite | live | Dual-Track ARV Engine (arv), Rehab Estimator (rehab), Master Material List (material), Exit Strategy Engine (exits), Deal Analyzer (dealanalyzer), Lot Split Underwriter (lotsplit) |
| walkthrough_video | live | Rehab Estimator (rehab) |
| offer_sheet | live | none: not on the org chart yet |
| deal_buyers | live | Deal Buyer Match (dealmatch) |
| buyer_search | live | Deal Buyer Match (dealmatch) |
| dispo_blast | by hand today | Dispo Deal Blast (dispoblast), Dispo Buyer Phonebook (dispobook), Dispo Sequential Flow (dispoflow) |
| lender_package | live | Lender Analysis (lender), Lender Package Builder (lenderpkg), Lender Document Set (lenderdocs) |
| mls_offers | live | MLS Offer Engine (mlsoffers) |
| sms_replies | by hand today | Reply Classifier (classifier), Reply Drafter (responder), Smarter Contact Reply Agent (scinbound), Sender Pool Manager (sender), MMS Screenshot Sender (mms) |
| revocation | autopilot stage | none: not on the org chart yet |
| full_attempt | autopilot stage | none: not on the org chart yet |
| speed_to_lead | autopilot stage | none: not on the org chart yet |
| lead_nurture | autopilot stage | none: not on the org chart yet |
| lead_appointments | autopilot stage | none: not on the org chart yet |
| door_knocks | autopilot stage | none: not on the org chart yet |
| curative_pipeline | autopilot stage | Curative Title Ranking (curativerank), Heir Story Research (heirstory), Curative Title Board (curativeboard) |
| morning_callbacks | autopilot stage | none: not on the org chart yet |
| lead_notes | autopilot stage | none: not on the org chart yet |
| lead_encumbrances | autopilot stage | none: not on the org chart yet |
| lead_property_check | autopilot stage | none: not on the org chart yet |
| closer_handoff | autopilot stage | none: not on the org chart yet |
| primary_phone | autopilot stage | none: not on the org chart yet |
| attempt_log | autopilot stage | none: not on the org chart yet |
| cold_email_replies | autopilot stage | none: not on the org chart yet |

## Quinn (Operations)

| Workflow | Status | Org-chart agents it runs |
|---|---|---|
| kpi_report | live | none: not on the org chart yet |
| qa_batch | live | none: not on the org chart yet |
| call_coaching | live | Transcription & Triage (transcribe), Cold Call Coach (coldcoach), Lead Manager Coach (lmcoach), Closer Coach (closercoach) |
| sop_writer | by hand today | Playbook Creator (playbookgen) |
| outreach_health | live | Deliverability Readout (deliver), Caller Reputation Monitor (callerrep) |
| returned_mail | live | none: not on the org chart yet |
| agency_results | live | none: not on the org chart yet |
| run_script | live | none: not on the org chart yet |
| ftm_pipeline | autopilot stage | none: not on the org chart yet |
| ftm_attempts | autopilot stage | none: not on the org chart yet |
| top1000_attempts | autopilot stage | none: not on the org chart yet |
| owner_lanes | autopilot stage | none: not on the org chart yet |
| sequence_watchdog | autopilot stage | none: not on the org chart yet |
| touch_audit | autopilot stage | none: not on the org chart yet |
| daily_capture | autopilot stage | none: not on the org chart yet |
| lead_check | autopilot stage | none: not on the org chart yet |
| ftm_mail | autopilot stage | none: not on the org chart yet |
| top1000_mail | autopilot stage | none: not on the org chart yet |
| autopilot_digest | autopilot stage | none: not on the org chart yet |
| lead_clock | autopilot stage | none: not on the org chart yet |
| lead_drips | autopilot stage | none: not on the org chart yet |
| lead_tasks | autopilot stage | none: not on the org chart yet |
| lead_weekly | autopilot stage | none: not on the org chart yet |
| lead_exits | autopilot stage | none: not on the org chart yet |
| ftm_registry_scrub | autopilot stage | none: not on the org chart yet |
| top1000_registry_scrub | autopilot stage | none: not on the org chart yet |
| ftm_texts | autopilot stage | Smarter Contact Campaign Builder (sccampaign), Text Touch Builder (texttouch) |
| ftm_backlog_texts | autopilot stage | Smarter Contact Campaign Builder (sccampaign), Text Touch Builder (texttouch) |
| top1000_texts | autopilot stage | Smarter Contact Campaign Builder (sccampaign), Text Touch Builder (texttouch) |
| ftm_followup_texts | autopilot stage | Pre-Send Audit (scaudit) |
| top1000_followup_texts | autopilot stage | Pre-Send Audit (scaudit) |
| outreach_limits | autopilot stage | none: not on the org chart yet |
| rehash_dial_file | autopilot stage | none: not on the org chart yet |
| kpi_alarms | autopilot stage | KPI Engine (kpi) |
| goal_sheet | autopilot stage | KPI Engine (kpi) |
| deal_sources | autopilot stage | none: not on the org chart yet |
| cadence_tuner | autopilot stage | none: not on the org chart yet |
| coaching_picks | autopilot stage | Call Puller (callpull) |
| research_results | autopilot stage | none: not on the org chart yet |
| heir_lane | autopilot stage | none: not on the org chart yet |
| paid_lookups | autopilot stage | none: not on the org chart yet |
| new_hire_week | autopilot stage | Cold Call Coach (coldcoach), Lead Manager Coach (lmcoach), Closer Coach (closercoach) |
| account_checks | autopilot stage | none: not on the org chart yet |
| agency_scorecard | autopilot stage | none: not on the org chart yet |
| contact_rate | autopilot stage | none: not on the org chart yet |
| kpi_tracker | autopilot stage | KPI Engine (kpi) |
| auction_mail | autopilot stage | none: not on the org chart yet |
| probate_mail | autopilot stage | none: not on the org chart yet |
| call_screen | autopilot stage | none: not on the org chart yet |
| agency_export | autopilot stage | none: not on the org chart yet |
| cold_email_topup | autopilot stage | none: not on the org chart yet |
| cold_email_health | autopilot stage | none: not on the org chart yet |
| cold_email_stats | autopilot stage | none: not on the org chart yet |

## Nova (Inbound Director)

| Workflow | Status | Org-chart agents it runs |
|---|---|---|
| inbound_lead | live | Inbound Lead Desk (iblead) |
| inbound_report | live | Weekly Inbound Scoreboard (ibreport) |
| inbound_doctor | live | Inbound Setup Doctor (ibdoctor) |
| channel_roi | live | Channel ROI and Budget (ibroi) |
| budget_plan | live | Channel ROI and Budget (ibroi) |
| landing_brief | live | Landing Page Brief and Audit (iblanding) |
| site_brief | live | Site Brief (ibbrief) |
| inbound_report_weekly | autopilot stage | Weekly Inbound Scoreboard (ibreport) |
| inbound_speed_to_lead | autopilot stage | Inbound Speed-to-Lead Watch (ibspeed) |

## Penn (Paid Ads)

| Workflow | Status | Org-chart agents it runs |
|---|---|---|
| ppc_plan | live | Google Ads Builder (ibppc) |
| keyword_plan | live | Google Ads Builder (ibppc) |
| meta_plan | live | Meta Ads Builder (ibmeta) |
| ad_conversion_now | live | Offline Conversion Uploader (ibconv) |
| seller_avatars | live | Seller Avatars (ibavatars) |
| seller_seed | live | Seller Seed (ibseed) |
| ad_copy | live | Compliant Ad Copy (ibcopy) |
| ads_review | live | Ads Watch (ibadswatch) |
| competitor_ads | live | Competitor Ad Watch (ibcompads) |
| inbound_ads_watch | autopilot stage | Ads Watch (ibadswatch) |
| inbound_search_terms | autopilot stage | Search Term Miner (ibterms) |
| inbound_ad_conversions | autopilot stage | Offline Conversion Uploader (ibconv) |
| inbound_conversions_now | autopilot stage | Offline Conversion Uploader (ibconv) |
| inbound_audiences | autopilot stage | Meta Audiences (ibaudience) |

## Scout (Local SEO)

| Workflow | Status | Org-chart agents it runs |
|---|---|---|
| rank_grid | live | Local Rank Grid (ibgrid) |
| local_competitors | live | Local Rank Grid (ibgrid) |
| seo_audit | live | Site Audit (ibsite) |
| gbp_audit | live | Business Profile Manager (ibgbp) |
| review_desk | live | Review Desk (ibreviews) |
| citation_audit | live | Citation Audit (ibcitations) |
| schema_markup | live | Structured Data (ibschema) |
| gsc_report | live | Search Console Analyst (ibgsc) |
| ai_visibility | live | AI Answer Visibility (ibaivis) |
| seo_plan | live | SEO Plan (ibseoplan) |
| keyword_map | live | Keyword Map (ibkeymap) |
| link_prospects | live | Link Prospector (iblinks) |
| link_outreach | live | Link Outreach (iblinkout) |
| map_gap | live | Map Gap (ibmapgap) |
| page_tuneup | live | Page Tune-Up (ibtuneup) |
| internal_links | live | Internal Links (ibinternal) |
| inbound_rank_grid | autopilot stage | Local Rank Grid (ibgrid) |
| inbound_map_gap | autopilot stage | Map Gap (ibmapgap) |
| inbound_review_watch | autopilot stage | Review Desk (ibreviews) |
| inbound_review_asks | autopilot stage | Review Requests (ibreviewasks) |
| inbound_gbp_posts | autopilot stage | Business Profile Manager (ibgbp) |
| inbound_site_health | autopilot stage | Site Audit (ibsite) |
| inbound_page_checks | autopilot stage | Page Checks (ibpagecheck) |
| inbound_citations | autopilot stage | Citation Audit (ibcitations) |
| inbound_search_console | autopilot stage | Search Console Analyst (ibgsc) |
| inbound_ai_visibility | autopilot stage | AI Answer Visibility (ibaivis) |
| inbound_link_replies | autopilot stage | Link Outreach (iblinkout) |
| inbound_link_watch | autopilot stage | Link Prospector (iblinks) |
| inbound_link_prospects | autopilot stage | Link Prospector (iblinks) |

## Remy (Content and Video)

| Workflow | Status | Org-chart agents it runs |
|---|---|---|
| content_calendar | live | Content Calendar (ibcalendar) |
| video_plan | live | Video Planner (ibvideo) |
| youtube_metadata | live | Video Planner (ibvideo) |
| cut_plan | live | Shorts Cut Planner (ibcuts) |
| case_study | live | Case Study Writer (ibcases) |
| page_draft | live | Local Page Writer (ibpages) |
| video_blog | live | Video to Blog (ibvideoblog) |
| article_writer | live | Article Writer (ibarticles) |
| inbound_content_week | autopilot stage | Content Calendar (ibcalendar) |
| inbound_blog_watch | autopilot stage | Video to Blog (ibvideoblog) |
| inbound_article_writer | autopilot stage | Article Writer (ibarticles) |

## Not workflows

| Agent | Why |
|---|---|
| SiftStack Core (core) | the shared spine every workflow imports |
| Operator (operator) | the person running the business |
| Claude Orchestrator (orchestrator) | Claude itself, directing the team |
| Doors Per Deal Ladder Pull (ladderpull) | retired |
| Proof-of-Source Capture (shot) | retired |
| County Owner Pull (soicounty) | retired |
| Enformion Resolver (soienf) | retired |
| Realtor Score Enrichment (soienrich) | retired |
| Contact Intake (soiintake) | retired |
| Owner Name Join (soimatch) | retired |
