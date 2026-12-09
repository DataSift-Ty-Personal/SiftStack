"""The article writer, weekly (stage kind `articles`, Remy; round 5, 2026-12-08).

Each run writes `per_run` articles (default 1) with the article_writer workflow's own steps (inbound/articles.py):
a contributor article first for each site whose reply to a contributor pitch was a yes (the `contributor_accepted`
drafts cold_email/linkreplies.py keeps), then the next blog post the plan holds. Plan mode says which topic it would
write next, why, and what it would cost, and spends nothing (it reads the kept crawl, the sitemap and the inbound
history only). Live, it researches, writes, checks and stages each article as an `article` batch for a named person.

Release (agents/release.py, kind `article`) writes only local files and calls nothing outside the box:
  astro      the post copied into <blog.repo_path>/src/content/blog/<slug>.md (never over a file, never git)
  markdown   the file in the run folder is the deliverable; the release marks it released
  html       the same
  contributor  the pack (the article, the author line, a cover note and a reply draft for the link thread) is marked
             released for a person to send by hand; nothing is sent
A post in the `wordpress` format is staged as a blog_draft batch instead (inbound_blog.py, a live box only).
"""
from __future__ import annotations

import difflib
from pathlib import Path

KIND = "article"
STAGE = "inbound_article_writer"
KNOWN = {"per_run", "max_usd", "research", "kinds", "format"}
DEFAULT_PER_RUN, MAX_PER_RUN = 1, 3
KINDS_DEFAULT = ("contributor", "blog")


def settings(st) -> dict:
    get = (lambda k, d: st.get(k, d)) if st is not None and hasattr(st, "get") else (lambda k, d: d)
    kinds = get("kinds", list(KINDS_DEFAULT))
    if isinstance(kinds, str):
        kinds = [k.strip() for k in kinds.split(",") if k.strip()]
    try:
        per_run = int(get("per_run", DEFAULT_PER_RUN))
    except (TypeError, ValueError):
        per_run = DEFAULT_PER_RUN
    max_usd = get("max_usd", None)
    return {"per_run": max(0, min(per_run, MAX_PER_RUN)), "max_usd": float(max_usd) if max_usd is not None else None,
            "research": bool(get("research", True)), "kinds": [k for k in kinds if k in KINDS_DEFAULT],
            "format": str(get("format", "") or "").strip().lower()}


def accepted_sites(limit: int = 20) -> list[dict]:
    """The contributor yeses waiting for an article, oldest first."""
    from inbound import history
    return list(reversed(history.drafts("contributor_accepted", limit=limit)))


def _site_of(draft: dict) -> str:
    from inbound import articles
    b = draft.get("body") or {}
    return articles._host(b.get("site") or b.get("url") or draft.get("subject") or "")


def run_articles(ctx) -> None:
    from inbound import articles
    from .. import config
    from ..workflows import article_writer as aw
    from . import inbound_content as ic
    p = ic.profile_now()
    why = ic.profile_problem(p, allow_example=False)
    if why:
        ctx.out.problem(why)
        return
    st = settings(ctx.stage)
    if articles.video_first(p) and "blog" in st["kinds"]:
        st["kinds"] = [k for k in st["kinds"] if k != "blog"]
        ctx.out.line("Blog posts come from the business's videos (blog.posts_from is video), so this stage writes "
                     "contributor articles only.")
    if not st["per_run"] or not st["kinds"]:
        ctx.out.head = "Writes nothing: per_run is 0 or no kind is on."
        return
    if not articles.enabled():
        ctx.out.problem("drafting is off here (no ANTHROPIC_API_KEY, or INBOUND_DRAFTS=off), so no article can be written")
        return
    today = ic.business_today()
    plan: list[dict] = []
    if "contributor" in st["kinds"]:
        for d in accepted_sites():
            site = _site_of(d)
            if not site:
                continue
            idea = str((d.get("body") or {}).get("idea") or "") or str(aw.pitch_for(site).get("idea") or "")
            if not idea:
                ctx.out.problem("A contributor yes from %s has no pitch idea on file, so its article waits for a "
                                "person: ask Remy to write the contributor article for %s about the idea you pitched"
                                % (site, site))
                continue
            if len(plan) >= st["per_run"]:
                continue
            plan.append({"kind": "contributor", "host": site, "draft": d, "idea": idea,
                         "label": "the contributor article for %s" % site,
                         "why": "%s said yes to the contributor pitch" % site})
    pick = None
    if "blog" in st["kinds"] and len(plan) < st["per_run"]:
        pick = aw.next_topic(p, today=today, crawl=bool(ctx.live))
        queue = ([pick["topic"]] if pick.get("topic") else []) + list(pick.get("queue") or [])
        for t in queue:
            if len(plan) >= st["per_run"]:
                break
            plan.append({"kind": "blog", "topic": t, "label": "the blog post '%s'" % t["keyword"],
                         "why": "%s: %s" % (t["source"].replace("_", " "), t["why"])})
    ctx.out.found = len(plan)
    if not plan:
        ctx.out.head = "Nothing to write: every topic the plan holds is covered by a post or an earlier article."
        for s in (pick or {}).get("skipped", [])[:4]:
            ctx.out.line("Passed over %s: %s." % (s["keyword"], s["why"]))
        return
    typical, most = aw.estimate(st["research"])
    cap = st["max_usd"] if st["max_usd"] is not None else articles.run_cap()
    most = min(most, cap)
    if not ctx.live:
        ctx.reserve(typical * len(plan))
        first = plan[0]
        ctx.out.head = "Would write %s next (%s), about $%.2f (at most $%.2f)." % (
            first["label"], first["why"].rstrip("."), typical, most)
        for it in plan[1:]:
            ctx.out.line("Then %s (%s)." % (it["label"], it["why"].rstrip(".")))
        for t in ((pick or {}).get("queue") or [])[max(0, len(plan) - 1):][:2]:
            ctx.out.line("After that: %s (%s)." % (t["keyword"], t["source"].replace("_", " ")))
        for s in ((pick or {}).get("skipped") or [])[:3]:
            ctx.out.line("Passed over %s: %s." % (s["keyword"], s["why"]))
        if (pick or {}).get("site_note"):
            ctx.out.line("Site: %s." % pick["site_note"])
        return
    run_dir = config.RUNS_DIR / ("article-writer-%s" % (getattr(ctx, "run_id", "") or today.isoformat()))
    (run_dir / "files").mkdir(parents=True, exist_ok=True)
    ctx.out.run_dir = str(run_dir)
    task = {"id": int(getattr(ctx, "task_id", 0) or 0), "source": "autopilot:%s" % ctx.stage.id}
    written = 0
    for i, it in enumerate(plan):
        ok, wait = ctx.budget(most)
        if not ok:
            ctx.out.problem("the article writer waits: %s" % wait)
            break
        ctx.reserve(most)
        folder = run_dir / ("%d-%s" % (i + 1, it["kind"]))
        if it["kind"] == "contributor":
            res = aw.produce(p, task=task, kind="contributor", host=it["host"], accepted=it["draft"],
                             topic_text=it["idea"], allow=st["research"], folder=folder, today=today, book=False,
                             cap=cap, guidelines=str(((it["draft"] or {}).get("body") or {}).get("guidelines") or ""))
        else:
            res = aw.produce(p, task=task, kind="blog", pick=pick, topic=it["topic"], allow=st["research"],
                             fmt=st["format"], folder=folder, today=today, book=False, cap=cap)
            # a second post in one run must not repeat the first: its post is now an earlier article
            if res.get("ok") and pick is not None:
                pick = dict(pick, posts=list(pick.get("posts") or []) + [{"url": res.get("post_url") or "",
                                                                          "title": res.get("title") or "",
                                                                          "keyword": it["topic"]["keyword"],
                                                                          "text": "", "from": "this run"}])
        usd = float(res.get("usd") or 0.0)
        ctx.settle(most, usd, "article: %s" % it["label"])
        if usd > 0:
            from . import ledger
            ledger.event(ctx.run_id, ctx.stage.id, "", "article", {"label": it["label"], "model_usd": res.get("model_usd"),
                                                                  "research_usd": res.get("research_usd")},
                         usd=usd, now=ctx.now, tz=ctx.policy.tz)
        if not res.get("ok"):
            ctx.out.problem("%s was not written: %s" % (it["label"][:1].upper() + it["label"][1:],
                                                         str(res.get("problem") or "no reason given")))
            continue
        written += 1
        state = "needs a person (%d problems)" % len(res.get("problems") or []) if res.get("needs_person") else "checks passed"
        ctx.out.line("Wrote %s: %s, %s words, grade %.1f, %s; batch %s." % (
            it["label"], res.get("title"), "{:,}".format(int(res.get("words") or 0)), float(res.get("grade") or 0),
            state, res.get("batch") or "none"))
        if res.get("batch"):
            ctx.out.batch = int(res["batch"])
    ctx.out.acted = written
    ctx.out.head = ("Wrote %d article%s for a person to release (nothing is published)." % (written, "" if written == 1 else "s")
                    if written else "No article was written this run.")


def stage(items: list[dict]) -> int:
    """An `article` batch for a named person to release: the release writes only local files (the post into
    blog.repo_path for the astro format) and never runs git, sends or publishes."""
    from . import ledger
    return ledger.batch_create(STAGE, KIND, items, 0.0)


def _repo_path() -> str:
    from . import inbound_content as ic
    return str(((ic.profile_now().get("blog") or {}).get("repo_path")) or "").strip()


def release(batch_id: int, *, commit: bool = False, **kw) -> dict:
    """The release table's entry for `article` batches. Dry unless commit: then it says what each item would do.
    Each blog post in the astro format goes into blog.repo_path's src/content/blog (never over a file, never git); a
    Markdown or HTML post and a contributor pack are files a person takes from the run folder, so the release marks
    them released. An item the checks held for a person is released as it is now, with its problems named: the person
    fixes the file before committing it."""
    from inbound import articles, history
    from . import ledger
    b = ledger.batch(int(batch_id))
    if not b:
        raise SystemExit("no batch %d" % batch_id)
    if b["kind"] != KIND:
        raise SystemExit("batch %d is a %s batch" % (batch_id, b["kind"]))
    if b["status"] != "staged":
        raise SystemExit("batch %d is %s, not staged" % (batch_id, b["status"]))
    items = list(b.get("items") or [])
    repo = _repo_path()
    out = {"batch": int(batch_id), "dry": not commit, "sent": 0, "of": len(items), "problems": [], "done": []}
    for it in items:
        name = it.get("title") or it.get("slug") or "an article"
        path = Path(str(it.get("file") or ""))
        held = bool(it.get("needs_person"))
        if held:
            out["problems"].append("'%s' needs a person before it is committed or sent: %s" % (
                name, "; ".join(str(x)[:120] for x in (it.get("problems") or [])[:2]) or "see its pack"))
        if not path.is_file():
            out["problems"].append("the file for '%s' is gone (%s)" % (name, path.name))
            continue
        if it.get("kind") == "blog" and it.get("format") == "astro" and repo:
            if not commit:
                out["sent"] += 1
                out["done"].append({"title": name, "would": "copy to %s" % (Path(repo) / "src" / "content" / "blog" /
                                                                             ("%s.md" % it.get("slug")))})
                continue
            got = articles.release_astro(path, repo, str(it.get("slug") or ""), "" if held else str(it.get("sha256") or ""))
            if not got.get("ok"):
                out["problems"].append("'%s' was not copied: %s" % (name, got.get("why")))
                continue
            out["done"].append({"title": name, "file": got["path"]})
        else:
            where = ("blog.repo_path is not set, so copy it into the site's src/content/blog by hand"
                     if it.get("format") == "astro" else "the deliverable to paste or send by hand")
            out["done"].append({"title": name, "file": str(path), "note": where})
            if not commit:
                out["sent"] += 1
                continue
        out["sent"] += 1
        if it.get("draft_id"):
            try:
                history.set_draft(int(it["draft_id"]), "released")
            except (TypeError, ValueError):
                pass
    if commit and out["sent"]:
        ledger.batch_set(int(batch_id), "sent", {"done": out["done"], "problems": out["problems"][:5]})
        copied = [d for d in out["done"] if d.get("file") and "note" not in d]
        out["results"] = {"article(s) released": out["sent"]}
        out["next"] = ("Read the post in the site's repo folder, add its hero image, then commit and push it yourself "
                       "(nothing ran git)" if copied else
                       "Take each file from the run folder and publish or send it by hand; nothing was published or sent")
        out["file"] = (copied[0]["file"] if copied else (out["done"][0]["file"] if out["done"] else ""))
    elif not commit:
        out["next"] = "A release with commit %s" % ("copies each astro post into %s/src/content/blog (never git)" % repo
                                                   if repo else "marks each article released; the files are the deliverable")
    return out


def block_problems(st) -> list[str]:
    sid = getattr(st, "id", "") or "this stage"
    out = []
    params = getattr(st, "params", None) or {}
    for k in params:
        if k not in KNOWN:
            near = difflib.get_close_matches(k, sorted(KNOWN), n=1, cutoff=0.8)
            if near:
                out.append("stage %s: %r is not a setting; did you mean %s?" % (sid, k, near[0]))
    v = params.get("per_run")
    if v is not None and (isinstance(v, bool) or not isinstance(v, int) or v < 0 or v > MAX_PER_RUN):
        out.append("stage %s: per_run must be a whole number from 0 to %d" % (sid, MAX_PER_RUN))
    v = params.get("max_usd")
    if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 < float(v) <= 5):
        out.append("stage %s: max_usd must be a dollar amount above 0 and at most 5" % sid)
    v = params.get("research")
    if v is not None and not isinstance(v, bool):
        out.append("stage %s: research must be true or false" % sid)
    v = params.get("kinds")
    if v is not None:
        vals = v if isinstance(v, list) else [x.strip() for x in str(v).split(",")]
        bad = [x for x in vals if x not in KINDS_DEFAULT]
        if bad or not isinstance(v, (list, str)):
            out.append("stage %s: kinds holds blog and contributor only (not %s)" % (sid, ", ".join(map(str, bad)) or v))
    v = params.get("format")
    if v is not None and str(v).strip().lower() not in ("", "markdown", "html", "astro", "wordpress"):
        out.append("stage %s: format is markdown, html, astro or wordpress (blank reads the profile's blog.format)" % sid)
    return out
