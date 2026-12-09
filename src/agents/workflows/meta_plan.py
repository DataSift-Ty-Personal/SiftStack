"""meta_plan: a Meta (Facebook and Instagram) campaign for seller leads, built from micro setups, in the Housing
special ad category (Penn's workflow, team/roster.yaml).

A monthly budget in (and, optionally, which seller avatars and which base angle); out comes the campaign spec
from inbound/metaspec.py: the Housing category declared, the targeting it still allows, one micro setup per
seller avatar (one ad set at the micro daily, $50, holding one creative whose first line and first five seconds
name the avatar's group), filled in the avatars' launch order (inbound/avatars.py; from the market's investor
purchases when Penn has run a seller seed, else the default order), a control at three or more live setups, the
rest on the bench, the lead form with the address first and the consent words beside the phone, the ladder a
winner climbs, the judging rules, and what to film. Written as a page a person builds from in Ads Manager and
as JSON a builder can read.

Free: no vendor, no model, nothing written to the ad account. The campaign is built by a person with
everything paused; a person turns it on and changes budgets.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from .. import config, slack, store

SRC = Path(__file__).resolve().parents[2]
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from inbound import avatars, copybank, history, metaspec  # noqa: E402
from inbound import profile as profile_mod  # noqa: E402

NAME = "meta_plan"
PROFILE = None
SIZING = None               # tests set a fake: a sizing dict, or a callable returning one (or None)


def _profile() -> dict:
    return PROFILE if PROFILE is not None else profile_mod.load()


def _folder(task: dict) -> Path:
    d = config.RUNS_DIR / ("%s-%d" % (NAME, int(task["id"])))
    (d / "files").mkdir(parents=True, exist_ok=True)
    return d


def budget_of(text, profile: dict | None = None) -> float:
    t = str(text or "").strip().lower().replace(",", "").replace("$", "")
    m = re.search(r"(\d+(?:\.\d+)?)\s*(k)?", t)
    if m:
        v = float(m.group(1)) * (1000 if m.group(2) else 1)
        if v > 0:
            return round(v, 2)
    ads = (profile or {}).get("ads") or {}
    for key in ("meta_monthly_budget", "monthly_budget"):
        try:
            v = float(ads.get(key) or 0)
        except (TypeError, ValueError):
            v = 0.0
        if v > 0:
            return v
    return 0.0


def sizing() -> dict | None:
    """The newest seller seed sizing (inbound/sellerseed.py), or None when there is none yet."""
    if SIZING is not None:
        got = SIZING() if callable(SIZING) else SIZING
    else:
        try:
            from inbound import sellerseed
            got = sellerseed.load_sizing()
        except Exception:  # noqa: BLE001  (no seller seed module or file yet: the default order stands)
            got = None
    return got if isinstance(got, dict) and isinstance(got.get("shares"), dict) and got["shares"] else None


def avatars_of(text) -> tuple[list[str], list[str]]:
    """(avatar ids, words that named none) from what someone typed: "inherited, rental", "needs work and moving"."""
    ids, unknown = [], []
    for piece in re.split(r",|;|/|\band\b|\n", str(text or ""), flags=re.I):
        piece = piece.strip()
        if not piece:
            continue
        key = piece.lower()
        aid = key if key in avatars.AVATARS else avatars.match_angle(piece)
        if aid and aid not in ids:
            ids.append(aid)
        elif not aid:
            unknown.append(piece)
    return ids, unknown


def base_of(text) -> str:
    t = str(text or "").strip().lower().replace(" ", "_").replace("-", "_")
    if not t:
        return "as_is"
    return t if t in copybank.META_ANGLES else copybank.nearest(str(text), "meta")


def run(task: dict) -> dict:
    inputs = store.payload_of(task).get("inputs") or {}
    folder = _folder(task)
    base = {"run_dir": str(folder)}
    p = _profile()
    if not (p.get("business") or {}).get("name"):
        return dict(base, ok=False, problem="no inbound business profile is set up yet",
                    missing=[m for m, _ in profile_mod.doctor(p)][:4])
    monthly = budget_of(inputs.get("monthly_budget"), p)
    if monthly <= 0:
        return dict(base, ok=False, problem="a plan needs a monthly budget for Meta (for example 1500)")
    chosen, unknown = avatars_of(inputs.get("avatars"))
    angle = base_of(inputs.get("base"))
    sz = sizing()
    spec = metaspec.campaign(p, monthly, avatars=chosen or None, base_angle=angle, sizing=sz)
    left_out = [w for w in unknown if avatars.dropped(w)]
    unknown = [w for w in unknown if w not in left_out]
    if left_out:
        spec["notes"].append("Left out: %s (expired listings and houses for sale by their owner are %s)." % (
            ", ".join(left_out), avatars.DROPPED_WHY))
    if unknown:
        spec["notes"].append("Not an avatar: %s (the seven are %s)." % (", ".join(unknown), ", ".join(avatars.names()[a]
                                                                                                    for a in avatars.ORDER)))
    files = folder / "files"
    (files / "meta_plan.json").write_text(json.dumps(spec, indent=1), encoding="utf-8")
    (files / "meta_plan.md").write_text(metaspec.as_markdown(spec), encoding="utf-8")
    name = spec["campaign"]["name"]
    history.add_draft("meta_plan", name, {"monthly": monthly, "ad_sets": len(spec["ad_sets"]), "task": int(task["id"]),
                                          "avatars": [a["avatar"] for a in spec["ad_sets"]], "file": "meta_plan.md"})
    b = spec["budget"]
    setups = [{"name": a["name"], "avatar": a["avatar"], "hook": a["hook"], "visual": a["visual"], "review": a["review"],
               "control": a["control"]} for a in spec["ad_sets"]]
    return dict(base, ok=True, campaign=name, monthly=monthly, daily=b["daily"], ad_sets=len(spec["ad_sets"]),
                bench=len(spec["bench"]), per_ad_set=b["per_ad_set_daily"], headroom=b["headroom_daily"],
                destination=spec["destination"], base_angle=spec["base_angle"], base_name=spec["base_name"],
                setups=setups, bench_names=[a["avatar_name"] for a in spec["bench"]],
                angles=[(a["name"], (a.get("ad") or {}).get("headline", "")) for a in spec["ad_sets"]],
                ladder=spec["ladder"]["words"], rule_words=spec["rule_words"], film=spec["film"],
                ranked_from=spec["ranked_from"], sized=bool(sz), problems=spec["problems"], notes=spec["notes"],
                missing=spec.get("missing") or [], summary=metaspec.summary(spec),
                files=["meta_plan.md", "meta_plan.json"], example=profile_mod.is_example(p))


def render(task: dict, result: dict) -> str:
    if not result.get("ok"):
        miss = result.get("missing") or []
        return "No Meta plan yet: %s.%s" % (result.get("problem") or "no reason given",
                                            (" Set up first: %s." % ", ".join(miss)) if miss else "")
    n = result["ad_sets"]
    lines = ["%s: Housing special ad category, %d micro setup%s live at $%.0f a day%s and %d on the bench ($%s a "
             "month), sending people to %s, all paused." % (
                 result["campaign"], n, "" if n == 1 else "s", result["per_ad_set"], "" if n == 1 else " each",
                 result["bench"], "{:,.0f}".format(result["monthly"]),
                 "the website" if result["destination"] == "website" else "an instant form")]
    lines.append("Launch order: %s. Base angle: %s." % (result.get("ranked_from") or "the default order",
                                                       result.get("base_name") or ""))
    for s in result.get("setups") or []:
        if s.get("control"):
            lines.append("%s: the base angle with no callout." % s["name"])
        else:
            lines.append("%s: \"%s\" Film %s.%s" % (s["name"], s["hook"], s["visual"],
                                                   " A person reads this callout first." if s.get("review") else ""))
    if result.get("bench_names"):
        lines.append("On the bench, in order: %s." % ", ".join(result["bench_names"]))
    lines.append("Ladder: %s. Step back a rung before pausing; one change per ad set per day." % result.get("ladder", ""))
    lines.append("Judge after about 7 days or 3 target costs per qualified lead, never inside 72 hours.")
    lines.append("Film: a real person, the face that is on the page, each version run from a page post first.")
    if result.get("problems"):
        lines.append("%d problem(s) to fix before building, first: %s" % (len(result["problems"]), result["problems"][0]))
    else:
        lines.append("Every line passed Meta's personal attributes policy and the seller copy rules.")
    for note in (result.get("notes") or [])[:2]:
        lines.append(note)
    if result.get("example"):
        lines.append("This is the invented example business; set up the real profile before building anything.")
    elif result.get("missing"):
        lines.append("Still to set up: %s." % "; ".join(result["missing"]))
    links = [(n, slack.file_url(task["id"], n)) for n in result.get("files") or []]
    shown = [("%s: %s" % (n, u)) if u else n for n, u in links]
    if shown:
        lines.append("Files: " + "; ".join(shown))
    lines.append("Build it in Ads Manager with the Housing category declared and everything paused; a person turns it on.")
    return "\n".join(lines)
