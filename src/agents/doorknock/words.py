"""What a typed message means, by rule: no network, no model, no database.

    plain(text)                  Slack's markup taken out, line breaks kept
    command(text, stops)         an exact command ("list 8 from ...", "undo 3", "start ..."), or None
    entries(text, stops)         one message cut into the houses it reports, a line for each
    take_house(text, stops)      which house the message names, and the rest of it
    only_house(text, stops)      the house, when the message names one and says nothing else
    result(text)                 the result the words say, when a rule can be sure
    come_back(text, today)       the day to go back, when one is named

A house is never guessed. Numbers are the trap: "3 no answer" is house 3 on the list, "2380 samp no answer"
is a street address, "2 cars at 100 example" is neither house 2 nor a list number, "10 min away" is not a
house at all, and "2400 S Example" is not the house at 2400 N Example. Whatever could be read two ways, or
only might be a house, comes back with sure=False (or as more than one), so the caller asks.
"""
from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from datetime import date, timedelta

from .settings import LEAD_WORDS

_LINK = re.compile(r"<([^<>|]+)\|([^<>]*)>")
_BARE = re.compile(r"<(?:tel:|mailto:)?([^<>|]+)>")
_MENTION = re.compile(r"<[@#!][^>]*>")
_TAGS = re.compile(r"</?\s*(?:user|role)\s*>", re.I)
BANNED = {chr(0x2014): ", ", chr(0x2013): "-", chr(0x2018): "'", chr(0x2019): "'", chr(0x201C): '"', chr(0x201D): '"',
          chr(0x00A0): " "}
_GAP = r"[\s.\-/()" + chr(0x2013) + chr(0x2014) + r"]{0,4}"
# Three, three and four digits however they are spaced, a social security number, or three and four with a mark
# between. Grouped that way on purpose: "12/15/2026 11:00" and "100 - 2400 sqft" are not phone numbers.
PHONE = re.compile(r"(?<![\d$/])\+?(?:1" + _GAP + r")?\(?\d{3}\)?" + _GAP + r"\d{3}" + _GAP + r"\d{2}[\s.\-]?\d{2}(?![\d/])"
                   r"|(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)"
                   r"|(?<![\d$.,/\-])(?<!lot )(?<!unit )(?<!from )(?<!apt )(?<!case )(?<!Lot )(?<!Unit )(?<!From )\d{3}[.\-]\d{4}(?![\d/\-]|\s*(?:block|sq))")
EMAIL = re.compile(r"[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)+")
# Last names that are also everyday words: taken out only beside the first name or a title, never on their own.
_EVERYDAY = set("""HOUSE YOUNG LONG WHITE BLACK GREEN BROWN GRAY GREY PARK PARKS HILL HILLS PRICE RICH BEST DAY DAYS MAY WILL CHURCH BELL LOVE
WEST NORTH SOUTH EAST WOOD WOODS STONE FIELD FIELDS BANK BANKS RIVER RIVERS LANE STREET SAVAGE SHORT SMALL STRONG SHARP WISE EARLY
WINTER SUMMER SPRING WEEKS FRIDAY GOOD HOME HOMES FREE GOLD SILVER STAR CROSS FORD GRANT HALL HEAD HOPE JUDGE LAW LITTLE LOW MOON
NICE PEACE POOL POOR PROPER QUICK RICE ROSE SALE SALES SELF SMART SNOW SOLD SWEET TRUE VINE WALL WATERS WELLS OWNER CALL DOOR""".split())


def plain(text) -> str:
    """Slack's text as the person typed it: mentions out, links as their label, entities undone, quotes
    and dashes plain, line breaks kept, and nothing DataSift would read as a tag on a person."""
    t = _MENTION.sub(" ", str(text or ""))
    t = _LINK.sub(lambda m: m.group(2) or m.group(1), t)
    t = _BARE.sub(lambda m: m.group(1), t)
    t = html.unescape(t)
    t = _TAGS.sub("", t).replace("<", "").replace(">", "")       # a <user>id</user> in a note emails that person
    for bad, good in BANNED.items():
        t = t.replace(bad, good)
    lines = [" ".join(ln.split()) for ln in t.splitlines()]
    return "\n".join(ln for ln in lines if ln).strip()


def scrub(text, people=()) -> str:
    """Words as Slack may show them: no phone number, no email, and no last name of the people given
    ([(first, last)], the record's owners). Anyone else's name stays: it may be who to ask for."""
    t = PHONE.sub("", EMAIL.sub("", str(text or "")))
    for pair in people or ():
        first, last = (list(pair) + ["", ""])[:2]
        for piece in last_names(last):
            t = _no_last(t, str(first or "").strip(), piece)
    return " ".join(t.split())


_SUFFIX = {"JR", "SR", "II", "III", "IV", "ETAL", "ET", "AL", "TRUST", "TRUSTEE", "ESTATE", "LLC", "AND", "OR", "OF", "THE"}


def last_names(last) -> list[str]:
    """The names inside a stored last name: "Alpha Jr" is Alpha, "Beta & Gamma" is both, "O'Delta" is one."""
    parts = [p for p in re.findall(r"[A-Za-z][A-Za-z'\-]*", str(last or "")) if p.upper().strip("'-") not in _SUFFIX]
    out = [" ".join(parts)] if len(parts) > 1 else []
    for p in parts:
        out += [p] + ([x for x in p.split("-") if len(x) >= 3] if "-" in p else [])
    return [p for p in out if len(p) >= 2]


def _no_last(t: str, first: str, last: str) -> str:
    if len(last) < 2:
        return t
    letters = re.sub(r"[^A-Za-z]", "", last)
    # "OBRIEN" on the record is "O'Brien" in a note, "Mcdonald" is "McDonald", "De La Cruz" is one name.
    L = r"[\s\-]+".join(r"['\-]?".join(re.escape(ch) for ch in re.sub(r"[^A-Za-z]", "", w)) for w in last.split())
    for f in {first, first.split()[0] if first else ""} - {""}:
        F = re.escape(f)
        t = re.sub(r"(?i:\b(%s))(?:\s+[A-Z][\w.'\-]*){0,2}\s+(?i:%s)\b" % (F, L), r"\1", t)
        t = re.sub(r"(?i)\b%s,?\s+(%s)\b" % (L, F), r"\1", t)
    t = re.sub(r"(?i)\b(?:Mr|Mrs|Ms|Miss|Dr)\.?\s+%s\b" % L, "the owner", t)
    if letters.upper() not in _EVERYDAY and len(letters) >= 3:
        t = re.sub(r"\b(?i:the)\s+(?i:%s)e?s\b(?!')" % L, "the owners", t)          # "the Alphas are moving"
        t = re.sub(r"\b([A-Z][\w'\-]*\.?)\s+(?i:%s)\b" % L, r"\1", t)          # "Amy Rebecca Alpha" is Amy Rebecca
        # A short one ("Lee") only where it is written as a name; a longer one however it is written.
        t = re.sub(r"\b%s\b" % (("(?i:%s)" % L) if len(letters) >= 4 else "(?=[A-Z])(?i:%s)" % L), "the owner", t)
    return t


# ---------------------------------------------------------------------- streets
_ABBR = {"STREET": "ST", "AVENUE": "AVE", "ROAD": "RD", "DRIVE": "DR", "LANE": "LN", "COURT": "CT", "CIRCLE": "CIR",
         "BOULEVARD": "BLVD", "PLACE": "PL", "TERRACE": "TER", "HIGHWAY": "HWY", "PARKWAY": "PKWY", "TRAIL": "TRL",
         "COVE": "CV", "CROSSING": "XING", "POINT": "PT", "SQUARE": "SQ", "BEND": "BND", "TRACE": "TRCE",
         "NORTH": "N", "SOUTH": "S", "EAST": "E", "WEST": "W", "NORTHEAST": "NE", "NORTHWEST": "NW", "SOUTHEAST": "SE",
         "SOUTHWEST": "SW"}
_DIRECTIONS = {"N", "S", "E", "W", "NE", "NW", "SE", "SW"}
_KINDS = {"ST", "AVE", "RD", "DR", "LN", "CT", "CIR", "BLVD", "PL", "TER", "HWY", "PKWY", "TRL", "WAY", "PIKE", "LOOP", "RUN",
          "CV", "PT", "SQ", "ROW", "PATH", "PASS", "BND", "XING", "TRCE", "ALY", "ALLEY", "PLZ", "PLAZA"}
# Words a result starts with. After a house number, any other word may be something else entirely.
_RESULT_START = set("""NO NOT NOBODY NONE LEFT TALKED SPOKE MET VACANT EMPTY WRONG INTERESTED OWNER OWNERS RENTER RENTERS
TENANT TENANTS TOLD SOMEONE PACKET SAID SAYS THEY HE SHE WIFE HUSBAND DEAD DIED DECEASED REFUSED NH NA KNOCKED ANSWERED
DROPPED HOME NEIGHBOR NEIGHBOUR CANT COULDNT DIDNT WASNT WERENT ISNT HOUSE AGAIN WANTS WANT WILL ASKED STOP DONT DO NEVER
NOONE GUY MAN WOMAN LADY KID SON DAUGHTER SPOKEN IS WAS LOOKS PASSED VERY NEEDS CALL CALLED WARM HOT COLD FOLLOW NEW
TALK SOLD ALREADY HAD GOT LIVES LIVING STILL THE A AN MY OUR HIS HER THEIR I WE GAVE HUNG PUT NOTE""".split())
# A number in front of one of these counts something. It is not a house.
# ("3 left" counts the houses still to do; "3 left a card" is house 3.)
_COUNT = re.compile(r"^(?:(?:more|to go|done|down|remaining|houses|doors|stops|of|attempts?|tries|visits?|knocks?|trips?|days?|weeks?|months?|years?|minutes?|mins?|hours?|hrs?|hr|"
                    r"miles?|mi|am|pm|a\.m|p\.m|o'?clock|percent|times?|x|k|thousand|grand|dollars|bucks|feet|ft|sqft|th|beds?|baths?|"
                    r"packets?\s+(?:left|to go|remaining|down|short|per|each|in)|packets)\b|left\s*(?:$|[.,;!?]|(?:to (?:do|go|knock)|then|on (?:the|my|our) list|before|after|"
                    r"today|now|for)\b))", re.I)
# In front of one of these it may count something ("2 cars at 100 example") or be a house ("3 truck in the drive, no
# answer"), so a house it would be is asked about.
_MAYBE = re.compile(r"^(?:people|guys|men|women|cars?|trucks?|vans?|dogs?|kids|brothers|sisters|sons|daughters|tenants|renters|owners|neighbou?rs|"
                    r"(?:vacant|empty|abandoned|boarded)\s+(?:up\s+)?(?:lots?|houses|homes|properties|places|units))\b", re.I)
_TALLY = re.compile(r"\b(?:so far|in a row|total|altogether|all together|out of|apiece|on this (?:street|block|road)|next door)\b", re.I)
_LEAD = re.compile(r"^(?:(stop|house|door|number|no\.|num|#)\s*#?\s*)?(\d{1,6})\b(?:st|nd|rd|th)?\s*[.):,;\-]*\s*", re.I)
_TIME = re.compile(r"^(?:at\s+|around\s+)?(?:1[0-2]|0?[1-9])(?::[0-5]\d\s*(?:am|pm|a\.m\.?|p\.m\.?)?|\s*(?:am|pm|a\.m\.?|p\.m\.?))(?![\w])[\s,:;.\-]*", re.I)
_PAIR = re.compile(r"^(?:(?:stops?|houses?|doors?|numbers?|#)\s*)?#?(\d{1,3})\s*(?:,\s*(?:and\s+)?|&|\+|\band\b|/|-|\bto\b|\bthru\b|\bthrough\b)\s*"
                   r"(?:stop |house |door |#)?(\d{1,3})\b(?!\s*(?:/|:|am\b|pm\b))", re.I)
_NUMBER = re.compile(r"(?<![\w$%])(?<!\d[/.:\-])#?(\d{1,6})(?!\w|%|:\d|/\d|\.\d|-\d)")
_NOT_A_HOUSE = re.compile(r"(?:\b(?:attempt|try|visit|knock|time|trip|apt|apartment|unit|suite|ste|bldg|building|trailer|trlr|space|rm|side|next door|across)\s*#?|[$:])$", re.I)
_NOT_A_DOOR = re.compile(r"(?:\b(?:code|lockbox|pin|gate|box|lot|phone|call|text|is|was)|[#$:=])\s*$", re.I)     # "gate code 2380"
_CONJ = re.compile(r"(?:[,;&+/.]|\b(?:and|then|also|plus)\b)\s*(?:at\s+)?(?:(?:stop|house|door|number)\s*#?\s*|#\s*)?$", re.I)
_AT = re.compile(r"\bat\s+(?:(?:stop|house|door|number)\s*#?\s*|#\s*)?$", re.I)
_MARKED = re.compile(r"\b(?:stop|house|door)\s*#?\s*$", re.I)
_A_RANGE = re.compile(r"\b(?:at|by|after|around|about|until|til|till|before|between|back|call|home|from|are|is|has|have|works?|a)\s+\d+\s*(?:am|pm)?\s*(?:and|or|,|to|-)\s*$", re.I)     # "between 3 and 4"
_SAME = re.compile(r"(?:(?:the |all )?same|ditto|too|also|as well|got one(?: too)?|(?:the |his |her |their )?(?:owner|wife|husband|son|daughter|mom|mother|dad|father|brother|"
                   r"sister|kid|renter|tenant|neighbou?r|guy|man|woman|lady|someone|somebody|he|she|they) (?:answered|died|said|told|talked|came out|refused))\b", re.I)
_NEAR = re.compile(r"\b(?:across(?: the street)? from|next(?: door)? to|near|beside|behind|past|same owner as|owner of|neighbou?r (?:of|at)|corner of|down from|up from)\s*$", re.I)
_BEGINS = re.compile(r"(?:[,;.&+/]|\b(?:and|then)\b)\s*$", re.I)
_IS = re.compile(r"^(?:is|was|were|looks?|looked|seems?)\s+", re.I)
# A street address somewhere else ("1 no answer, 12 oak ln vacant"), whether or not it is on the list.
_ELSEWHERE = re.compile(r"(?<![\d.:$/\-])\d{1,6}\s+((?:[A-Za-z][\w']*\s+){1,3}?)(?:st|street|ave|avenue|rd|road|dr|drive|ln|lane|ct|court|cir|circle|blvd|pl|place|"
                        r"way|pike|ter|terrace|hwy|pkwy|trl|trail|loop|run|cv|cove)\b", re.I)
_SMALL = set("IN THE ON AT A AN BY OF TO AND OR FOR WITH FROM ACROSS DOWN UP IS WAS NO NOT LEFT HIS HER THEIR OUR MY".split())
_A_TIME = re.compile(r"\b(?:at|by|after|around|until|til)\s*$", re.I)                  # "come back at 4, left packet"


def _toks(text) -> list[str]:
    return [_ABBR.get(w, w) for w in re.findall(r"[A-Z0-9]+", str(text or "").upper().replace("'", ""))]


def _starts(said: str, word: str) -> bool:
    """Does what the person typed stand for this street word? Whole word, or its first three letters or more."""
    return said == word or (len(said) >= 3 and word.startswith(said))


def _addr(stop: dict) -> tuple[str, set, list[str], str]:
    """(house number, its directions, the words of the street's name, its ending) of a stop."""
    t = _toks((stop.get("street") or "").split(",")[0])
    if not t or not t[0].isdigit():
        return "", set(), t, ""
    rest, dirs = t[1:], set()
    while len(rest) > 1 and rest[0] in _DIRECTIONS:
        dirs.add(rest.pop(0))
    kind, cut = "", len(rest)
    for i in range(len(rest) - 1, 0, -1):               # never the first word: "Court St" keeps Court
        if rest[i] in _KINDS:
            kind, cut = rest[i], i
            break
    dirs |= {x for x in rest[cut + 1:] if x in _DIRECTIONS}
    return t[0], dirs, rest[:cut], kind


def _towns(stops: list[dict]) -> frozenset:
    """The first word of every town these houses are in, the empty houses' towns too."""
    places = [x.get("city") for x in stops] + [str(x.get("about") or "").partition(",")[2] for x in stops]
    return frozenset(t[0] for t in map(_toks, places) if t and len(t[0]) > 3)


def _match(after: str, stop: dict, towns: frozenset = frozenset()) -> tuple[str, bool] | None:
    """How the words right after a house number fit this stop's street. None when they are another street, else
    (what is left of the words, whether the direction, the ending and the town agree)."""
    _, dirs, name, kind = _addr(stop)
    if not name:
        return None
    left, said_dirs, said_kind, started, elsewhere = after, set(), "", False, False
    queue, city = list(name), _toks(stop.get("city"))
    own, zip5 = city[:1], str(stop.get("zip") or "")
    tail = {str(stop.get("st") or "").upper(), zip5} - {""}
    while left:
        m = re.match(r"[ \t]*([A-Za-z0-9']+)(?=[\s.,;:!?\-]|$)[.,]?[ \t]*", left)
        if not m:
            break
        w = (_toks(m.group(1)) or [""])[0]
        if queue and _starts(w, queue[0]):
            queue.pop(0)
            started = True
        elif not started and w in _DIRECTIONS:
            said_dirs.add(w)
        elif started and any(_starts(w, q) for q in queue[1:]):
            while not _starts(w, queue[0]):
                queue.pop(0)
            queue.pop(0)
        elif started and not said_kind and w in _KINDS:
            said_kind = w
        elif started and w in _DIRECTIONS:
            said_dirs.add(w)
        elif started and (city and len(w) > 3 and w == city[0] or w in tail):
            city = city[1:] if city and w == city[0] else city
        elif started and not queue and (w in towns and w not in own or zip5 and len(w) == 5 and w.isdigit()):
            elsewhere = True                             # "100 example, maryville" is not the one in Knoxville
        else:
            break
        left = left[m.end():]
    if not started:
        return None
    nxt = _toks(left.split("\n")[0])[:3]
    if nxt and not said_kind and (queue or not nxt[0].isdigit()) and nxt[0] not in _RESULT_START and any(x in _KINDS for x in nxt[1:3]):
        return None                                     # "214 old other rd" is not 214 Old Sample Pike; "100 example, 200 sample ave" is two
    return left.strip(" \t,.;:-"), not (said_dirs - dirs) and not (said_kind and kind and said_kind != kind) and not elsewhere


def _key(stop: dict) -> tuple:
    return stop.get("record") or stop.get("street"), bool(stop.get("about"))


def uniq(stops: list[dict]) -> list[dict]:
    out, seen = [], set()
    for s in stops:
        k = _key(s)
        if k not in seen:
            seen.add(k)
            out.append(s)
    return out


def _spots(text: str, stops: list[dict]) -> list[tuple[dict, set]]:
    """[(a stop whose house number AND street are both written in the words, the places where they agree)]."""
    out, towns = [], _towns(stops)
    for s in stops:
        num = _addr(s)[0]
        at = [(m.start(), got[1]) for m in re.finditer(r"(?<![\d.:$])%s(?![\d:%%])" % num, text)
              for got in [_match(text[m.end():], s, towns)] if got] if num else []
        if at:
            out.append((s, {p for p, agrees in at if agrees}))
    return out


def _about(stops: list[dict]) -> list[dict]:
    """Each decision maker's stop under the address of the empty house it is about."""
    return [dict(s, n=0, street=s["about"].split(",")[0], city=s["about"].partition(",")[2].strip()) for s in stops if s.get("about")]


def _inside(text: str, stops: list[dict]) -> tuple[list[dict], list[dict]]:
    """The stops whose house number AND street are both written somewhere in the words: (agreeing, not quite)."""
    found = _spots(text, stops)
    return uniq([s for s, at in found if at]), uniq([s for s, at in found if not at])


def _alone(text: str, stops: list[dict]) -> list[dict]:
    """The stops whose street is named with no house number: the whole name, and a one-word name only when it
    opens the message or carries its ending ("church st"). Never certain: "they were at church" is not a house."""
    up, out = _toks(text), []
    for s in stops:
        num, _, name, kind = _addr(s)
        n = len(name)
        if not (num and name):
            continue
        for i in range(len(up) - n + 1):
            if up[i:i + n] == name and ((n >= 2 and len("".join(name)) >= 6) or (kind and up[i + n:i + n + 1] == [kind]) or
                                        (n == 1 and i == 0 and len(name[0]) >= 5)):
                out.append(s)
                break
    return uniq(out)


@dataclass
class House:
    stops: list            # every stop it could be (0 none, 1, 2+ ask)
    rest: str              # the message without the house
    named: bool            # the message did name something, whether or not it matched
    said: str = ""         # what it named, as typed
    sure: bool = True      # False: it only might be this house, so it is asked about before anything is saved
    several: bool = False  # more than one house in one line


def _of(stops: list[dict], n: int) -> list[dict]:
    return uniq([s for s in stops if int(s.get("n") or 0) == n])


def _says(words_after: str) -> bool:
    """Do these words open with what happened at a door?"""
    t = _IS.sub("", words_after.lstrip(" \t.):,;=-"))
    return bool(t) and (any(rx.match(t) for rx in _RX.values()) or bool(_SAME.match(t)))


def _place_says(clause: str) -> bool:
    """Is this clause a result that has a place ("left packet at 4"), and not a talk that has a time ("talked to him at 4")?"""
    return any(_RX[k].search(clause) for k in ("packet", "none", "vacant", "wrong")) and not any(_RX[k].search(clause) for k in ("talked", "someone")) or \
        bool(re.search(r"\b(?:same|ditto)\b", clause, re.I))


def _mentions(line: str, stops: list[dict]) -> list[set]:
    """Every place in the line that names a house, as the houses it could be. A house that is not on the list is an
    empty set. When no one house fits every place, the line is about more than one."""
    at: dict[int, set] = {}
    # The empty house's address stands for the decision maker's stop only where that house is not on a list itself.
    for some in (stops, _about(stops)):
        taken = set(at)
        for s, places in _spots(line, some):
            for p in places - taken:
                if not _NEAR.search(line[:p]):           # "across from 2380 sample" says where, not which
                    at.setdefault(p, set()).add(_key(s))
    other = {m.start() for m in _ELSEWHERE.finditer(line) if m.start() not in at and not _SMALL & set(m.group(1).upper().split())}
    lead, m = -1, _LEAD.match(line)
    if m:
        rest = line[m.end():]
        if m.group(1) or not (_COUNT.match(rest) or _MAYBE.match(rest) or _TALLY.search(rest)):
            lead = m.start(2)
            if lead in other:
                at[lead] = set()                         # "12 oak ln ...": an address, not house 12
            elif m.group(1) or lead not in at:
                could = {_key(s) for s in stops if int(s.get("n") or 0) == int(m.group(2)) or (not m.group(1) and _addr(s)[0] == m.group(2))}
                if could or _says(rest):
                    at[lead] = could
    out = list(at.values())
    for m in _ELSEWHERE.finditer(line):                  # with a result right on it ("12 oak ln vacant"), or a clause of its own; "lives at 12 oak ln, no answer" is neither
        if m.start() in other and m.start() != lead and not _NEAR.search(line[:m.start()]):
            after = line[m.end():]
            if _says(after) and (after.lstrip()[:1] not in (",", ";", ".") or _BEGINS.search(line[:m.start()])):
                out.append(set())
    for m in _NUMBER.finditer(line):
        p, txt, before, after = m.start(1), m.group(1), line[:m.start()], line[m.end():]
        if p in at or p == lead or p in other or _NOT_A_HOUSE.search(before.rstrip(" ")) or _TALLY.search(after):
            continue
        n = int(txt)
        on = {_key(s) for s in stops if len(txt) <= 3 and int(s.get("n") or 0) == n or _addr(s)[0] == txt}
        on |= {_key(s) for s in _about(stops) if len(txt) >= 3 and _addr(s)[0] == txt}
        conj, here = bool(_CONJ.search(before)), _AT.search(before)
        word_after = after.lstrip(" \t.):,;=-")
        if _COUNT.match(word_after) or _MAYBE.match(word_after):
            continue                                     # "2 tenants upstairs", "3 times"
        if _says(after):
            if _A_TIME.search(before.rstrip(" ")) and after[:1] in (",", ";", ".") and n <= 12:
                continue                                 # "come back at 4, left packet"
            if on and not (len(txt) >= 3 and _NOT_A_DOOR.search(before)):
                out.append(on)
            elif not on and conj and len(txt) <= 4:
                out.append(set())                        # "1 no answer, 40 left packet"
        elif not on or _A_RANGE.search(before):
            continue
        elif not after.strip(" .!)") or after.lstrip()[:1] in (",", ";", ".", ")") or re.match(r"\s*(?:and|&|then)\b", after):
            if _MARKED.search(before):
                out.append(on)                           # "... house 4", but not "packet on door 2 cars in drive"
            elif here:
                clause = re.split(r"[,;.]|\b(?:and|then)\b", before[:here.start()])[-1]
                begins = here.start() - len(clause)
                named = any(begins <= q < here.start() for q in at)      # "1 talked to owner at 4": that clause has its house, so 4 is a time
                told = any(rx.search(line[:begins]) for rx in _RX.values())      # "100 example, no answer at 4": nothing was told before it
                if not named and (len(txt) >= 3 or told and _place_says(clause)):
                    out.append(on)                       # "no answer at 100 example, left packet at 4"
            elif conj:
                out.append(on)                           # "left packet at 100 example and 4"
    return out


def _several(line: str, stops: list[dict], pair_only: bool = False) -> bool:
    m = _PAIR.match(line)
    if m:
        a, b = _of(stops, int(m.group(1))), _of(stops, int(m.group(2)))
        if a and b and a[0] is not b[0]:
            return True
    if pair_only:                                        # "skip 1 2"
        more = re.match(r"^\s*(?:(?:stop|house|door)\s*#?|#)?\s*\d{1,3}((?:[\s,&+]|and)+(?:#|house |stop )?\d{1,3})+\s*$", line, re.I)
        return bool(more) and len({n for n in re.findall(r"\d+", line) if _of(stops, int(n))}) > 1
    named = _mentions(line, stops)
    return len(named) > 1 and not set.intersection(*named) and not _one_breath(line, stops, named)


def _one_breath(line: str, stops: list[dict], named: list[set]) -> bool:
    """"3 no answer at 100 demo ln": a bare number in front, then one address with nothing said after it. The 3 may be a
    house or a count, so it is asked about."""
    m = _LEAD.match(line)
    if not m or m.group(1) or len(named) != 2:
        return False
    at = {p for _, places in _spots(line, stops) for p in places}
    if len(at) != 1 or m.start(2) in at:
        return False
    p = at.pop()
    between = line[m.end():p]
    if re.search(r"[,;.&+/]|\b(?:and|then)\b", between) or re.search(r"\b(?:same|ditto|too|also)\b", line[p:], re.I):
        return False
    # "2 big dogs at 100 example, nobody home": nothing was told of the 2, so it may be a count.
    return not any(rx.search(between) for rx in _RX.values()) or not any(rx.search(line[p:]) for rx in _RX.values())


def _narrow(found: list[dict], line: str, stops: list[dict]) -> list[dict]:
    """Two houses fit one place in the words, and another place says which ("45 Example Ct (for 102 Example St)")."""
    named = _mentions(line, stops) if len(found) > 1 else []
    both = set.intersection(*named) if named else set()
    return [s for s in found if _key(s) in both] or found


def take_house(text: str, stops: list[dict], opening: bool = False) -> House:
    """The house a message names: its opening number, an address written anywhere in it, or a street's name.
    `opening` is for a command ("note 1 mail goes to 2380 sample"): the house it opens with is the house."""
    t = text.strip()
    body = _TIME.sub("", t, count=1) or t              # "2:15 no answer at 100 example": the time is not a house
    line = body.split("\n")[0]
    whole = " ".join(body.split("\n")) if _LEAD.match(line) else line
    if _several(whole, stops, opening):
        return House([], t, True, line[:40], several=True)
    m = _LEAD.match(body)
    good, odd = _inside(body, stops)
    if not m:
        return _unnumbered(t, body, stops, good, odd)
    word, num, rest = (m.group(1) or "").lower(), m.group(2), body[m.end():]
    if not word and _COUNT.match(rest):
        return _unnumbered(t, body, stops, good, odd)   # "10 min away", "3 left", "1 packet left"
    if not word and _MAYBE.match(rest):
        h = _unnumbered(t, body, stops, good, odd)      # "2 cars at 100 example"; else it may be house 2, so it is asked
        maybe = _of(stops, int(num))
        return h if h.stops or not maybe else House(maybe, t, False, num, sure=False)
    towns = _towns(stops)
    hits = [(s, got) for s in stops if not word and _addr(s)[0] == num for got in [_match(rest, s, towns)] if got]
    if hits:
        fits = [(s, got) for s, got in hits if got[1]]
        found = _narrow(uniq([s for s, _ in fits or hits]), whole, stops)
        left = min((got[0] for _, got in fits or hits), key=len)
        # A direction or an ending that does not agree ("2400 S Example" on a 2400 N Example St) is asked about.
        return House(found, left, True, (num + " " + rest.split("\n")[0][:20]).strip(), sure=bool(fits))
    by_number = _of(stops, int(num))
    toks = _toks(rest.split("\n")[0])[:4]
    known = not toks or toks[0] in _RESULT_START or bool(_RX["none"].match(rest))
    said = (body[:m.end()] + " ".join(rest.split()[:3])).strip()
    if word or opening and by_number and not any(x in _KINDS for x in toks[1:4]):
        return House(by_number, rest.strip(), True, num if by_number else said)
    if not known:
        if good or odd:
            both = uniq(by_number + (good or odd))       # "1 next to 2380 sample": the number in front may be the house
            return House(both, t, True, (good or odd)[0].get("street") or "", sure=len(good) == 1 and len(both) == 1)
        if any(x in _KINDS for x in toks[1:4]) or (len(num) >= 3 and not by_number):
            return House([], rest.strip(), True, said)  # "12 sample ave no answer": a street that is not on the list
        looks = any(len(toks[0]) >= 3 and _starts(toks[0], w[0]) for w in (_addr(s)[2] for s in stops) if w)
        if by_number and not looks:
            return House(by_number, rest.strip(), True, num, sure=False)
        return House([], rest.strip(), True, said) if looks else House([], t, False)
    if not word and _TALLY.search(rest):
        return House(by_number, rest.strip(), bool(by_number), num, sure=False)     # "4 not home so far" may be a count
    here = uniq([s for s in stops if _addr(s)[0] == num])
    both = uniq(by_number + here)
    elsewhere = [s for s in good + odd if s not in both]
    if both and elsewhere:
        return House(uniq(both + elsewhere), rest.strip(), True, num, sure=False)
    return House(both, rest.strip(), True, num if both else said)


def _unnumbered(t: str, body: str, stops: list[dict], good: list[dict], odd: list[dict]) -> House:
    good = _narrow(good, body.split("\n")[0], stops)
    if good:
        line = body.split("\n")[0]
        beside = all(_NEAR.search(line[:p]) for x, places in _spots(line, good) for p in places)      # "no answer next to 100 example"
        return House(good, t, True, good[0].get("street") or "", sure=not beside)
    if odd:
        return House(odd, t, True, odd[0].get("street") or "", sure=False)
    alone = _alone(body, stops)
    if alone:
        return House(alone, t, True, alone[0].get("street") or "", sure=False)
    return House([], t, False)


_FILLER = set("THE ONE AT IT WAS IS ITS HOUSE ON THAT THATS STOP NUMBER DOOR FOR YES I MEAN MEANT PLEASE THANKS".split())


def only_house(text: str, stops: list[dict]) -> dict | None:
    """The house, when the message names exactly one and says nothing else. "4 vacant" says something else. Between two
    stops at one decision maker's door, the empty house says which ("the one for 102"). It never says yes to one."""
    h = take_house(text, stops)
    if h.several:
        return None
    if not h.stops and len(_about(uniq(stops))) > 1:
        about = take_house(text, _about(stops)).stops
        nums = [w for w in _toks(text) if w.isdigit()]
        if not about and len(nums) == 1:
            about = uniq([s for s in _about(stops) if _addr(s)[0] == nums[0]])
        h = House([s for s in uniq(stops) if _key(s) in {_key(a) for a in about}], text, True)
    if len(h.stops) != 1:
        return None
    s = h.stops[0]
    num, dirs, name, kind = _addr(s)
    street = {num, kind, str(int(s.get("n") or 0))} | dirs | set(_toks(s.get("city"))) | set(_toks(s.get("about")))
    left = [w for w in _toks(text) if w not in street and w not in _FILLER and not any(_starts(w, x) for x in name)]
    return None if left else s


def entries(text: str, stops: list[dict]) -> list[str]:
    """One message as the houses it reports. Lines that each open with a house and say what happened there are
    each their own; any other line belongs to the one above it ("100 example no answer" / "dog in the yard")."""
    lines = text.split("\n")
    if len(lines) < 2:
        return [text]

    def opens(line: str) -> bool:
        h = take_house(line, stops)
        return h.several or (len(h.stops) >= 1 and h.named and bool(_LEAD.match(line)) and (bool(result(h.rest)[0]) or not h.rest.strip()))
    out: list[str] = []
    for i, line in enumerate(lines):
        if i == 0 or opens(line):
            out.append(line)
        else:
            out[-1] += "\n" + line
    if len(out) > 1 and not opens(lines[0]) and not take_house(out[0], stops).named:
        out = out[1:]                                   # a heading over the list ("today's doors:")
    return out


# ---------------------------------------------------------------------- commands
@dataclass
class Command:
    name: str
    number: int = 0
    text: str = ""
    extra: dict = field(default_factory=dict)


_LIST = re.compile(r"^(?:list|route|door list|new list|new route)(?:\s+(\d{1,2}))?(?:\s+(?:from|start(?:ing)?(?:\s+(?:from|at))?)\s+(.*\d.*))?$", re.I)
_MORE = re.compile(r"^more(?:\s+(?:doors|houses|please))?$", re.I)
_UNDO = re.compile(r"^(?:(?:oops|sorry|wait|no|please|hey|uh|um)[,!. ]+)*undo\b[,:]?\s*(.*)$", re.I)
_UNDO_SAID = re.compile(r"^(?:(?:oops|sorry|wait|no)[,!. ]+)*(?:take (?:that|it) back|scratch that|cancel that|delete that)$", re.I)
_UNDO_FILLER = re.compile(r"\b(?:the|that|it|this|my|last|one|thing|knock|please|pls|thanks|again|just|now|entry|log)\b", re.I)
_SKIP = re.compile(r"^skip\s+(.+)$", re.I)
_ADD_NOTE = re.compile(r"^add\s+(?:a\s+)?note\s+(?:to\s+|on\s+|for\s+)?(.+)$", re.I | re.S)
_ADD = re.compile(r"^add\s+(\d.+|https?://\S+|[0-9a-f]{8}-[0-9a-f\-]{27,}.*)$", re.I)
_START = re.compile(r"^start(?:ing)?(?:\s+(?:at|from))?\s+(\d.+)$", re.I)
_NOTE = re.compile(r"^note\s+(?:for\s+|on\s+|to\s+)?(.+)$", re.I | re.S)
_STATUS = re.compile(r"^(?:set\s+)?status\s+(?:of\s+|for\s+|on\s+)?(.+)$", re.I)
_SHOW = re.compile(r"^(?:show|history|info|details?)\s+(?:me\s+)?(?:for\s+|on\s+|of\s+)?(.+)$", re.I)
_NAME = re.compile(r"^(?:name|my name is)\s+([A-Za-z][A-Za-z'\-]{1,19})\.?$", re.I)
_CALLED = re.compile(r"^(?:i'?m|i am|it'?s|name is|my name is|name|call me)?\s*([A-Za-z][A-Za-z'\-]{1,19})[.!]?$", re.I)
_NOT_NAMES = {"here", "there", "done", "good", "back", "home", "outside", "lost", "late", "ready", "leaving", "driving",
              "finished", "sorry", "sure", "not", "at", "on", "in", "going", "ok", "okay", "fine", "stuck", "please", "tag", "tags",
              "no", "yes", "later", "what", "why", "who", "nope", "yep", "yeah", "thanks", "wait", "stop", "list", "undo", "help",
              "oops", "sorry", "hold", "hello", "hey", "hi", "cool", "great", "nice", "lunch", "soon", "busy", "cold", "hot", "tired",
              "hungry", "freezing", "more", "route", "traffic", "lol", "haha", "huh", "really", "nothing", "never", "maybe", "wrong", "empty", "gone"}
_HELP = re.compile(r"^(?:help|commands?|\?+|what can i (?:type|do))$", re.I)
_YES = re.compile(r"^(?:yes|y|yep|yeah|yup|correct|confirm|do it|sure|ok|okay)[.! ]*$", re.I)
_NO = re.compile(r"^(?:no|n|nope|cancel|never ?mind|don'?t)[.! ]*$", re.I)          # never "stop": it may mean yes, stop them
_REPLACE = re.compile(r"^(?:replace|fix|change)(?: it)?[.! ]*$", re.I)
_COUNT_IT = re.compile(r"^(?:count|count it|count both|again|new|both|another)(?: it| one)?[.! ]*$", re.I)
_PLAINLY = re.compile(r"^(?:replace|count)(?: it| both)?[.! ]*$", re.I)        # what counts outside the question's own thread


def _is_house(arg: str, stops) -> bool:
    """Does a command's argument start with a house? What does not is somebody talking ("skip lunch")."""
    return bool(re.match(r"^(?:(?:stop|house|door)\s+)?#?\d", arg, re.I)) or bool(take_house(arg, list(stops)).stops)


def command(text: str, stops=()) -> Command | None:
    """An exact command, read from the whole message. A result ("3 no answer") is never a command, and neither
    is everyday talk that happens to open with one of the words ("start without me", "note to self")."""
    t = text.strip().rstrip(".!")
    if not t or ("\n" in t and not (_NOTE.match(t) or _ADD_NOTE.match(t))):
        return None
    if _HELP.match(t):
        return Command("help")
    m = _LIST.match(t)
    if m:
        return Command("list", number=int(m.group(1) or 0), text=(m.group(2) or "").strip())
    if _MORE.match(t):
        return Command("more")
    m = _UNDO.match(t)
    if m or _UNDO_SAID.match(t):
        what = (m.group(1) if m else "").strip()
        # An undo is never met with silence: what is left over is either a house or a question back.
        return Command("undo", text=what if _UNDO_FILLER.sub(" ", what).strip(" ,.!?") else "")
    for name, rx in (("note", _ADD_NOTE), ("add", _ADD), ("start", _START)):
        m = rx.match(text.strip() if name == "note" else t)
        if m and (name != "note" or _is_house(m.group(1), stops)):
            return Command(name, text=m.group(1).strip())
    for name, rx in (("skip", _SKIP), ("note", _NOTE), ("status", _STATUS), ("show", _SHOW)):
        m = rx.match(text.strip() if name == "note" else t)
        if m and _is_house(m.group(1).strip(), stops):
            return Command(name, text=m.group(1).strip())
    m = _NAME.match(t)
    if m and m.group(1).lower() not in _NOT_NAMES:
        return Command("name", text=m.group(1)[:1].upper() + m.group(1)[1:])
    return None


def a_name(text: str) -> str:
    """A first name, when a reply to "what name?" is one. Only read as an answer to that question, and never a
    word that says what happened at a door ("vacant") or answers something else ("replace")."""
    t = text.strip()
    m = _CALLED.match(t)
    if not m or m.group(1).lower() in _NOT_NAMES or mentions_result(t) or answer(t) or command(t):
        return ""
    return m.group(1)[:1].upper() + m.group(1)[1:]


def plainly(text: str) -> bool:
    """A "replace" or a "count" that can mean nothing else, so it counts outside its thread too."""
    return bool(_PLAINLY.match(text.strip()))


def answer(text: str) -> str:
    """yes, no, replace or count when the whole message is one of those, else ''."""
    t = text.strip()
    for name, rx in (("yes", _YES), ("replace", _REPLACE), ("count", _COUNT_IT), ("no", _NO)):
        if rx.match(t):
            return name
    return ""


# ---------------------------------------------------------------------- which result
_RX = {
    "stop": re.compile(r"\b(?:told (?:us|me) to (?:stop|leave|go)|(?:do ?n[o']?t|never|not to) (?:ever )?come back|no trespass\w*|"
                       r"(?:stop|quit) (?:coming|contacting|calling|texting|bothering)|leave (?:us|me|him|her|them) alone|"
                       r"off (?:my|his|her|their|the) property)\b", re.I),
    "died": re.compile(r"\b(?:passed away|deceased|is dead|has died|died|passed last|owner is dead|he passed|she passed)\b", re.I),
    "not_interested": re.compile(r"\b(?:(?:not|isn'?t|wasn'?t|aren'?t|un) ?interested|no interest|refused|said no|not selling|no thanks|"
                                 r"doesn'?t want to sell|don'?t want to sell)\b", re.I),
    "interested": re.compile(r"\b(?:interested|wants? (?:an |our |a )?(?:offer|number|price)|wants? to sell|ready to sell|"
                             r"will(?:ing)? to sell|open to (?:an )?offer)\b", re.I),
    "wrong": re.compile(r"\b(?:wrong (?:house|address|place)(?! number)|can'?t find|could ?n[o']?t find|no such (?:house|address)|"
                        r"house (?:is )?(?:gone|not there|torn down))\b", re.I),
    "vacant": re.compile(r"\b(?:vacant|abandoned|boarded up|(?:house )?(?:is |looks |looked |seems )?empty|moved out)\b", re.I),
    "someone": re.compile(r"\b(?:renters?|tenants?|roommate|neighbou?rs?|someone else|(?:his|her|their|the) (?:son|daughter|mom|"
                          r"mother|dad|father|brother|sister|kid|kids|grandson|granddaughter|nephew|niece|boyfriend|girlfriend)|"
                          r"kids? answered|not the owner)\b", re.I),
    "none": re.compile(r"\b(?:no ?(?:one|body|1)(?: was| is| ever)? (?:home|answered|there|came(?: out| to the door)?)|no ans(?:wer)?|nobody|not home|no one|"
                       r"wasn'?t home|weren'?t home|(?:did ?n[o']?t|never|has ?n[o']?t|have ?n[o']?t|have not|has not) answer(?:ed)?|"
                       r"(?:door )?not answered|no response|not there|nh|n/?a)\b", re.I),
    "packet": re.compile(r"\b(?:(?:left|dropped|hung|put|leave|leaving|dropping)\b[^.\n]{0,24}\b(?:packet|pkt|package|guide|card|note|"
                         r"letter|flyer|envelope|folder|info)|packet|pkt|lp)\b", re.I),
    "talked": re.compile(r"\b(?:talked|spoke|spoken|met|chatted|conversation|answered the door|answered)\b", re.I),
}
_HEAVY = ("stop", "died", "not_interested", "interested")
_NEGATED = re.compile(r"\b(?:not|no|never|without|nothing|neither|nor|cannot|(?:ca|ha(?:s|ve)|is|are|was|were|do|does|did|wo|would|could|should)n'?t)\b", re.I)
_PERSON = re.compile(r"\b(?:owner|wife|husband|he|she|him|her|they|them|guy|man|woman|lady|son|daughter|mom|mother|dad|father|brother|sister|"
                     r"kids?|renters?|tenants?|neighbou?rs?|roommate|someone|somebody|people|person|family)\b", re.I)
_OWN_NOT = re.compile(r"\b(?:(?:ca|could) ?n[o']?t find|not the owner|no such)\b", re.I)     # a "not" that is part of the result itself
_OPENS_VACANT = re.compile(r"^[\s,.;:\-]*(?:and\s+|but\s+)?(?:it'?s |it is |house is |house looks? |looks? |looked |seems? |appears? )?(?:to be )?"
                           r"(?:vacant|abandoned|boarded up|empty|house is empty|empty house)\b", re.I)
_OPENS_WRONG = re.compile(r"^[\s,.;:\-]*(?:it'?s |it was |the )?(?:wrong (?:house|address|place)(?! number)|can'?t find|could ?n[o']?t find|"
                          r"no such (?:house|address))\b", re.I)
_SHORT = {
    "interested": "interested", "they are interested": "interested", "theyre interested": "interested",
    "owner interested": "interested", "owner is interested": "interested", "very interested": "interested",
    "not interested": "not_interested", "owner not interested": "not_interested", "said not interested": "not_interested",
    "refused": "not_interested", "said no": "not_interested", "no interest": "not_interested",
    "told us to stop": "stop", "told me to stop": "stop", "stop": "stop", "do not come back": "stop", "dont come back": "stop",
    "owner died": "died", "died": "died", "deceased": "died", "owner deceased": "died", "passed away": "died",
    "owner passed away": "died", "owner is dead": "died",
    "vacant": "vacant", "looks vacant": "vacant", "wrong house": "wrong", "wrong address": "wrong", "cant find it": "wrong",
    "talked": "talked", "talked to owner": "talked", "talked to the owner": "talked", "spoke to owner": "talked",
    "someone else answered": "someone", "renter": "someone", "tenant": "someone", "renter answered": "someone",
    "no answer": "none", "not home": "none", "nobody home": "none", "no one home": "none", "nh": "none", "na": "none",
    "left packet": "packet", "packet": "packet", "no answer left packet": "packet", "no answer packet": "packet",
    "not home left packet": "packet", "nobody home left packet": "packet", "left a packet": "packet",
}


def bare(text: str) -> str:
    return " ".join(re.sub(r"[^a-z ]", " ", text.lower().replace("'", "")).split())


def mentions_result(text: str) -> bool:
    """Does it say anything about what happened at a door? "1 and 4 are on the same street" does not."""
    return any(rx.search(text) for rx in _RX.values())


def is_short(text: str) -> bool:
    """Is the whole message just the result's own words, with nothing a person would miss in the note?"""
    return bare(text) in _SHORT


def result(text: str) -> tuple[str, bool]:
    """(result code, sure). sure is True when the rule may be acted on as it is: the whole message is the
    result, or one plain everyday result with nothing heavier, nothing that says the opposite ("not vacant",
    "never spoke to anyone") and nobody who could have been handed the packet. The rest comes back ("", False)
    and a person or a model reads it."""
    b = bare(text)
    if not b:
        return "", False
    if b in _SHORT:
        return _SHORT[b], True
    rest = _RX["none"].sub(" ", text)          # "no one answered" must not also read as "answered"
    hits = {k for k, rx in _RX.items() if rx.search(rest if k in ("talked", "someone", "vacant", "wrong", "packet") else text)}
    if "not_interested" in hits:
        hits.discard("interested")
    if hits & set(_HEAVY):
        return "", False
    cues = hits - {"none"}
    if cues - {"packet"} and _NEGATED.search(_OWN_NOT.sub(" ", rest)):
        return "", False
    if hits & {"wrong", "vacant"} and hits & {"talked", "someone"}:
        return "", False
    if "wrong" in hits:
        return ("wrong", True) if _OPENS_WRONG.match(rest) and "vacant" not in hits else ("", False)
    if "vacant" in hits:
        return ("vacant", True) if _OPENS_VACANT.match(rest) else ("", False)
    if "packet" in hits and not hits & {"talked", "someone"}:
        # A packet is "no answer" only when nobody is in the words: "gave the owner the packet" is a talk.
        return ("packet", True) if not _PERSON.search(rest) and not _NEGATED.search(rest) else ("", False)
    if "someone" in hits and "none" not in hits:
        return "someone", True
    if "talked" in hits and "none" not in hits and "someone" not in hits:
        return "talked", True
    if hits == {"none"}:
        return "none", True
    return "", False


def lead_status(text: str) -> str:
    """The DataSift status these words name exactly ("warm lead" -> "Warm Lead"), or ''."""
    b = bare(re.sub(r"^(?:to|as|is|=|:)\s+", "", text.strip(), flags=re.I))
    b = re.sub(r"^(?:to|as|is)\s+", "", b)
    return LEAD_WORDS.get(b, "") or LEAD_WORDS.get(b + " lead", "")


# ---------------------------------------------------------------------- when to go back
_DAYS = {"monday": 0, "mon": 0, "tuesday": 1, "tues": 1, "tue": 1, "wednesday": 2, "wed": 2, "thursday": 3, "thurs": 3,
         "thur": 3, "thu": 3, "friday": 4, "fri": 4, "saturday": 5, "sat": 5, "sunday": 6, "sun": 6}
_GO = r"(?:come|go|going|coming|call|calls?|try|stop|swing|be|check|follow|meet|knock|return|back|again|wants? (?:us|me))"
_WHEN = re.compile(r"\b%s\b[^.\n]{0,40}?\b(tomorrow|today|next week|%s|\d{1,2}/\d{1,2}(?:/\d{2,4})?)\b" % (
    _GO, "|".join(sorted(_DAYS, key=len, reverse=True))), re.I)


def come_back(text: str, today: date, limit: int = 60) -> date | None:
    """The day the words say to go back, or None. Only a day that follows a word like back, call or try."""
    m = _WHEN.search(text)
    if not m:
        return None
    w = m.group(1).lower()
    d = None
    if w == "tomorrow":
        d = today + timedelta(days=1)
    elif w == "next week":
        d = today + timedelta(days=7)
    elif w == "today":
        return None
    elif w in _DAYS:
        ahead = (_DAYS[w] - today.weekday()) % 7
        d = today + timedelta(days=ahead or 7)
    else:
        p = [int(x) for x in w.split("/")]
        try:
            year = today.year if len(p) < 3 else (p[2] + 2000 if p[2] < 100 else p[2])
            d = date(year, p[0], p[1])
            if len(p) < 3 and d < today:
                d = date(year + 1, p[0], p[1])
        except ValueError:
            return None
    return d if today < d <= today + timedelta(days=limit) else None
