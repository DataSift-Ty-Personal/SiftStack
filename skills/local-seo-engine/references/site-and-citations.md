# The website and the citations

The profile wins the map near the office. The website, the directories and
the lists that AI answers read win the rest of the service area.

## Site structure

- A home page that says what you do and where.
- One "sell your house for cash" service page, a page on how offers are worked
  out, an About page with real people, a FAQ, reviews and contact.
- A page per situation you buy in (an inherited house, a rental with tenants,
  a house that needs major repairs, code violations, relocation, a vacant
  house), written to the person and explained in neutral words.
- A hub page per county with real process content (where probate is filed, how
  the tax sale works, which office handles code enforcement), every legal fact
  linked to its primary source with a "last checked" date.
- City pages only where you have something true and local to say, and only
  where people search for them.

Link it like a hub and spokes: home to the service page, the county hubs and
the top situations; hubs to their city pages; situation pages back to the hubs
and the contact page.

## The doorway test

Google demotes pages made to rank for one place each when they are the same
page with the place swapped. Before any location page goes live:

1. **Removal test.** Delete the city name. If the page reads the same, do not
   publish it.
2. **Similarity test.** If more than about half of it matches a sibling page,
   do not publish it.
3. **Local facts.** At least five facts about that place from primary sources:
   the court and where it sits, the codes office, the tax schedule, the housing
   stock, recent purchases told with consent.
4. **Something only you have.** Photos of houses you bought there, an owner
   video, a real seller's words (first name only).
5. **A next step** and links up to the county hub and across to the situation
   pages.

`local_seo.py pages` runs the similarity and local fact checks on a set of
pages. The audit runs it on any crawled page whose URL names a place you serve.

## Pages written with AI

Draft them however you like, but a real person checks every fact, edits, and
signs the page. Google treats invented authors, headshots and credentials as
deceptive.

## Structured data, NAP, click-to-call

- Use `LocalBusiness` with `areaServed` for your counties and cities (no
  subtype fits a cash buyer; `RealEstateAgent` means an agent). A hidden-address
  business publishes its city, state and ZIP at most, never the street.
- Never mark up your own testimonials with ratings: Google does not show
  self-serving stars and treats markup the page does not show as spam.
- Every URL in markup absolute; the phone in international form.
- NAP: one exact name, address (or service area) and main phone in the footer,
  on the profile and on every directory.
- Click-to-call links in the header and a call bar on mobile. When call
  tracking swaps the number by script, the page's HTML still carries the real
  number.

`local_seo.py schema` builds the node; `--check` validates a live page.

## Forms and consent

Short forms: the property address first (with autocomplete), then name, phone
and email. Consent to autodialed or prerecorded calls and marketing texts is
its own unchecked, optional checkbox beside the phone field, naming your
business and saying consent is not a condition of any sale. Counsel approves
the wording.

## Speed

Pass Core Web Vitals at the 75th percentile: largest contentful paint 2.5
seconds or less, interaction to next paint 200 ms or less, layout shift 0.1 or
less. Home buyer sites usually fail on chat widgets, tracking scripts, sliders
and video heroes: defer scripts, lazy-load media, size images, keep the hero
still.

## Citations

Directory listings carry less map weight than they used to, but AI assistants
quote them directly.

- **Claim first:** Bing Places (Bing and several AI assistants read it), Apple
  Business (Apple Maps and Siri), Facebook, Yelp, the BBB, Nextdoor, LinkedIn
  and YouTube.
- **Then:** directories already ranking for "we buy houses" in your city, and
  chamber member directories.
- **Data aggregators** (they feed hundreds of smaller sites): Data Axle,
  Foursquare and TransUnion's business listing service. One submission each,
  by hand.
- The same name, main phone and service area everywhere. Never a tracking
  number on a directory, never a virtual office.

`local_seo.py nap` compares listings you export; `citations --commit` finds
them through Google and flags pages printing your phone under another name
(old names and duplicates split your prominence).

## Links

Earn local links: real estate investor association meetings, chamber
memberships, sponsorships with a public page, data stories for local news
from public records, and useful guides for estate attorneys, title companies
and movers. Never buy links, never join link networks, and mark any paid link
`rel="sponsored"`.
