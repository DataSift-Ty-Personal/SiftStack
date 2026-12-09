"""Copy rules every inbound draft passes before a person sees it, whatever the channel.

Portable: standard library only, no SiftStack imports (the community skills carry this file).

The rules here are the ones that hold everywhere: no em or en dash (the house rule for every word that
ships), none of the machine-written tells the texting agent already refuses, no emoji, no shouting.
Channel rules (an ad headline's 30 characters, a Google Business Profile post that may not carry a
phone number, Meta's personal attributes policy) live in compliance.py, which builds on this file.
"""
from __future__ import annotations

import re
import unicodedata

EM_DASH = chr(0x2014)
EN_DASH = chr(0x2013)
DASHES = (EM_DASH, EN_DASH, chr(0x2012), chr(0x2015))   # em, en, figure dash, horizontal bar

# Machine-written tells. The first group is the texting agent's list (src/sms_agent/respond.py), so a
# post, an ad and a text read like the same people wrote them; the second is the marketing filler the house
# design rules ban outright (Elevate, Seamless, Unleash and friends).
AI_TELLS = re.compile(
    r"\b(opportunity|solution|reach out|circle back|touch base|no obligation|"
    r"absolutely|certainly|leverage|utilize|elevate|seamless|unleash|delve|"
    r"streamline|robust|empower|tailored|curated|comprehensive|myriad|holistic|"
    r"synerg\w+|additionally|furthermore|moreover|nevertheless|"
    r"feel free to|do ?n[o']?t hesitate|at your earliest convenience|"
    r"game[- ]changer|revolutioni[sz]\w*|cutting[- ]edge|world[- ]class|best[- ]in[- ]class|"
    r"look no further|in today's (fast[- ]paced )?(world|market)|navigat(e|ing) the complexities|"
    r"rest assured|peace of mind is just|we've got you covered|hassle[- ]free experience)\b",
    re.I,
)
FORM_LETTER = re.compile(r"\bI hope this (message|email|note) finds you well\b", re.I)
EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿⭐⭕⌚-⏿]")
SHOUT_WORD = re.compile(r"\b[A-Z]{4,}\b")
REPEAT_PUNCT = re.compile(r"([!?.])\1+")

PHONE = re.compile(r"(?<!\d)(\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}(?!\d)")
URL = re.compile(r"(https?://\S+)|(www\.\S+)|(\b[\w-]+\.(com|net|org|io|co|us|info|biz|homes|realty)\b)", re.I)
EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.]+\b")
ZIP5 = re.compile(r"\b\d{5}(-\d{4})?\b")

# Words a shout check should never flag: acronyms people actually write in capitals, and the carrier
# keywords a consent line must print in capitals ("Reply STOP to opt out, HELP for help").
CAPS_OK = {"STOP", "HELP", "HOA", "LLC", "FAQ", "USA", "TCPA", "HVAC", "ASAP", "CASH", "FSBO", "REIA", "IRS", "MLS",
           "ADU", "FHA", "USDA", "NAR", "BBB", "GBP", "SEO", "PPC", "ROI", "CPL", "CPA", "AI"}


def has_dash(text: str) -> bool:
    return any(d in (text or "") for d in DASHES)


def strip_dashes(text: str) -> str:
    """Replace every em or en dash the way a careful writer would: a dash between words becomes a
    comma, a dash between numbers a plain hyphen (4-6 deals, $149-$250)."""
    s = text or ""
    for d in DASHES:
        s = re.sub(r"(\d)\s*%s\s*(\d)" % re.escape(d), r"\1-\2", s)
        s = re.sub(r"\s*%s\s*" % re.escape(d), ", ", s)
    s = re.sub(r",\s*,", ",", s)
    return re.sub(r"\s+,", ",", s)


def length(text: str) -> int:
    """Characters as the ad platforms count them: Google counts a wide (East Asian full-width)
    character as two; everything else is one."""
    n = 0
    for ch in text or "":
        n += 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
    return n


def tells(text: str) -> list[str]:
    """The machine-written phrases in a draft, as found."""
    t = text or ""
    found = [m.group(0) for m in AI_TELLS.finditer(t)]
    if FORM_LETTER.search(t):
        found.append(FORM_LETTER.search(t).group(0))
    return found


def shouting(text: str) -> list[str]:
    words = [w for w in SHOUT_WORD.findall(text or "") if w not in CAPS_OK]
    rep = [m.group(0) for m in REPEAT_PUNCT.finditer(text or "")]
    return words + rep


def common_problems(text: str) -> list[str]:
    """What is wrong with a draft whatever its channel, as plain sentences. Empty means it may go on
    to the channel's own checks."""
    out: list[str] = []
    if has_dash(text):
        out.append("it uses an em or en dash (use a comma, colon, period or parentheses)")
    t = tells(text)
    if t:
        out.append("it reads machine-written (%s)" % ", ".join(sorted(set(x.lower() for x in t))[:5]))
    if EMOJI.search(text or ""):
        out.append("it carries emoji")
    s = shouting(text)
    if s:
        out.append("it shouts (%s)" % ", ".join(s[:4]))
    return out


def sentence_case(text: str) -> str:
    """First letter up, the rest as written: titles and headings stay in sentence case."""
    t = (text or "").strip()
    return t[:1].upper() + t[1:] if t else t


def clean(text: str) -> str:
    """The free cleanup every draft gets before its checks: dashes out, spaces tidied."""
    s = strip_dashes(text or "")
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r" +([,.!?;:])", r"\1", s)
    return s.strip()
