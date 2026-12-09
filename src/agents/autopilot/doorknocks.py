"""The door-knock list each weekday morning (the owner's ask, 2026-12-03; src/agents/doorknock).

The stage does one small thing: it asks the door thread for today's list. The thread reads the houses, posts
the list in the door-knock channel and keeps it current, so a list that takes a minute never holds this
stage, and a save that is waiting on DataSift never holds the list.

It asks only on a real run (the clock, or a person in Slack). `cli.py autopilot plan door_knocks` reads the
houses and prints them, and posts nothing.

`mode: plan` is practice: the list is posted and everything works, and no result is written to DataSift.
`mode: live` saves results. The stage itself writes nothing to a record in either.
"""
from __future__ import annotations

from .. import config
from ..doorknock import doors, logbook
from ..doorknock import settings as st_mod


def block_problems(st) -> list[str]:
    return st_mod.block_problems(st)


def run_doorknocks(ctx) -> None:
    s = st_mod.settings(ctx.stage)
    ch = doors.channel()
    if not ch:
        ctx.out.problem("the door-knock channel needs its own channel id in AGENTS_SLACK_DOORKNOCK_CHANNEL: %s" % (
            "the one set is another of the team's channels" if config.SLACK_DOORKNOCK_CHANNEL else "none is set yet"))
    if not ctx.crm.tag_uuid(str(s["tag"])):
        ctx.out.problem("there is no %s tag in this account, so there is no list to knock" % s["tag"])
        return
    missing = [label for label, fu in doors.field_ids(ctx.crm).items() if not fu]
    if missing:
        ctx.out.problem("the custom field %s does not exist yet (cli.py doorknock setup --commit makes it)" % ", ".join(missing))
    if ctx.task_id and ch:
        from ..doorknock import chat
        day = doors.today_of(ctx.policy, ctx.now).isoformat()
        chat.put_in("build:stage:%s" % day, "build", {"source": "stage"})
        ctx.out.head = "Today's door list is being made for the door-knock channel%s." % (
            "" if logbook.live(ctx.policy) else " (practice: results are not saved)")
        return
    got = doors.pick(ctx.crm, ctx.policy, ctx.stage, ctx.now)
    ctx.out.found = len(got["stops"])
    for p in got["problems"]:
        ctx.out.problem(p)
    for x in got["stops"]:
        d = doors.as_day(x["sale"])
        ctx.out.line("%s%s: sale %s, attempt %d next%s" % (doors.where(x), " (the decision maker, for %s)" % x["about"] if x.get("about") else "", doors.nice(d) if d else "not on file", int(x["attempts"] or 0) + 1,
                                                        (", last %s" % x["last"].lower()) if x["last"] else ""))
    ctx.out.head = "%d house%s to knock, %d more due, %d waiting, %d left off." % (
        len(got["stops"]), "" if len(got["stops"]) == 1 else "s", got["more"], len(got["waiting"]), len(got["left_off"]))
