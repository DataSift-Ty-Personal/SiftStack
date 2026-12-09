"""A house whose owner died, or may have.

The rule (2026-12-03): the team does not knock these. The one exception is a visit to the decision maker's own
house, and only while the foreclosure house is empty. Then the stop on the list is the decision maker's house, and
the visit is saved on the foreclosure house's record.

    DEAD, OR MAY BE   the safety gate's own signs (the owner flag, a deceased tag, the Owner Deceased field read now,
                      the Obituary list), any tag or list that speaks of a death or a probate, a Decedent Name that is
                      the owner, and the research note on the message board: an owner status of Deceased, or one nobody
                      could settle while a source says the owner died. "Unknown" alone is no sign: it only says nobody
                      could prove the owner is alive.
    A VISIT           only when the death is settled, the house is empty (what the team last saw there, else DataSift's
                      vacant mark), and the research on this box verified a living person who signs and where that
                      person lives. Never the owner of record, never whoever died, never the empty house, a box or
                      another state, never a house of theirs that is held for any reason of its own, never a door
                      where somebody told us to stop.

When any of it is in doubt, nobody is sent.
"""
from __future__ import annotations

import difflib
import logging
import re

from ..autopilot import gate, ledger, stages
from . import settings as st_mod
from . import words

log = logging.getLogger(__name__)

NOT_EMPTY = "the owner died or may have, and the house is not known to be empty"
UNSETTLED = "the owner may have died, and research has not settled it"
NO_HOME = "the owner died, and research has not verified a decision maker and where they live"
TOO_FAR = "the owner died, and the decision maker's house is too far or not on the map"
HELD = "the owner died, and the decision maker's own house is held (%s)"
TOLD = "they told us to stop at that door"
NOTE_DEAD, NOTE_MAYBE = "research says the owner died", "research says the owner may have died"
DECEDENT = "Decedent Name"
OPEN_TAGS = {"verify deceased", "death reported"}        # a death somebody still has to settle
SWAPPED = "ownerswap_done"                               # autopilot/ownerswap.DONE_FACT: the owner of record is the decision maker now
SAME_MILES = 0.5                                         # the same house number this close is the same house, however its street is spelled
REL_CHARS = 40

_MARK = re.compile(r"obituar|deceas|\bdecd\b|\bdeath\b|\bdied\b|\bdead\b|\bpassed\b|probate|\bheirs?\b", re.I)
_CLEARED = re.compile(r"\b(?:not|no|non|never|cleared|false|none)\b", re.I)
_STATUS = re.compile(r"^Owner status:[ \t]*([A-Za-z]+)\b[.:]?[ \t]*(.*)$", re.M)
_CLAUSE = re.compile(r"(?<=[.!?;])\s+|,?\s*\b(?:but|however|although|though|while|yet)\b,?\s+", re.I)
_DIED = re.compile(r"\b(?:deceased|dead|died|passed away|death flag)\b", re.I)
_SAYS = re.compile(r"\b(?:flag\w*|label\w*|list(?:s|ed)?|mark(?:s|ed)?|show(?:s|ed)?|reports?|reported|records?|says?|said|states?|indicates?|"
                   r"sites?|vendors?|compan(?:y|ies)|sources?|skip trace|smartskip)\b", re.I)
_MAY = re.compile(r"\bmay or may not be (?:alive|living)\b|\b(?:may|might|could) (?:have (?:died|passed)|be (?:dead|deceased))\b|\bpresumed dead\b", re.I)
_OWNER_DIED = re.compile(r"\b(?:the )?owner\b(?: \w+){0,3} (?:died|dead|deceased|passed away)\b|\bowner and (?:his|her|their) \w+(?: \w+)? (?:died|dead|deceased)\b|"
                         r"\bobituar\w*\b[^.;]{0,30}\bmatch(?:es|ing|ed)?\b[^.;]{0,30}\bowner|\bobituar\w*\b[^.;]{0,90}\b(?:(?:could|can) ?not|can't|not) be(?:en)? ruled out\b", re.I)
_NO = re.compile(r"\b(?:no|not|none|neither|nobody|never|nor|false|negative|without|non)\b|n't\b", re.I)
_OTHER = re.compile(r"\b(?:husband|wife|spouse|widow(?:er)?|brother|sister|sibling|mother|father|parent|son|daughter|uncle|aunt|cousin|nephew|niece|"
                    r"relative|neighbor|neighbour|co-?owner|prior owner|previous owner|phone|number|line|mobile|landline|dead end)s?\b", re.I)
_BOX = re.compile(r"\bP\.?\s*O\.?\s*(?:BOX|DRAWER)\b|^\s*BOX\b|\bPMB\b|\bC\s*/\s*O\b|\bATTN\b|\bMAIL\s*BOX\b|%", re.I)
_NOISE = {"estate", "of", "the", "deceased", "decd", "dec", "late", "aka", "fka", "nka", "et", "al", "mr", "mrs", "ms", "dr", "miss", "jr", "sr", "ii", "iii", "iv",
          "and", "or", "heirs", "unknown"}


# ---------------------------------------------------------------------- did the owner die
def judge(ctx, rec: dict, row: dict | None) -> tuple[str, str]:
    """(why nobody may visit, the sign that the owner died): the gate's answer, with a death set to one side."""
    _read_now(ctx, rec)
    dead, research = "", False
    for code, detail in ctx.verdict(rec, "task", row=row, allow={"exhausted"}).reasons:
        if code == "deceased":
            dead = detail or "marked deceased"
        elif code == "in_research" and not detail:
            research = True                              # the Deep Prospecting status, which a dead owner's house is often in
        else:
            return gate.words(code, detail), dead
    dead = dead or marked(rec)
    if research and not dead:
        return gate.words("in_research"), ""
    return "", dead


def _read_now(ctx, rec: dict) -> None:
    """The gate keeps a record's fields for a week. An Owner Deceased set since then must count today, so they are
    read again here, and a read that fails is raised, never taken for a blank."""
    cfg = getattr(ctx.policy, "gate", None) or gate.GateConfig()
    if cfg.read_fields and ctx.stage.get("read_fields", True):
        ledger.set_fact(rec["uuid"], "custom_fields", ctx.crm.custom_fields(rec["uuid"]))


def marked(rec: dict) -> str:
    """The first tag or list that speaks of a death, or ''. Read by their words, because DataSift's own lists and an
    account's own tags say it in many ways (Pre-Probate/Deceased, Obituary 30+ Days, Estate and Heirs)."""
    for what in ("tags", "lists"):
        for title in sorted(gate._titles(rec.get(what))):
            # "Obituary, No Probate" is an obituary; "Not Deceased" and "Probate Cleared" are nothing.
            if any(_MARK.search(x) and not _CLEARED.search(x) for x in re.split(r"[,;:/]| - ", title)):
                return "%s %s" % (what[:-1], title)
    return ""


def settled(rec: dict, dead: str) -> bool:
    """Is it known that the owner died, or does a person or the research still have to find out?"""
    return bool(dead) and dead != NOTE_MAYBE and not {t.strip().lower() for t in gate._titles(rec.get("tags"))} & OPEN_TAGS


def newest_note(notes: list[dict]) -> tuple[str, str]:
    """(the day, the words) of the newest research note on the board, or ('', '')."""
    rows = sorted(notes or [], key=lambda m: str(m.get("created") or ""), reverse=True)
    return next(((str(m.get("created") or ""), str(m["message"]).strip()) for m in rows
                 if str(m.get("message") or "").lstrip().startswith("[Deep prospecting")), ("", ""))


def note_says(notes: list[dict]) -> str:
    """What the newest research note says about the owner's death, or ''. Words about somebody else never count, and an
    owner the note calls living is living."""
    text = newest_note(notes)[1]
    if not text:
        return ""
    m = _STATUS.search(text)
    status = m.group(1).lower() if m else ""
    if status == "deceased":
        return NOTE_DEAD
    if status == "living":
        return ""
    for part in _CLAUSE.split(" ".join(text.splitlines()[1:2] + ([m.group(2)] if m else []))):
        told = _OWNER_DIED.search(part)                  # "his daughter texted that the owner died": the daughter is not who died
        if told and ("ruled out" in told.group(0).lower() or not _denied(part, told)):
            return NOTE_MAYBE
        if not part or _OTHER.search(part):
            continue
        if _MAY.search(part):
            return NOTE_MAYBE
        # A status that is neither Living nor Unknown ("Mixed: Pat deceased, Kim living") says it outright.
        died = _DIED.search(part)
        if died and not _denied(part, died) and (_SAYS.search(part) or status not in ("", "unknown")):
            return NOTE_MAYBE
    return ""


def _denied(part: str, m) -> bool:
    """Is what was matched said NOT to be so? A no before it, or right after it ("deceased: FALSE"). "flags the owner
    deceased, no obituary found" is not a denial."""
    return bool(_NO.search(part[:m.end()]) or re.match(
        r"[\s:=]*(?:flags?\s+)?(?:(?:is|was|are|were|reads?|does|do|did)\s+)?[\s:=]*(?:false|no|not|none|negative)\b", part[m.end():], re.I))


def owner_is(rec: dict, died) -> bool:
    """Does the record's Decedent Name name its own owner? Read strictly: Don Alpha is Donna Alpha's husband."""
    return any(certain(owner_name(rec), x) for x in names(died))


# ---------------------------------------------------------------------- one person or two
def owner_name(rec: dict) -> str:
    ow = (rec or {}).get("owner") or {}
    return " ".join(str(ow.get(k) or "").strip() for k in ("first_name", "last_name")).strip()


def names(text) -> list[str]:
    """The people in a name field: "Pat Alpha and Lee Alpha" is two. A county's "Alpha, Pat" is one."""
    return [x.strip() for x in re.split(r";|/|&|\band\b|\baka\b", str(text or "")) if x.strip()]


def _parts(name: str) -> list[str]:
    toks = re.findall(r"[a-z]+", str(name or "").lower().replace("'", ""))
    return [t for t in toks if t not in _NOISE]


def _alike(x: str, y: str) -> bool:
    from ..autopilot.phonecleanup import NICKNAMES
    if x == y or any(x in g and y in g for g in NICKNAMES):
        return True
    if len(x) == 1 or len(y) == 1:
        return x[0] == y[0]                              # an initial
    if min(len(x), len(y)) >= 3 and (x.startswith(y) or y.startswith(x)):
        return True                                      # Kim and Kimberly
    one_letter = len(x) == len(y) and sum(p != q for p, q in zip(x, y)) == 1      # Kym and Kim
    return x[0] == y[0] and (one_letter or difflib.SequenceMatcher(None, x, y).ratio() >= 0.7)


def certain(a: str, b: str) -> bool:
    """Surely one person: the same last name and the same first name or its nickname, in either order ("Alpha, Maria J")."""
    from ..autopilot.phonecleanup import NICKNAMES
    pa, pb = ([x for x in _parts(n) if len(x) > 1] for n in (a, b))
    if len(pa) < 2 or len(pb) < 2:
        return False
    firsts = lambda x, y: x == y or any(x in g and y in g for g in NICKNAMES)  # noqa: E731
    return pa[-1] == pb[-1] and firsts(pa[0], pb[0]) or pa[-1] == pb[0] and firsts(pa[0], pb[1 if len(pb) > 2 else -1]) or \
        pa[0] == pb[-1] and firsts(pa[1 if len(pa) > 2 else -1], pb[0])


def one_person(a: str, b: str) -> bool:
    """Could these be one person? Read generously, in any order ("Beta, Kim", "Estate of Kim Beta", Bill and William):
    when in doubt they are, and nobody is sent to the house of someone who died."""
    pa, pb = _parts(a), _parts(b)
    if not pa or not pb:
        return False
    both = [x for x in pa if x in pb and len(x) > 1]
    if len(both) >= 2:
        return True
    ra, rb = [x for x in pa if x not in both], [x for x in pb if x not in both]
    if not both:                                         # no name in common: only when both are a letter off ("Kym Betta")
        return len(ra) > 1 and len(rb) > 1 and _alike(ra[0], rb[0]) and _alike(ra[-1], rb[-1])
    return not ra or not rb or any(_alike(x, y) for x in ra for y in rb)


# ---------------------------------------------------------------------- is the house empty
def empty(rec: dict, seen: str) -> bool:
    """`seen` is what the team's own newest knock there found: "empty", "lived in" or ''."""
    if seen:
        return seen == "empty"
    v = ((rec or {}).get("address") or {}).get("vacant")
    return v is True or str(v).strip().lower() in ("true", "yes")


# ---------------------------------------------------------------------- whose house instead
def research_of(record_uuid: str, note_day: str = "") -> dict | None:
    """The finished research on this box, or None: there is none, it kept no list of who it verified, its file will not
    read, or it is older than the newest research note (a later run found something else)."""
    from ..autopilot import heirlane
    try:
        found = heirlane.load_research(record_uuid)
    except Exception as exc:  # noqa: BLE001  (it costs this one house its visit, never the day's list)
        log.warning("door knock: the research on one house could not be read (%s)", str(exc)[:160])
        return None
    if not found or not isinstance(found.get("verified"), list):
        return None
    ours, theirs = stages._as_date(str(found.get("finished") or "")[:10]), stages._as_date(note_day[:10])
    return None if ours and theirs and (theirs - ours).days > 1 else found


def heirs(found: dict) -> list[dict]:
    """The people that research verified as living signers, in its own call order."""
    from ..autopilot import heirlane
    try:
        return [_whole({"name": h.name, "first": h.first, "rel": h.relationship, "street": h.street, "city": h.city, "st": h.state, "zip": h.zip})
                for h in heirlane.heirs_of(found)[0]]
    except Exception as exc:  # noqa: BLE001
        log.warning("door knock: the research on one house could not be read (%s)", str(exc)[:160])
        return []


def _whole(h: dict) -> dict:
    tidy = {k: " ".join(str(h.get(k) or "").split()) for k in ("name", "first", "rel", "street", "city", "st", "zip")}
    return dict(tidy, st=tidy["st"].upper(), zip=tidy["zip"][:5])


def _who(rec: dict, found: dict, died: str, text: str) -> list[dict]:
    """The verified people who are neither whoever died nor the owner of record. The owner of record counts only when
    this box put that person there itself, as the decision maker (the owner swap). Nobody the newest research note says
    died counts at all."""
    swapped = bool(ledger.fact(rec["uuid"], SWAPPED))
    out = []
    for h in heirs(found):
        dead = any(one_person(h["name"], x) for x in names(died)) or _note_buries(text, h["name"])
        if not dead and (swapped or not one_person(h["name"], owner_name(rec))):
            out.append(h)
    return out


def _note_buries(text: str, name: str) -> bool:
    """Does the note say this person died? By what is said of the NAME: in "Pat Alpha died and his daughter Kim Beta
    decides" it is not Kim who died."""
    parts = [re.escape(x) for x in _parts(name) if len(x) > 1]
    if len(parts) < 2:
        return False
    full = r"\b%s\b(?:\s+[\w.]+){0,2}?\s+%s\b" % (parts[0], parts[-1])
    aside = r"(?:,(?![^,.;]*\b(?:of|who|whose|for)\b)[^,.;]{0,40},)?"
    gone = r"\s+(?:(?:has|had|also|is|was|later|now|since|sadly|already|recently|reportedly)\s+)*(?:died|dead|deceased|passed)\b"
    said = (full + aside + gone, full + r"(?:'s|s')\s+(?:death|obituary)\b", r"\b(?:the\s+late|late|deceased)\s+" + full,
            full + r"[^.;]*\.\s+(?:She|He|They)" + gone, r"\b%s\b,[^,.;]{0,40}," % parts[0] + gone, r"\b%s" % parts[0] + gone)
    return any(re.search(x, text, re.I) for x in said)


def _usable(h: dict, stop: dict) -> bool:
    """A whole street address a person can drive to, in the same state, that is not the empty house itself."""
    num, dirs, name, _ = words._addr(h)
    if not (num and name and _searches(h["street"]) and h["city"] and len(h["zip"]) == 5 and h["zip"].isdigit()) or _BOX.search(h["street"]):
        return False
    if h["st"] != str(stop.get("st") or "").strip().upper():
        return False
    n2, d2, name2, _ = words._addr(stop)
    if num != n2 or name != name2 or (dirs and d2 and dirs != d2):
        return True
    # The same number and street: another house only when the town and the zip are both another's.
    return h["city"].lower() != str(stop.get("city") or h["city"]).strip().lower() and h["zip"] != str(stop.get("zip") or h["zip"])[:5]


def _searches(street: str) -> list[str]:
    """The ways DataSift may hold this street's start: "45 North Testwood" is stored as "45 N Testwood"."""
    from .doors import _WIDE
    toks = re.findall(r"[A-Za-z0-9']+", street)
    if len(toks) < 2:
        return []
    short = dict(words._ABBR, **_WIDE)
    long = {v: k.title() for k, v in short.items()}
    up = toks[1].upper()
    starts = [toks[1], short.get(up, "").title(), long.get(up, "")] + ([toks[2]] if len(toks) > 2 and short.get(up, up) in words._DIRECTIONS else [])
    return ["%s %s" % (toks[0], w) for w in dict.fromkeys(x for x in starts if x)]


def _their_records(ctx, crm, h: dict) -> tuple[list[str], str]:
    """(the records in this account that are their own house, why one at that address is held). A hold on anything at
    their address is a hold on their door; only a record in their own name is theirs (they may rent)."""
    from . import doors
    here, rows = doors.door_of(dict(h, lat=None, lon=None)), {}
    for q in _searches(h["street"]):
        for offset in range(0, 500, 100):
            n, got = crm.search({"search": "address_prefix:%s" % q}, limit=100, offset=offset)
            rows.update({r["uuid"]: r for r in got or [] if r.get("uuid")})
            if len(got or []) < 100 or offset + 100 >= int(n or 0):
                break
    mine = []
    for u, row in rows.items():
        a = row.get("address") or {}
        there = doors.door_of({"street": a.get("street"), "city": a.get("city"), "zip": a.get("postal_code") or a.get("zip5")})
        near = not there["zip"] and not there["city"] or there["zip"] == here["zip"] or there["city"] == here["city"]
        if there["num"] != here["num"] or there["name"] != here["name"] or not near:
            continue
        rec = crm.record(u)
        if not (rec or {}).get("uuid"):
            return [], "it could not be read"
        held, dead = judge(ctx, rec, None)
        if held or dead:
            return [], held or dead
        if certain(owner_name(rec), h["name"]):
            mine.append(u)
    return mine, ""


def visit(ctx, crm, rec: dict, stop: dict, dead: str, notes: list[dict], s: dict) -> tuple[dict | None, str]:
    """(the stop at the decision maker's house, "") for a house whose owner died, or (None, why there is none)."""
    from . import doors, logbook
    if not empty(rec, stop.get("seen") or ""):
        return None, NOT_EMPTY
    day, text = newest_note(notes)
    found = research_of(rec["uuid"], day)
    said = _STATUS.search(text)
    # The research itself must have settled that the owner died: an obituary on file is often somebody else's.
    if not settled(rec, dead) or said and said.group(1).lower() != "deceased" or found and str(found.get("owner_status") or "").strip().lower() != "deceased":
        return None, UNSETTLED
    fu = crm.custom_field_uuid(DECEDENT)
    died = str((crm.field_values(rec["uuid"]).get(fu) if fu else "") or "")
    mail = (rec.get("owner") or {}).get("address") or {}
    gone = doors.door_of(dict(mail, zip=mail.get("postal_code"))) if empty({"address": mail}, "") else {}       # the dead owner's own house, empty too
    going = [h for h in (_who(rec, found, died, text) if found else []) if _usable(h, stop) and not doors.same_place(doors.door_of(h), gone)]
    if not going:
        return None, NO_HOME
    here, why, stopped = doors._place(dict(stop)), TOO_FAR, logbook.stopped_doors()
    for h in going:
        there = doors._place(dict(h, lat=None, lon=None))
        if None in (here.get("lat"), here.get("lon"), there.get("lat"), there.get("lon")):
            continue
        off = doors.sheet.miles((here["lat"], here["lon"]), (there["lat"], there["lon"]))
        if off > float(s["home_miles"]):
            continue
        if off <= SAME_MILES and words._addr(h)[0] == words._addr(stop)[0]:
            why = NO_HOME                                # the empty house again, its street spelled another way
            continue
        if any(doors.same_place(doors.door_of(there), d) for d in stopped):
            why = TOLD
            continue
        own, held = _their_records(ctx, crm, h)
        if held:
            why = HELD % held
            continue
        return _at(stop, there, died, own), ""
    return None, why


def _at(stop: dict, h: dict, died: str, own: list[str]) -> dict:
    """The same stop, at the decision maker's door. What is saved still goes on the foreclosure house's record."""
    from . import doors
    hide = list(stop.get("hide") or [])
    for name in [h["name"]] + names(died):
        pieces = [[w for w in re.findall(r"[A-Za-z][A-Za-z'\-]*", x) if w.lower().strip("'-") not in _NOISE] for x in name.split(",")]
        pieces = [x for x in pieces if x]                # "Pat Alpha, Deceased" is Pat Alpha; a county's "Alpha, Pat J" is too
        if len(pieces) > 1 and len(pieces[0]) == 1:
            hide.append([pieces[1][0], pieces[0][0]])
        elif pieces and len(pieces[0]) > 1:
            hide.append([pieces[0][0], pieces[0][-1]])
    rel = doors._cut(words.scrub(re.sub(r"[()]", " ", h["rel"]), hide), REL_CHARS)
    first = words.scrub(h["first"])
    return clean(dict(stop, street=words.scrub(h["street"]), city=words.scrub(h["city"]), st=h["st"], zip=h["zip"], lat=h["lat"], lon=h["lon"],
                      ask=first, who=("%s (%s)" % (first or "the decision maker", rel)) if rel else first, about=doors.where(stop), hide=hide, own=own, dm=h["name"]))


def clean(stop: dict) -> dict:
    """A visit's words with every name it hides taken out: the decision maker's last name came in after they were read."""
    hide = stop.get("hide") or []
    board = stop.get("board")
    return dict(stop, research=words.scrub(stop.get("research") or "", hide), last_said=words.scrub(stop.get("last_said") or "", hide),
                board=dict(board, text=words.scrub(board.get("text") or "", hide)) if board else board)


def menu(stop: dict) -> tuple:
    """The results a person can pick here: nobody logs the owner's death at the decision maker's own door."""
    return tuple(c for c in st_mod.MENU if not (stop.get("about") and st_mod.RESULTS[c].effect == "died"))
