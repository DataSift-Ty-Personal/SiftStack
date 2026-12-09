# Reading a rank grid

## The three numbers

For one keyword, over the points that were scanned:

- **ARP (average rank position):** the mean rank at the points where the
  business appears in the results at all. A business ranking first at the
  three points around its office and missing everywhere else has an ARP near
  1, which is why ARP alone misleads.
- **ATRP (average total rank position):** the mean over every scanned point,
  a point where the business does not appear counted as one past the depth
  read (21 for the usual 20 results). This is the number to track.
- **SoLV (share of local voice):** the percent of points where the business is
  in the top three, the map pack. "Found at" counts the points where it shows
  at all.

The same numbers are worked out for every place seen on the grid, so the
competitor table shows who holds the map pack and how widely.

## Reading the heatmap

North is up and the center point is the business's verified spot.

- Green, 1 to 3: the map pack. A homeowner here sees you without scrolling.
- Amber, 4 to 10: on the first screen of the full Maps list.
- Red, 11 to 20: present but buried.
- Gray, "20+": not in the first 20. Niche searches often return fewer than 20
  places, so gray can mean you are not considered for that search there at all.
- Pale, "?": not scanned (the run stopped at its cap, or that point failed).

The usual shape is a green core around the verified address that fades with
distance. That fade is proximity, the second strongest local ranking signal,
and no profile change removes it. A green core that is small, or amber at the
center, points at the factors you do control.

## What moves the grid

From the strongest signal you control to the weakest:

1. **The primary category,** true and specific, the one the map pack leaders
   use when it also describes you.
2. **Reviews:** rating, the count of reviews with text, and above all a steady
   recent pace. A business that stops getting reviews loses ground to
   competitors that keep collecting them.
3. **Open at the time of search:** real hours when a person answers.
4. **The address model:** a real staffed office shown on the profile ranks
   better near it than a hidden service area address does. That is an owner
   decision, never a trick.
5. **The website's relevance:** a page per service and per county, the same
   name and phone everywhere.

Keywords stuffed into the business name lift rankings for a while and then get
the profile suspended. Fake reviews and fake engagement do the same.

Far points (beyond the green core) are usually won through organic pages,
directories and AI answers rather than the map. See the sibling skill
`local-seo-engine`.

## When to worry

A rough rule for a weekly series: share of local voice down 10 points or more,
or ATRP worse by 2 or more, on two scans in a row. One scan's wobble is normal,
because Maps results shift day to day.

Also check:

- A competitor that jumped into your core: look at what changed on their
  profile (category, reviews, name).
- A sudden drop everywhere: check the profile is not suspended or edited by
  Google or the public ("suggest an edit").
- A drop after your own change: categories and identity edits take three to
  four weeks to settle. Change one thing at a time.

## Measuring impact on the business

Rank is a means. Tie it to leads: tag the profile's website link with UTM
parameters, use a tracking number as the profile's primary phone (your real
local number as the additional one), and count leads from the profile by
month (`inbound-attribution`).
