# How a seller video is built

## Why video, and why local

YouTube is among the most cited sources in Google's AI answers, and a video
embedded on the page it supports helps that page. For a local company the usual
creator advice inverts: the county and the city go in the title, the
description, the chapters and the spoken lines, on purpose, because the viewer
typed them.

## The long video: 6 to 12 minutes

One topic, one place, one ask. The outline the engine writes:

1. **Hook** (the first few seconds): the question the viewer searched, said
   plainly.
2. **Promise**, with a soft mention of how to reach you near the start.
3. **The steps:** about half the video. Each step gets a short drawn card and
   plays its second line over real b-roll so a talking stretch keeps moving.
4. **The local specifics:** where the court sits, which office handles what,
   the local timeline. Every figure has a named source and is filled in by a
   person before filming.
5. **Objections:** the questions sellers ask before they call (is this a scam,
   will you lowball me, do I pay anything, will the neighbors know).
6. **One ask** at the close: call or text, or the link in the description.

Lines are anchors the speaker riffs from; only figures are said exactly.

## The run of show

Two tables. The first lists every line, whether it is on camera or on screen,
and what the viewer sees (you, a step card, a real page, footage). The second
lists every asset those lines call for, who makes it, its file name and its
privacy note. Screens are captured at double size and dated before filming.

## Shooting

- One camera, medium framing, a plain shirt, one light behind you, the
  background a stop darker than your face.
- Speech peaking between -12 and -6 dB; 30 seconds of room tone at the end.
- Say a line again if you stumble. Two extra takes of the opening line: it is
  also the first second of a Short.

## Packaging

- **Titles:** three drafts that lead with the topic and name the place; the
  owner picks one and keeps two as alternates. About 60 characters show in
  search; 100 is the limit. No clickbait.
- **Description:** the tracked offer link first (UTM tags credit leads to the
  video), then three to five plain sentences naming the place and the topic,
  then chapters.
- **Chapters:** the first at 0:00, at least three, each ten seconds or more
  after the one before.
- **Tags:** 10 to 15.
- **Thumbnail:** three words at most that never repeat the title, a real photo
  of the owner (never a generated face), one clear object that names the topic
  (a house key, a court folder), 1280 by 720 under 2 MB, no arrows or red
  circles, house numbers and documents blurred.

`content_engine.py metadata` writes and checks all of this from the finished
video's captions.

## Shorts

- 25 to 60 seconds of the long video that stand on their own: a hook in the
  first sentence, the meat, and a real payoff (a rule, a number, a verdict, an
  action). A window that starts on "and", "but" or "so that" leans on what came
  before and scores low.
- A hook card of 6 to 12 words in one of five shapes: a direct question, a
  how-to with an outcome, a conditional claim, a numeric breakdown, step by
  step.
- Captions on, cut from the kept words, a few words a card.
- Post copy from the clip's own words: every number in it is one the clip says.
- One a day at most; never two near duplicates in a row.

`content_engine.py cuts` finds the windows, drafts the hook cards and writes an
SRT per clip. Filler words are suggestions; "like" and "actually" are often
real words.

## Privacy and trust

- Blur house numbers, street signs, mailboxes, license plates, documents
  (court filings, notices, payoff letters), family photos and neighbors.
- A seller on camera needs written consent covering face, voice and first
  name; never a last name, address or price without written agreement.
- Real over drawn: real places and real screens, a drawn card only where
  nothing real exists. No generated faces, no cloned voices, no stock houses.

## Hard topics

Probate, inherited houses, liens, divorce and foreclosure carry grief and fear.
Educate, never pressure. Speak about the situation in neutral words and never
say it is the viewer's own. Explain how a foreclosure works and the options
before a sale date; never offer to stop or delay one. The engine adds a care
note to every plan on these topics.
