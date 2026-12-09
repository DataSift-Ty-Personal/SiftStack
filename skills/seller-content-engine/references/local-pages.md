# Local pages without doorways

## The rule

Google's spam policies demote pages made to rank for one place each when they
are near copies with the place swapped, and they treat mass-produced pages
that add nothing as scaled content abuse. A set of city pages built from one
template can pull the whole site down. A page has to earn its place.

## The test every page passes

1. **Removal test.** Delete the place name. If the page still reads the same,
   it is a doorway.
2. **Similarity test.** Compared with every other page on the site (place
   names and numbers masked out), it must not share more than about half its
   five-word runs with any of them.
3. **Local facts.** Five or more facts about that place from primary sources
   that the other pages do not have: the court and where it sits, the codes
   office, the tax collector and its schedule, the housing stock, purchases you
   made there (told with consent).
4. **Something only you have.** Photos of houses you bought there, an owner
   video, a real seller's words (first name only).
5. **A next step,** and links up to the county page and across to the
   situation pages.

`content_engine.py page` drafts the page and refuses it when it reads as an
existing page with the place swapped, saying which page and how many more words
of real local facts it needs. `--existing` takes a folder of your site's pages.

## What to build first

- One "sell your house for cash" service page.
- A page per situation you buy in, written to the person ("if you've inherited
  a house in Blount County"), process first and the offer second, with
  alternatives included. Never "motivated seller", "distressed owner" or
  similar investor words.
- A hub page per county with the real process: where probate is filed, how the
  tax sale and redemption work, how code enforcement works. Every legal
  statement links to its primary source with a "last checked" date, and is
  checked again every six months.
- City pages only where search data shows demand and you have something true
  and local to say. Two new location pages a month at most.

## Writing the hard pages

- **Inherited houses and probate:** who signs (the personal representative or
  the heirs), working with the estate's attorney, the creditor period.
- **Divorce:** neutral; every owner signs; both attorneys are involved.
- **Foreclosure:** information first: the timeline, selling before the sale
  date, and free housing counselors. Never "we stop foreclosures". State
  foreclosure-rescue laws regulate anyone offering to stop or delay one.
- **Back taxes:** explain redemption. Never offer to buy a right to redeem
  without a lawyer.
- **Tenants and code violations:** how a sale works with tenants in place, and
  how to sell with open violations.

## The fact slots

Drafts carry slots such as "[local fact: the county offices a seller deals
with; source: the Register of Deeds and trustee web pages]". A person fills
each from the named source before the page goes live; a slot never ships.
Notes you pass with `--note` must be facts you can source; a note that breaks a
copy rule is left out and the reason printed.

## AI-written pages

Draft however you like, but a named, real person checks every fact, edits and
signs the page. Google treats invented authors, headshots and credentials as
deceptive.

## Structured data on a page

Each draft carries a `Service` node for the page, a `FAQPage` node for its
questions and a breadcrumb trail. FAQ rich results now show only for a few
authoritative sites, but the markup still states the answers plainly for search
engines and AI answers that read it.
