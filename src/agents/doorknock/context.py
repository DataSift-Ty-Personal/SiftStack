"""What Roma knows when somebody asks her something in the door-knock channel: two read-only tools.

She answers questions there. She never logs a knock: that is done by the channel's own buttons and typed
commands, which check the house and save it in a way that can be taken back.
"""
from __future__ import annotations

import asyncio
import json

from . import doors, lists, logbook, words


def prompt_lines() -> list[str]:
    open_ = [lists.summary(r) for r in lists.open_lists(doors.channel())]
    state = "No list is open right now."
    if open_:
        state = "The open list has %d houses: %d done, %d to go." % tuple(sum(s[k] for s in open_) for k in ("houses", "done", "left"))
    return ["You are in the door-knock channel. The team is out knocking on foreclosure doors. %s" % state,
            "door_list shows the open list and what was logged. door_house shows one house's whole story. Both only read.",
            "You cannot log, change or undo a knock, and you must never say one was saved. If they want to log one, tell them to "
            "type the house number and what happened, like: 3 no answer left packet. To take one back: undo 3.",
            "They are on a phone. Answer in one or two short sentences. Never put a phone number in the channel."]


def list_facts(rows: list[dict]) -> dict:
    """Every open list as one: `more` opens a second, and its numbers go on from the first."""
    if not rows:
        return {"open": False, "say": "No list is open. They can type: list"}
    row, out = rows[-1], []
    for s in [x for r in rows for x in lists.stops(r)]:
        item = {"number": s.get("n"), "street": s.get("street"), "city": s.get("city"), "sale": s.get("sale"), "state": s.get("state"),
                "attempts_so_far": s.get("attempts") or 0, "last_result": s.get("last") or "", "last_day": s.get("last_day") or "",
                "ask_for": s.get("who") or s.get("ask") or "", "decision_maker_visit_about": s.get("about") or "", "research": s.get("research") or "", "board": (s.get("board") or {}).get("text") or ""}
        k = logbook.get(s.get("knock") or 0) if s.get("knock") else None
        if k and s.get("state") == "done":
            item["logged_today"] = {"result": k["label"], "by": k["who"], "note": words.scrub(k["note"], s.get("hide") or ()), "saved": k["status"],
                                    "record_change": k.get("effect_said") or k.get("effect_state") or ""}
        out.append(item)
    return {"open": True, "day": row["day"], "mode": row["mode"], "houses": out, "waiting": row["data"].get("waiting") or [],
            "more_due": row["data"].get("more") or 0}


def door_tools(ctx) -> list:
    """The two tools, only for a turn in the door-knock channel."""
    if not doors.channel() or (ctx.task.get("slack_channel") or "") != doors.channel():
        return []
    from ..tools import Tool, _obj, _text

    async def door_list(args: dict) -> dict:
        rows = await asyncio.to_thread(lists.open_lists, doors.channel())
        return _text(json.dumps(list_facts(rows), default=str))

    async def door_house(args: dict) -> dict:
        from . import chat
        rows = await asyncio.to_thread(lists.open_lists, doors.channel())
        every = [s for r in rows for s in lists.stops(r)]
        h = words.take_house(str(args.get("house") or ""), every)
        if len(h.stops) != 1:
            return _text("Say which house by its number on the list, or its street. The list has: %s" % "; ".join(
                "%s %s" % (s.get("n"), s.get("street")) for s in every), error=True)
        return _text(await asyncio.to_thread(chat.house_words, h.stops[0]))

    return [Tool("door_list", "The open door-knock list: each house, its sale date, attempts so far, the last status and what was "
                 "logged today. Read-only.", _obj({}, []), door_list, read_only=True),
            Tool("door_house", "One house's story: attempts, results, the newest note on its message board, the research headline. "
                 "Read-only.", _obj({"house": {"type": "string", "description": "Its number on the list, or its street"}}, ["house"]),
                 door_house, read_only=True)]
