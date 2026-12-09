"""Cut plans from a transcript: where the Shorts are in a long video, captions re-timed for a clip, and the
filler words an editor would cut.

Portable: standard library only, no SiftStack imports (the community skills carry this file).

The house rules it follows (video-standards and the organic-clips lane):
- A Short is 25 to 60 seconds of source that stands on its own: a hook in the first sentence, the meat,
  and a real payoff (a rule, a number, a verdict or an action). A window that starts on "and", "but" or
  "so that" leans on what came before and scores low.
- Hook cards are 6 to 12 words in one of five shapes: a direct question, a how-to with an outcome, a
  conditional claim, a numeric breakdown, step by step.
- Captions are cut from the kept words; split-screen ads use two-word cards, organic clips use short
  phrases. Every SRT is checked for negative, empty or out-of-order stamps before anyone sees it.
- This module only plans. Cutting the video is a person's (or the render worker's) job, from the plan.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

TS = re.compile(r"(\d+):(\d{2}):(\d{2})[.,](\d{3})|(\d{2}):(\d{2})[.,](\d{3})")
INLINE_TAG = re.compile(r"<[^>]+>")
FILLERS = {"um", "uh", "uhm", "erm", "ah", "hmm", "mm", "like", "basically", "literally", "actually"}
FILLER_PHRASES = ("you know", "i mean", "kind of", "sort of")
HOOK = re.compile(r"(\?|^(here'?s|this is|the (truth|reason|biggest|number one)|most people|if you|never|don'?t|stop|"
                  r"why|how|what|when|do you)\b|\b(mistake|secret|nobody|everyone|in \d+ (days|steps|minutes))\b)", re.I)
PAYOFF = re.compile(r"\b(so the (answer|rule|point)|that'?s why|which means|the rule is|bottom line|here'?s what to do|"
                    r"step (one|two|three|\d)|\d[\d,]*\s*(days|percent|%|dollars|months|weeks)|\$\d)", re.I)
LEANS_BACK = re.compile(r"^(and|but|so that|because|which|that|it|this one|they|he|she)\b", re.I)


@dataclass
class Cue:
    start: float
    end: float
    text: str


def _seconds(m: re.Match) -> float:
    if m.group(1) is not None:
        h, mi, s, ms = int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4))
    else:
        h, mi, s, ms = 0, int(m.group(5)), int(m.group(6)), int(m.group(7))
    return h * 3600 + mi * 60 + s + ms / 1000.0


def parse(text: str) -> list[Cue]:
    """SRT or WebVTT, including YouTube's rolling auto captions (each line repeated as the next one
    scrolls in), into clean, non-overlapping cues."""
    cues: list[Cue] = []
    blocks = re.split(r"\r?\n\r?\n+", (text or "").strip())
    for b in blocks:
        lines = [ln for ln in b.splitlines() if ln.strip()]
        stamp = next((i for i, ln in enumerate(lines) if "-->" in ln), None)
        if stamp is None:
            continue
        times = TS.findall(lines[stamp])
        ms = list(TS.finditer(lines[stamp]))
        if len(ms) < 2:
            continue
        body = " ".join(INLINE_TAG.sub("", ln) for ln in lines[stamp + 1:]).strip()
        body = re.sub(r"\s+", " ", body)
        if body:
            cues.append(Cue(_seconds(ms[0]), _seconds(ms[1]), body))
        del times
    # YouTube auto captions repeat the previous line at the start of the next cue: keep the new words only.
    clean: list[Cue] = []
    last_full = ""                       # the previous cue's text as written, before any trimming
    for c in cues:
        full = c.text
        if clean and last_full:
            if full == last_full:
                clean[-1].end = max(clean[-1].end, c.end)
                continue
            if full.startswith(last_full):
                rest = full[len(last_full):].strip()
                c = Cue(max(c.start, clean[-1].end), c.end, rest)
        last_full = full
        clean.append(c)
    return clean


def words(cues: list[Cue]) -> list[tuple[float, float, str]]:
    """Word timings, spread evenly across each cue (good enough to plan cuts; forced alignment does the
    frame-exact work later)."""
    out = []
    for c in cues:
        toks = c.text.split()
        if not toks:
            continue
        step = max(0.01, (c.end - c.start) / len(toks))
        for i, t in enumerate(toks):
            out.append((round(c.start + i * step, 3), round(c.start + (i + 1) * step, 3), t))
    return out


def sentences(cues: list[Cue]) -> list[Cue]:
    """Cues regrouped into sentences (a run of words ending in . ? or !)."""
    out, buf, start = [], [], None
    for s, e, w in words(cues):
        if start is None:
            start = s
        buf.append(w)
        if re.search(r"[.?!]$", w):
            out.append(Cue(start, e, " ".join(buf)))
            buf, start = [], None
    if buf:
        out.append(Cue(start or 0.0, words(cues)[-1][1] if cues else 0.0, " ".join(buf)))
    return out


def _score(window: list[Cue], places: list[str]) -> tuple[float, list[str]]:
    first = window[0].text
    body = " ".join(c.text for c in window)
    why = []
    score = 0.0
    if HOOK.search(first):
        score += 3
        why.append("opens on a hook")
    if PAYOFF.search(body):
        score += 3
        why.append("lands a payoff")
    if LEANS_BACK.search(first):
        score -= 3
        why.append("starts leaning on what came before")
    dur = window[-1].end - window[0].start
    wps = len(body.split()) / dur if dur else 0
    if 2.2 <= wps <= 3.6:
        score += 1
        why.append("good pace")
    if places and any(re.search(r"\b%s\b" % re.escape(p.lower()), body.lower()) for p in places):
        score += 1
        why.append("names the place")
    if re.search(r"\b(call|text|reach) (us|me)\b", body, re.I):
        score += 0.5
    return score, why


def candidates(cues: list[Cue], places: list[str] | None = None, min_s: float = 25, max_s: float = 60,
               top: int = 8) -> list[dict]:
    """The best self-contained Short windows, each with in and out times, the opening line, a hook card
    draft and the reasons it scored. Windows never overlap."""
    sents = sentences(cues)
    found = []
    for i in range(len(sents)):
        for j in range(i, len(sents)):
            dur = sents[j].end - sents[i].start
            if dur > max_s:
                break
            if dur >= min_s:
                sc, why = _score(sents[i:j + 1], places or [])
                found.append({"start": round(sents[i].start, 2), "end": round(sents[j].end, 2), "seconds": round(dur, 1),
                              "score": sc, "why": why, "opening": sents[i].text[:160],
                              "hook_card": hook_card(sents[i].text, " ".join(s.text for s in sents[i:j + 1]))})
    found.sort(key=lambda d: (-d["score"], d["seconds"]))
    picked: list[dict] = []
    for f in found:
        if all(f["end"] <= p["start"] or f["start"] >= p["end"] for p in picked):
            picked.append(f)
        if len(picked) >= top:
            break
    return sorted(picked, key=lambda d: d["start"])


def hook_card(opening: str, body: str = "") -> str:
    """A 6 to 12 word card in one of the five shapes, drafted from the clip's own words."""
    o = re.sub(r"\s+", " ", opening).strip().rstrip(".!")
    w = o.split()
    if o.endswith("?") and 6 <= len(w) <= 12:
        return o
    nums = re.search(r"\b(\d+)\s+(steps|ways|reasons|mistakes|things|days)\b", body, re.I)
    if nums:
        return "%s %s to know before you sell" % (nums.group(1), nums.group(2).lower())
    card = " ".join(w[:12])
    if len(card.split()) < 6:
        card = (card + " and what to do about it").strip()
    return card[:1].upper() + card[1:]


def filler_cuts(cues: list[Cue]) -> list[dict]:
    """Filler words and phrases with their times: suggestions for the editor, never automatic cuts
    ('like' and 'actually' are often real words)."""
    ws = words(cues)
    out = []
    for i, (s, e, w) in enumerate(ws):
        bare = re.sub(r"[^a-z']", "", w.lower())
        if bare in FILLERS:
            out.append({"start": s, "end": e, "word": bare, "certain": bare in ("um", "uh", "uhm", "erm", "ah", "hmm", "mm")})
        if i + 1 < len(ws):
            pair = "%s %s" % (bare, re.sub(r"[^a-z']", "", ws[i + 1][2].lower()))
            if pair in FILLER_PHRASES:
                out.append({"start": s, "end": ws[i + 1][1], "word": pair, "certain": False})
    return out


def _stamp(t: float) -> str:
    t = max(0.0, t)
    h, rem = divmod(int(round(t * 1000)), 3600000)
    m, rem = divmod(rem, 60000)
    s, ms = divmod(rem, 1000)
    return "%02d:%02d:%02d,%03d" % (h, m, s, ms)


def srt(cues: list[Cue], start: float = 0.0, end: float | None = None, per_card: int = 2) -> str:
    """Captions for a clip from start to end, re-timed to the clip, per_card words a card (2 for
    split-screen ads, 4 to 6 for organic clips)."""
    ws = [x for x in words(cues) if x[0] >= start - 0.01 and (end is None or x[1] <= end + 0.01)]
    lines, n = [], 0
    for k in range(0, len(ws), max(1, per_card)):
        chunk = ws[k:k + per_card]
        n += 1
        text = " ".join(w for _, _, w in chunk)
        lines.append("%d\n%s --> %s\n%s\n" % (n, _stamp(chunk[0][0] - start), _stamp(chunk[-1][1] - start), text))
    return "\n".join(lines)


def check_srt(text: str) -> list[str]:
    """Negative, empty or out-of-order stamps, and cues with no words."""
    out, last_end = [], -1.0
    for i, c in enumerate(parse(text) if "-->" in (text or "") else [], start=1):
        if c.start < 0 or c.end <= c.start:
            out.append("cue %d has an empty or backward time span" % i)
        if c.start + 0.001 < last_end:
            out.append("cue %d starts before cue %d ends" % (i, i - 1))
        if not c.text.strip():
            out.append("cue %d has no words" % i)
        last_end = c.end
    return out
