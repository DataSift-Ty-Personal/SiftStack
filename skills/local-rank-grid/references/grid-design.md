# Designing the grid

## Size, spacing and zoom

- **Square, 7 by 7, one mile apart** is the common default for a metro: 49
  points covering about six miles across. Size is always odd so the center
  point is the business.
- **Tighter (0.5 miles)** for a dense city where results change block by
  block; **wider (2 to 3 miles)** for a rural county.
- **A circle** keeps only the points within a radius of the center: a 7 by 7
  square kept to a circle is 29 points. A 9 by 9 circle costs about what a 7 by
  7 square does, with wider reach.
- **Zoom** keeps each point's search local to its own neighborhood. The CLI
  picks it from the spacing (13 for a one-mile grid, 15 for half a mile, 12 for
  two to three miles). Pick once and keep it for the whole series.

Every offset is measured on the ground in miles, so the grid stays square at
any latitude (a grid laid out in raw degrees squeezes east to west the further
north it sits).

## Where to center it

On the verified address. A service area business with a hidden address is
still ranked from where it verified, so the grid centers there. The profile's
`business.lat` and `business.lng` are that point; `service_area.center` is the
fallback.

## Keywords

Five to eight phrases sellers actually use, for example "we buy houses",
"sell my house fast", "cash home buyers", "sell house as is" and "sell
inherited house". Track some with the city added as well: the map behaves
differently when the place is typed.

Each keyword is a separate scan and a separate cost.

## Cost

One SerpApi search per point per keyword. `plan` prints the count and price
before anything runs.

| Grid | Points | Searches for 5 keywords | At $0.01 a search |
|---|---|---|---|
| 5 by 5 square | 25 | 125 | $1.25 |
| 7 by 7 square | 49 | 245 | $2.45 |
| 7 by 7 kept to a circle | 29 | 145 | $1.45 |
| 9 by 9 square | 81 | 405 | $4.05 |

Weekly scans of five keywords on a 7 by 7 grid run about 1,060 searches a
month. Answers are cached on disk, so re-reading or re-rendering a scan is
free, and so is re-running the same search within the cache window.

Reading past 20 results a point (`--depth` over 20) costs a second search
wherever the first page is full; the quote counts it at the most.

## Cadence

- **Weekly** for the core keywords, at about the same day and hour.
- **After any profile change,** then weekly for three to four weeks while it
  settles.
- **Monthly** for the long tail.

## Keeping a series honest

The CLI saves each scan under the keyword's folder and compares each new one
with the last saved there. A comparison only means something when the keyword,
grid size, spacing, shape and zoom are the same, so keep those fixed for a
series and start a new folder (`--out`) when you change them.
