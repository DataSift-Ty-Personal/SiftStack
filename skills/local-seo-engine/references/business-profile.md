# The Google Business Profile for a home buyer

The profile is what puts a business in the map pack, and Google suspends home
buying profiles often, usually after a competitor reports one. Accuracy is the
whole strategy. Google publishes no ranking weights; the priorities below are
the ones local search practitioners agree on, so treat them as direction, not
arithmetic.

## Who may have one

- One profile per business. The profile belongs to the company that signs the
  purchase contracts. A lead generation company is not eligible.
- A service area business (one that goes to the customer) gets one profile for
  its whole area, never one per city, unless each city has a real staffed
  office.

## The address decision

This is the biggest ranking choice and it belongs to the owner.

- A real office with permanent signage and a person there during posted hours
  may show its address. Showing an address helps rankings near it, because
  distance from the searcher is one of the strongest signals.
- A home office, or a team always on the road, is a service area business with
  the address hidden. It still ranks around its verified address, and that
  reach fades with distance.
- Never a virtual office, a mailbox store, an unstaffed coworking desk, a
  relative's house or a rental you own. These draw reports and suspensions.

## Service areas

Up to 20 cities, ZIP codes or counties, within about two hours' drive. List
the counties you serve so unincorporated addresses are covered. Service areas
carry little ranking weight; listing places you do not really buy in is a
suspension risk.

## Categories

The primary category is the strongest signal you control. Choose what the
business is, not keywords: few categories, each true. Many home buyer guides
recommend categories Google does not have; confirm a category exists in the
live picker before choosing it. Avoid categories that imply a license you do
not hold (a real estate agency) or a regulated service (anything about
foreclosure help). Change one thing at a time and watch the rank grid for three
to four weeks after.

## Name, description, services, hours

- The name is the real business name exactly as on the signage, documents and
  website. No city, no "We Buy Houses", no "Cash Offer". Adding them helps for a
  while and then gets the profile suspended.
- The description says what you do and where, with no links, prices or
  promotions, in about 750 characters.
- Services: add the predefined ones, then custom ones that are true (as-is
  purchase, inherited house, rental with tenants, fire or water damage, code
  violations, flexible closing). No prices, phone numbers or "stop
  foreclosure".
- Hours are when a person actually answers. A 24-hour listing with nobody there
  is a suspension risk.

## Photos and video

Real photos only: the team, the office or branded vehicle, houses the company
bought (before and after, with no seller faces, names or house numbers without
written consent). No stock. Add a few each month. Video up to 30 seconds, 75 MB,
720p or better.

## Posts

Posts are short, useful and local: a process explainer, a county fact with its
source, a house the company bought told without identifying details. Google
rejects or removes posts that carry a phone number, an email, a social handle
or a link in the text; use the call and website buttons instead. No price, no
"highest offer", no "close in 24 hours", no promise to stop or delay a
foreclosure. `local_seo.py check --channel gbp_post` holds a draft to these
rules.

## Suspensions

Common triggers: keywords in the name, a virtual or unstaffed address, showing
an address as a service area business, duplicate or per-city profiles, areas
over two hours away, 24-hour hours with nobody answering, a website that does
not match the profile, gated or fake reviews, and many identity edits in a row.

If it happens: never create a second profile. Fix the cause, gather documents
that match the profile's name and address (registration, license, a utility
bill), and file one appeal with everything ready.

## Measuring it

Tag the profile's website link so visits are credited to it, for example
`?utm_source=google&utm_medium=organic&utm_campaign=gbp-profile` (medium
"organic" keeps analytics filing it as organic search while the campaign marks
the profile). Judge map visibility on a rank grid (`local-rank-grid`), never on
one search from your own phone.
