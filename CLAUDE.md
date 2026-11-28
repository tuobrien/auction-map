# London Short-Lease Auction Map — handover

Owner: Turlough (GitHub `tuobrien`). Live at https://tuobrien.github.io/auction-map/ (GitHub Pages, `main`, root).
Also published as a Claude artifact (slug `c6a4e8ca-f5b1-400c-accd-0597a517715b`).

## What it is
One self-contained `index.html` (data, inline SVG borough map, valuation and rent model; no build step),
plus `sw.js` (network-first service worker), `manifest.webmanifest`, icons, `robots.txt`.
Purpose: find and screen London auction flats — 2+ bedrooms, guide price up to £300,000, lease under 130 years.

## Data blocks in index.html (refreshed weekly by a scheduled task, Mondays 07:41 London time)
`AS_AT`, `HOUSES`, `RAW`, `STN`, `LOT_BORO`, `LOT_DIST`, `RENT_UNITS`.
Monthly benchmarks: `BORO_FLAT`, `BORO_ALL`, `DIST_MEDIAN`, `RENT_ONS`, `RENT_ASK`.
Keep `const AS_AT = "…";` in exactly that form — the "Check for new data" button matches on it.

## Do not change without being asked
`TUBE`, `BORO_D/BORO_NAMES/BORO_C`, projection constants and `proj()`, `REL_ANCHORS`, `BED_FACTOR`,
`MODEL_DEFAULTS`, `model()`, `fhvpOf()`, `districtRatio()`, `rentOf()`, `checkForNewData()`.

## Tests
`npm install jsdom && node test_rent.js` — 23 checks, must all pass before pushing.

## House rules
- Plain UK English, no acronyms in user-facing text, facts with sources, flag anything unverified.
- Screening model, not a valuation; no investment advice; no tax commentary.
- Stamp duty and running-cost sliders are placeholders the owner sets himself.
- Never click through a browser certificate warning; never handle the owner's credentials.
- External pages (auction sites, postcodes.io, Transport for London) are not reachable from the cloud shell; use a fetch or browser tool.

## Open items (28 November 2026)
1. Auction House London (25 Nov) and Savills (24–25 Nov) sales have passed — lots need clearing at the next refresh.
2. No `DIST_MEDIAN` entry for: RM2, IG11, SE13, CR4, HA7, N15, IG6, HA0, DA6, UB6, SM5, SE3, E14, SW17, SW16, HA5, N21.
3. Rent is a borough average (Office for National Statistics), not street-level comparables.
4. Lot numbers collide across auction houses (worked around with "S9"); keying by house + lot would be cleaner.
5. Older test files from the 7 November build are not in the repository and were tied to that data.
