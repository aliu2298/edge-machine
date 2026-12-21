# ECON WEEKLY: Kalshi weekly Economics ladders, bands and swing exits (research 2026-11-11)

Source: Kalshi public API (live endpoints, archived weeks from historical/markets + historical/trades). Read-only; no orders.
Sample: the last 10 settled weeks per series, live KX* tickers only (legacy FRM-/JOBLESS-/OILW-/PESO-/CNY-/TSAW- events dropped).
- Still listing (open event exists or settled this week): Jobless claims, Continuing claims, 30-yr mortgage (wk to Sep 3 - Nov 5); EIA crude, SPR level (Sep 2 - Nov 4); NJ gas, TSA (Sep 7 - Nov 9); Avocado (Sep 4 - Nov 6).
- DORMANT (no new events since): Gulf jet fuel (May 6 - Jul 8), US flight cancellations (Jun 12 - Aug 14), Fed/IMF/WEF tweets (Jul 16 - Sep 17). Studied, but cannot be a lane.

Entry ("open 6h"): first 1-min candle within 6h of the event's open with a two-sided quote, spread <=10c, side's ask in band (YES ask, or NO ask = 1 - YES bid). One entry per rung, side and band.
Entry ("pre-release 1-3h"), release-driven series only: same rule, first qualifying minute in [close-3h, close-1h]. Each closes minutes before its number: jobless claims 8:25 ET Thu, continuing claims 8:29 ET Thu, mortgage 11:59 ET Thu (Freddie Mac noon), EIA crude and SPR 10:29 ET Wed. MBA apps was skipped (4 settled weeks).
Fees: 7% taker in, 1.75% maker out. Sells fill only on a TRADE print at or through the target >=60s after entry; targets capped at 98c.
Hold ROI = mean per-bet ROI (equal dollars). One weekly event = one cluster. Halves = older 5 / newer 5 weeks.
"Week-clustered z" = (won - priced) / sqrt(sum over weeks of (sum of sqrt(p(1-p)) over that week's rungs)^2). This treats a week's rungs as perfectly correlated, so it is conservative. It is shown only with >=3 weeks.
Bar (PASS) = >=5 weeks with entries, won > priced, hold ROI positive in BOTH halves, and hold ROI still positive after dropping the best week. "swing only" means the best swing exit passes halves and ex-best-week but hold does not (it is then re-checked with a 25-contract fill rule below).
Ladder types: every series is an "above" ladder (greater / greater_or_equal) except the Fed/IMF/WEF tweet ladders, which are range buckets (between + two tails). For those, cheap YES and cheap NO are not mirror tails.

## Main table
| Market | Entry | Side | Band | Weeks w/ entry | Entries | Won v priced | Hold ROI | Best swing exit (ROI) | Weeks + (hold) | Older / newer half hold | Hold ex-best-week | Week-clustered z | Best exit: weeks + / halves / ex-best-week | Bar |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Initial jobless claims | open 6h | YES | 1-14c | 6/10 | 11 | 0 v 1.2 | -106% | 3x -52% | 0/6 | -106% (n6) / -106% (n5) | -106% | -0.80 | 1/6 · -106% / +12% · -106% |  |
| Initial jobless claims | open 6h | YES | 15-30c | 6/10 | 16 | 0 v 3.5 | -105% | 3x -68% | 0/6 | -105% (n13) / -105% (n3) | -105% | -1.24 | 1/6 · -83% / -6% · -86% |  |
| Initial jobless claims | open 6h | YES | 70-85c | 4/10 | 8 | 7 v 6.2 | +11% | +20c +25% | 3/4 | +11% (n8) / — (n0) | -1% | +0.47 | 4/4 · +25% / — · +23% |  |
| Initial jobless claims | open 6h | NO | 1-14c | 5/10 | 11 | 0 v 1.1 | -106% | 1.5x -106% | 0/5 | -106% (n7) / -107% (n4) | -106% | -0.67 | 0/5 · -106% / -107% · -106% |  |
| Initial jobless claims | open 6h | NO | 15-30c | 5/10 | 8 | 1 v 1.8 | -49% | 1.5x -49% | 1/5 | -105% (n7) / +349% (n1) | -105% | -0.46 | 1/5 · -105% / +349% · -105% |  |
| Initial jobless claims | open 6h | NO | 70-85c | 5/10 | 9 | 9 v 6.9 | +29% | half2x/hold +29% | 5/5 | +29% (n8) / +32% (n1) | +31% | +1.16 | 5/5 · +29% / +32% · +31% | PASS |
| Initial jobless claims | pre-release 1-3h | YES | 1-14c | 10/10 | 18 | 0 v 1.6 | -106% | 1.5x -82% | 0/10 | -106% (n9) / -106% (n9) | -106% | -0.93 | 1/10 · -90% / -74% · -89% |  |
| Initial jobless claims | pre-release 1-3h | YES | 15-30c | 8/10 | 8 | 0 v 1.7 | -105% | 1.5x -105% | 0/8 | -106% (n4) / -105% (n4) | -105% | -1.49 | 0/8 · -106% / -105% · -105% |  |
| Initial jobless claims | pre-release 1-3h | YES | 70-85c | 6/10 | 6 | 3 v 4.6 | -39% | 1.5x -39% | 3/6 | -59% (n3) / -19% (n3) | -52% | -1.54 | 3/6 · -59% / -19% · -52% |  |
| Initial jobless claims | pre-release 1-3h | NO | 1-14c | 8/10 | 17 | 1 v 1.5 | -53% | 1.5x -53% | 1/8 | -106% (n7) / -15% (n10) | -106% | -0.28 | 1/8 · -106% / -15% · -106% |  |
| Initial jobless claims | pre-release 1-3h | NO | 15-30c | 6/10 | 6 | 1 v 1.3 | -39% | 1.5x -39% | 1/6 | -106% (n3) / +28% (n3) | -106% | -0.29 | 1/6 · -106% / +28% · -106% |  |
| Initial jobless claims | pre-release 1-3h | NO | 70-85c | 8/10 | 8 | 8 v 6.2 | +28% | 1.5x +28% | 8/8 | +27% (n4) / +29% (n4) | +26% | +1.54 | 8/8 · +27% / +29% · +26% | PASS |
| Continuing claims | open 6h | YES | 1-14c | 7/10 | 9 | 0 v 1.0 | -106% | 3x -73% | 0/7 | -106% (n5) / -106% (n4) | -106% | -0.84 | 1/7 · -106% / -32% · -106% |  |
| Continuing claims | open 6h | YES | 15-30c | 6/10 | 13 | 0 v 2.8 | -106% | 1.5x -106% | 0/6 | -105% (n12) / -106% (n1) | -105% | -1.22 | 0/6 · -105% / -106% · -105% |  |
| Continuing claims | open 6h | YES | 70-85c | 6/10 | 7 | 3 v 5.4 | -46% | 1.5x -46% | 3/6 | -59% (n6) / +30% (n1) | -59% | -1.88 | 3/6 · -59% / +30% · -59% |  |
| Continuing claims | open 6h | NO | 1-14c | 5/10 | 9 | 0 v 0.9 | -106% | 1.5x -90% | 0/5 | -106% (n6) / -106% (n3) | -106% | -0.72 | 0/5 · -82% / -106% · -88% |  |
| Continuing claims | open 6h | NO | 15-30c | 7/10 | 9 | 2 v 1.8 | +11% | 1.5x +11% | 1/7 | +45% (n7) / -106% (n2) | -106% | +0.15 | 1/7 · +45% / -106% · -106% |  |
| Continuing claims | open 6h | NO | 70-85c | 6/10 | 10 | 10 v 7.8 | +27% | 1.5x +27% | 6/6 | +27% (n9) / +30% (n1) | +27% | +1.20 | 6/6 · +27% / +30% · +27% | PASS |
| Continuing claims | pre-release 1-3h | YES | 1-14c | 2/10 | 4 | 0 v 0.4 | -106% | 1.5x -106% | 0/2 | -106% (n4) / — (n0) | -106% | — | 0/2 · -106% / — · -106% |  |
| Continuing claims | pre-release 1-3h | YES | 15-30c | 3/10 | 6 | 0 v 1.2 | -106% | 1.5x -106% | 0/3 | -106% (n6) / — (n0) | -106% | -0.80 | 0/3 · -106% / — · -106% |  |
| Continuing claims | pre-release 1-3h | YES | 70-85c | 5/10 | 5 | 4 v 3.9 | +2% | 1.5x +2% | 4/5 | +28% (n2) / -15% (n3) | -5% | +0.10 | 4/5 · +28% / -15% · -5% |  |
| Continuing claims | pre-release 1-3h | NO | 1-14c | 2/10 | 2 | 0 v 0.1 | -107% | 1.5x -107% | 0/2 | -107% (n2) / — (n0) | -106% | — | 0/2 · -107% / — · -106% |  |
| Continuing claims | pre-release 1-3h | NO | 15-30c | 4/10 | 4 | 1 v 1.0 | -1% | 1.5x -1% | 1/4 | -105% (n2) / +103% (n2) | -105% | +0.02 | 1/4 · -105% / +103% · -105% |  |
| Continuing claims | pre-release 1-3h | NO | 70-85c | 2/10 | 4 | 4 v 3.1 | +29% | 1.5x +29% | 2/2 | +29% (n4) / — (n0) | +26% | — | 2/2 · +29% / — · +26% |  |
| 30-yr mortgage | open 6h | YES | 1-14c | 6/10 | 64 | 0 v 5.1 | -106% | 3x -19% | 0/6 | -106% (n4) / -106% (n60) | -106% | -0.69 | 1/6 · -106% / -13% · -44% |  |
| 30-yr mortgage | open 6h | YES | 15-30c | 6/10 | 40 | 6 v 8.9 | -44% | 3x -25% | 2/6 | +35% (n9) / -67% (n31) | -62% | -0.38 | 2/6 · +22% / -38% · -42% |  |
| 30-yr mortgage | open 6h | YES | 70-85c | 7/10 | 25 | 22 v 19.5 | +11% | half2x/hold +10% | 6/7 | +27% (n15) / -14% (n10) | +7% | +0.61 | 6/7 · +26% / -14% · +6% |  |
| 30-yr mortgage | open 6h | NO | 1-14c | 4/10 | 24 | 0 v 2.5 | -106% | 2x -82% | 0/4 | -106% (n23) / -106% (n1) | -106% | -0.59 | 1/4 · -89% / +91% · -89% |  |
| 30-yr mortgage | open 6h | NO | 15-30c | 7/10 | 31 | 2 v 7.0 | -82% | 1.5x -43% | 1/7 | -105% (n22) / -24% (n9) | -105% | -0.97 | 4/7 · -79% / +43% · -56% |  |
| 30-yr mortgage | open 6h | NO | 70-85c | 7/10 | 36 | 28 v 28.0 | -1% | half2x/hold -2% | 5/7 | -20% (n11) / +7% (n25) | -7% | +0.00 | 5/7 · -21% / +6% · -7% |  |
| 30-yr mortgage | pre-release 1-3h | YES | 1-14c | 6/10 | 22 | 0 v 1.2 | -107% | 2x -89% | 0/6 | -107% (n5) / -107% (n17) | -107% | -0.60 | 0/6 · -67% / -95% · -96% |  |
| 30-yr mortgage | pre-release 1-3h | YES | 15-30c | 7/10 | 8 | 2 v 1.6 | +10% | 2x +10% | 2/7 | -39% (n5) / +90% (n3) | -58% | +0.29 | 2/7 · -39% / +90% · -58% |  |
| 30-yr mortgage | pre-release 1-3h | YES | 70-85c | 8/10 | 12 | 11 v 9.1 | +21% | half2x/hold +21% | 7/8 | +33% (n6) / +10% (n6) | +19% | +1.01 | 7/8 · +33% / +10% · +18% | PASS |
| 30-yr mortgage | pre-release 1-3h | NO | 1-14c | 9/10 | 38 | 0 v 2.3 | -107% | 1.5x -103% | 0/9 | -107% (n26) / -107% (n12) | -107% | -0.74 | 0/9 · -101% / -107% · -103% |  |
| 30-yr mortgage | pre-release 1-3h | NO | 15-30c | 10/10 | 12 | 1 v 2.4 | -64% | 1.5x -64% | 1/10 | -106% (n6) / -22% (n6) | -106% | -0.88 | 1/10 · -106% / -22% · -106% |  |
| 30-yr mortgage | pre-release 1-3h | NO | 70-85c | 7/10 | 9 | 6 v 7.0 | -16% | half2x/hold -17% | 4/7 | -17% (n6) / -16% (n3) | -31% | -0.70 | 4/7 · -17% / -17% · -31% |  |
| EIA crude inventories | open 6h | YES | 1-14c | 0/10 | 0 | – | – | – | – | – | – | – | – | – |
| EIA crude inventories | open 6h | YES | 15-30c | 1/10 | 4 | 0 v 1.0 | -105% | 1.5x -105% | 0/1 | — (n0) / -105% (n4) | — | — | 0/1 · — / -105% · — |  |
| EIA crude inventories | open 6h | YES | 70-85c | 3/10 | 7 | 7 v 5.5 | +26% | 1.5x +26% | 3/3 | — (n0) / +26% (n7) | +23% | +0.89 | 3/3 · — / +26% · +23% |  |
| EIA crude inventories | open 6h | NO | 1-14c | 2/10 | 3 | 0 v 0.4 | -106% | 1.5x -106% | 0/2 | — (n0) / -106% (n3) | -106% | — | 0/2 · — / -106% · -106% |  |
| EIA crude inventories | open 6h | NO | 15-30c | 3/10 | 7 | 0 v 1.6 | -105% | 1.5x -63% | 0/3 | — (n0) / -105% (n7) | -105% | -0.86 | 1/3 · — / -63% · -81% |  |
| EIA crude inventories | open 6h | NO | 70-85c | 2/10 | 7 | 7 v 5.2 | +33% | half2x/hold +33% | 2/2 | — (n0) / +33% (n7) | +39% | — | 2/2 · — / +33% · +38% |  |
| EIA crude inventories | pre-release 1-3h | YES | 1-14c | 4/10 | 9 | 0 v 0.7 | -106% | 3x -74% | 0/4 | — (n0) / -106% (n9) | -106% | -0.49 | 1/4 · — / -74% · -106% |  |
| EIA crude inventories | pre-release 1-3h | YES | 15-30c | 5/10 | 10 | 0 v 2.1 | -106% | 1.5x -106% | 0/5 | -105% (n2) / -106% (n8) | -106% | -1.12 | 0/5 · -105% / -106% · -106% |  |
| EIA crude inventories | pre-release 1-3h | YES | 70-85c | 2/10 | 4 | 3 v 3.2 | -8% | 1.5x -8% | 1/2 | — (n0) / -8% (n4) | -20% | — | 1/2 · — / -8% · -20% |  |
| EIA crude inventories | pre-release 1-3h | NO | 1-14c | 3/10 | 4 | 0 v 0.5 | -106% | 1.5x -106% | 0/3 | -106% (n2) / -106% (n2) | -106% | -0.60 | 0/3 · -106% / -106% · -106% |  |
| EIA crude inventories | pre-release 1-3h | NO | 15-30c | 3/10 | 6 | 1 v 1.3 | -41% | 1.5x -41% | 1/3 | -106% (n1) / -29% (n5) | -106% | -0.17 | 1/3 · -106% / -29% · -106% |  |
| EIA crude inventories | pre-release 1-3h | NO | 70-85c | 3/10 | 8 | 8 v 6.2 | +28% | 1.5x +28% | 3/3 | +29% (n4) / +27% (n4) | +27% | +0.85 | 3/3 · +29% / +27% · +27% |  |
| SPR level | open 6h | YES | 1-14c | 7/10 | 21 | 0 v 1.5 | -107% | 1.5x -107% | 0/7 | -107% (n15) / -106% (n6) | -106% | -0.61 | 0/7 · -107% / -106% · -106% |  |
| SPR level | open 6h | YES | 15-30c | 1/10 | 1 | 0 v 0.2 | -106% | 1.5x -106% | 0/1 | -106% (n1) / — (n0) | — | — | 0/1 · -106% / — · — |  |
| SPR level | open 6h | YES | 70-85c | 1/10 | 1 | 1 v 0.8 | +27% | half2x/hold +25% | 1/1 | — (n0) / +27% (n1) | — | — | 1/1 · — / +25% · — |  |
| SPR level | open 6h | NO | 1-14c | 8/10 | 25 | 0 v 2.1 | -106% | 3x -95% | 0/8 | -106% (n9) / -106% (n16) | -106% | -0.79 | 1/8 · -106% / -88% · -106% |  |
| SPR level | open 6h | NO | 15-30c | 5/10 | 5 | 0 v 1.0 | -106% | 3x -46% | 0/5 | -106% (n3) / -105% (n2) | -106% | -1.11 | 1/5 · -106% / +44% · -106% |  |
| SPR level | open 6h | NO | 70-85c | 0/10 | 0 | – | – | – | – | – | – | – | – | – |
| SPR level | pre-release 1-3h | YES | 1-14c | 1/10 | 1 | 0 v 0.1 | -106% | 2x +91% | 0/1 | — (n0) / -106% (n1) | — | — | 1/1 · — / +91% · — |  |
| SPR level | pre-release 1-3h | YES | 15-30c | 0/10 | 0 | – | – | – | – | – | – | – | – | – |
| SPR level | pre-release 1-3h | YES | 70-85c | 0/10 | 0 | – | – | – | – | – | – | – | – | – |
| SPR level | pre-release 1-3h | NO | 1-14c | 1/10 | 1 | 0 v 0.1 | -107% | 1.5x -107% | 0/1 | — (n0) / -107% (n1) | — | — | 0/1 · — / -107% · — |  |
| SPR level | pre-release 1-3h | NO | 15-30c | 0/10 | 0 | – | – | – | – | – | – | – | – | – |
| SPR level | pre-release 1-3h | NO | 70-85c | 0/10 | 0 | – | – | – | – | – | – | – | – | – |
| NJ gas (AAA) | open 6h | YES | 1-14c | 8/10 | 39 | 0 v 4.4 | -106% | 3x +61% | 0/8 | -106% (n20) / -106% (n19) | -106% | -0.78 | 5/8 · +57% / +65% · +42% | swing only |
| NJ gas (AAA) | open 6h | YES | 15-30c | 8/10 | 51 | 4 v 10.8 | -77% | 3x +6% | 1/8 | -67% (n38) / -105% (n13) | -106% | -0.79 | 4/8 · +5% / +9% · -6% |  |
| NJ gas (AAA) | open 6h | YES | 70-85c | 9/10 | 48 | 28 v 37.4 | -28% | +10c -9% | 3/9 | -18% (n36) / -59% (n12) | -37% | -1.30 | 5/9 · -4% / -26% · -14% |  |
| NJ gas (AAA) | open 6h | NO | 1-14c | 9/10 | 61 | 6 v 5.8 | -19% | 3x +20% | 2/9 | -5% (n32) / -35% (n29) | -65% | +0.04 | 4/9 · -14% / +57% · -8% |  |
| NJ gas (AAA) | open 6h | NO | 15-30c | 9/10 | 55 | 14 v 12.3 | -6% | 3x +25% | 4/9 | -34% (n40) / +68% (n15) | -37% | +0.20 | 6/9 · -23% / +153% · +6% |  |
| NJ gas (AAA) | open 6h | NO | 70-85c | 8/10 | 50 | 44 v 39.0 | +11% | half2x/hold +10% | 7/8 | +7% (n39) / +27% (n11) | +5% | +0.53 | 7/8 · +6% / +26% · +4% | PASS |
| TSA check-ins | open 6h | YES | 1-14c | 7/10 | 18 | 1 v 1.6 | -14% | half2x/hold -33% | 1/7 | -106% (n11) / +132% (n7) | -106% | -0.25 | 1/7 · -89% / +55% · -87% |  |
| TSA check-ins | open 6h | YES | 15-30c | 7/10 | 10 | 3 v 2.1 | +46% | half2x/hold +19% | 2/7 | +117% (n3) / +15% (n7) | -10% | +0.54 | 2/7 · +39% / +11% · -30% |  |
| TSA check-ins | open 6h | YES | 70-85c | 4/10 | 5 | 3 v 3.7 | -17% | half2x/hold -18% | 2/4 | -31% (n2) / -8% (n3) | -31% | -0.58 | 2/4 · -31% / -8% · -32% |  |
| TSA check-ins | open 6h | NO | 1-14c | 8/10 | 18 | 0 v 1.4 | -106% | 3x -74% | 0/8 | -107% (n12) / -106% (n6) | -106% | -0.62 | 2/8 · -82% / -57% · -89% |  |
| TSA check-ins | open 6h | NO | 15-30c | 5/10 | 7 | 1 v 1.4 | -51% | 3x +34% | 1/5 | -106% (n2) / -29% (n5) | -106% | -0.34 | 3/5 · -106% / +91% · -6% |  |
| TSA check-ins | open 6h | NO | 70-85c | 4/10 | 6 | 3 v 4.8 | -37% | half2x/hold -38% | 2/4 | -31% (n2) / -40% (n4) | -52% | -1.28 | 2/4 · -32% / -41% · -53% |  |
| Avocado price | open 6h | YES | 1-14c | 2/10 | 3 | 0 v 0.3 | -106% | 1.5x -106% | 0/2 | — (n0) / -106% (n3) | -106% | — | 0/2 · — / -106% · -106% |  |
| Avocado price | open 6h | YES | 15-30c | 2/10 | 3 | 0 v 0.6 | -106% | 1.5x -106% | 0/2 | -105% (n2) / -106% (n1) | -105% | — | 0/2 · -105% / -106% · -105% |  |
| Avocado price | open 6h | YES | 70-85c | 2/10 | 2 | 2 v 1.6 | +22% | half2x/hold +22% | 2/2 | — (n0) / +22% (n2) | +18% | — | 2/2 · — / +22% · +17% |  |
| Avocado price | open 6h | NO | 1-14c | 3/10 | 5 | 0 v 0.4 | -106% | 1.5x -106% | 0/3 | -106% (n1) / -106% (n4) | -106% | -0.52 | 0/3 · -106% / -106% · -106% |  |
| Avocado price | open 6h | NO | 15-30c | 3/10 | 3 | 0 v 0.8 | -105% | 1.5x -105% | 0/3 | -105% (n1) / -105% (n2) | -105% | -1.02 | 0/3 · -105% / -105% · -105% |  |
| Avocado price | open 6h | NO | 70-85c | 3/10 | 3 | 2 v 2.2 | -15% | 1.5x -15% | 2/3 | +25% (n1) / -34% (n2) | -38% | -0.31 | 2/3 · +25% / -34% · -38% |  |
| Gulf jet fuel | open 6h | YES | 1-14c | 3/10 | 7 | 0 v 0.8 | -106% | 1.5x -106% | 0/3 | -106% (n7) / — (n0) | -106% | -0.56 | 0/3 · -106% / — · -106% |  |
| Gulf jet fuel | open 6h | YES | 15-30c | 3/10 | 8 | 0 v 2.0 | -105% | 1.5x -68% | 0/3 | -105% (n8) / — (n0) | -105% | -0.84 | 1/3 · -68% / — · -105% |  |
| Gulf jet fuel | open 6h | YES | 70-85c | 3/10 | 3 | 2 v 2.4 | -20% | half2x/hold -20% | 2/3 | +21% (n2) / -102% (n1) | -41% | -0.54 | 2/3 · +20% / -102% · -41% |  |
| Gulf jet fuel | open 6h | NO | 1-14c | 3/10 | 11 | 0 v 1.1 | -106% | 3x +82% | 0/3 | -106% (n4) / -106% (n7) | -106% | -0.49 | 2/3 · -32% / +148% · -32% |  |
| Gulf jet fuel | open 6h | NO | 15-30c | 3/10 | 5 | 1 v 1.1 | -5% | 3x +74% | 1/3 | -105% (n4) / +394% (n1) | -105% | -0.10 | 2/3 · +44% / +192% · -6% |  |
| Gulf jet fuel | open 6h | NO | 70-85c | 3/10 | 9 | 8 v 6.8 | +16% | half2x/hold +16% | 2/3 | +16% (n9) / — (n0) | -15% | +0.46 | 2/3 · +16% / — · -15% |  |
| US flight cancellations | open 6h | YES | 1-14c | 1/10 | 4 | 4 v 0.5 | +749% | half2x/hold +420% | 1/1 | — (n0) / +749% (n4) | — | — | 1/1 · — / +420% · — |  |
| US flight cancellations | open 6h | YES | 15-30c | 2/10 | 12 | 12 v 2.2 | +444% | half2x/hold +268% | 2/2 | +420% (n6) / +467% (n6) | +420% | — | 2/2 · +256% / +279% · +256% |  |
| US flight cancellations | open 6h | YES | 70-85c | 2/10 | 2 | 2 v 1.5 | +35% | half2x/hold +34% | 2/2 | +32% (n1) / +39% (n1) | +32% | — | 2/2 · +30% / +37% · +30% |  |
| US flight cancellations | open 6h | NO | 1-14c | 3/10 | 4 | 0 v 0.5 | -106% | 2x -57% | 0/3 | — (n0) / -106% (n4) | -106% | -0.60 | 1/3 · — / -57% · -106% |  |
| US flight cancellations | open 6h | NO | 15-30c | 3/10 | 3 | 0 v 0.6 | -106% | 1.5x -106% | 0/3 | -106% (n1) / -106% (n2) | -106% | -0.82 | 0/3 · -106% / -106% · -106% |  |
| US flight cancellations | open 6h | NO | 70-85c | 2/10 | 4 | 0 v 3.2 | -101% | 1.5x -101% | 0/2 | -101% (n1) / -101% (n3) | -101% | — | 0/2 · -101% / -101% · -101% |  |
| Fed tweets | open 6h | YES | 1-14c | 3/10 | 11 | 2 v 1.2 | +65% | half2x/hold +24% | 2/3 | +207% (n6) / -106% (n5) | +17% | +0.40 | 2/3 · +116% / -87% · -1% |  |
| Fed tweets | open 6h | YES | 15-30c | 5/10 | 23 | 3 v 4.7 | -37% | 2x -19% | 0/5 | -30% (n21) / -105% (n2) | -42% | -0.38 | 2/5 · -21% / -6% · -36% |  |
| Fed tweets | open 6h | YES | 70-85c | 1/10 | 1 | 1 v 0.8 | +19% | half2x/hold +18% | 1/1 | — (n0) / +19% (n1) | — | — | 1/1 · — / +18% · — |  |
| Fed tweets | open 6h | NO | 1-14c | 0/10 | 0 | – | – | – | – | – | – | – | – | – |
| Fed tweets | open 6h | NO | 15-30c | 1/10 | 1 | 0 v 0.3 | -105% | 1.5x -105% | 0/1 | — (n0) / -105% (n1) | — | — | 0/1 · — / -105% · — |  |
| Fed tweets | open 6h | NO | 70-85c | 5/10 | 7 | 6 v 5.8 | +3% | half2x/hold +2% | 4/5 | -1% (n6) / +24% (n1) | -5% | +0.16 | 4/5 · -2% / +22% · -6% |  |
| IMF tweets | open 6h | YES | 1-14c | 5/10 | 17 | 3 v 1.9 | +50% | half2x/hold +12% | 3/5 | +28% (n14) / +150% (n3) | +28% | +0.43 | 3/5 · -4% / +88% · -4% | PASS |
| IMF tweets | open 6h | YES | 15-30c | 6/10 | 23 | 3 v 4.7 | -45% | 3x -41% | 0/6 | -46% (n15) / -43% (n8) | -42% | -0.39 | 1/6 · -46% / -31% · -49% |  |
| IMF tweets | open 6h | YES | 70-85c | 0/10 | 0 | – | – | – | – | – | – | – | – | – |
| IMF tweets | open 6h | NO | 1-14c | 0/10 | 0 | – | – | – | – | – | – | – | – | – |
| IMF tweets | open 6h | NO | 15-30c | 0/10 | 0 | – | – | – | – | – | – | – | – | – |
| IMF tweets | open 6h | NO | 70-85c | 6/10 | 11 | 9 v 8.9 | -1% | 1.5x +9% | 4/6 | -12% (n7) / +18% (n4) | -6% | +0.04 | 5/6 · +5% / +16% · +4% | swing only |
| WEF tweets | open 6h | YES | 1-14c | 4/10 | 16 | 1 v 1.6 | -58% | half2x/hold -70% | 1/4 | -47% (n13) / -107% (n3) | -106% | -0.23 | 1/4 · -61% / -107% · -97% |  |
| WEF tweets | open 6h | YES | 15-30c | 5/10 | 15 | 3 v 3.1 | -13% | half2x/hold -40% | 1/5 | -29% (n13) / +87% (n2) | -29% | -0.03 | 1/5 · -52% / +40% · -52% |  |
| WEF tweets | open 6h | YES | 70-85c | 1/10 | 1 | 0 v 0.8 | -102% | 1.5x -102% | 0/1 | -102% (n1) / — (n0) | — | — | 0/1 · -102% / — · — |  |
| WEF tweets | open 6h | NO | 1-14c | 0/10 | 0 | – | – | – | – | – | – | – | – | – |
| WEF tweets | open 6h | NO | 15-30c | 1/10 | 1 | 1 v 0.3 | +252% | 3x +194% | 1/1 | +252% (n1) / — (n0) | — | — | 1/1 · +194% / — · — |  |
| WEF tweets | open 6h | NO | 70-85c | 4/10 | 5 | 2 v 4.0 | -52% | +10c -34% | 1/4 | -39% (n4) / -101% (n1) | -71% | -1.88 | 2/4 · -45% / +11% · -45% |  |
## Pooled (the favourite-longshot shape)
Pooled over markets; a market-week is the cluster. "All 10 above-ladders" drops the 3 tweet range ladders; "5 release-driven" = jobless, continuing claims, mortgage, EIA crude, SPR.

| Pool | Entry | Side | Band | Market-weeks | Entries | Won v priced | Hold ROI | Market-weeks + | Older / newer half | Ex-best market-week | Week-clustered z |
|---|---|---|---|---|---|---|---|---|---|---|---|
| All 10 above-ladders | open | YES | 70-85c | 41 | 108 | 77 v 83.9 | -10.4% (n108) | 27/41 | -6.8% (n70) / -16.9% (n38) | -12.9% (n101) | -0.78 |
| All 10 above-ladders | open | NO | 70-85c | 40 | 134 | 111 v 103.9 | +5.7% (n134) | 31/40 | +6.4% (n80) / +4.5% (n54) | +3.2% (n122) | +0.56 |
| All 10 above-ladders | open | YES/NO | 70-85c | 48 | 242 | 188 v 187.8 | -1.5% (n242) | 28/48 | +0.3% (n150) / -4.3% (n92) | -2.5% (n234) | +0.01 |
| All 10 above-ladders | open | YES | 15-30c | 42 | 158 | 25 v 34.1 | -29.5% (n158) | 7/42 | -34.5% (n92) / -22.5% (n66) | -49.1% (n152) | -0.70 |
| All 10 above-ladders | open | NO | 15-30c | 50 | 133 | 21 v 29.3 | -41.0% (n133) | 9/50 | -60.7% (n87) / -3.8% (n46) | -54.0% (n129) | -0.79 |
| All 10 above-ladders | open | YES/NO | 15-30c | 56 | 291 | 46 v 63.4 | -34.8% (n291) | 14/56 | -47.2% (n179) / -14.8% (n112) | -45.1% (n284) | -0.82 |
| All 10 above-ladders | open | YES | 1-14c | 47 | 176 | 5 v 16.3 | -77.5% (n176) | 2/47 | -106.3% (n68) / -59.3% (n108) | -96.7% (n172) | -1.11 |
| All 10 above-ladders | open | NO | 1-14c | 50 | 171 | 6 v 16.3 | -75.3% (n171) | 2/50 | -72.0% (n94) / -79.3% (n77) | -93.4% (n161) | -1.15 |
| All 10 above-ladders | open | YES/NO | 1-14c | 59 | 347 | 11 v 32.6 | -76.4% (n347) | 4/59 | -86.4% (n162) / -67.6% (n185) | -85.9% (n341) | -1.36 |
| 8 still-listing above-ladders | open | YES | 70-85c | 36 | 103 | 73 v 80.0 | -11.0% (n103) | 23/36 | -8.2% (n67) / -16.1% (n36) | -13.7% (n96) | -0.80 |
| 8 still-listing above-ladders | open | NO | 70-85c | 35 | 121 | 103 v 93.9 | +8.4% (n121) | 29/35 | +6.7% (n70) / +10.7% (n51) | +5.9% (n109) | +0.74 |
| 8 still-listing above-ladders | open | YES/NO | 70-85c | 42 | 224 | 176 v 173.9 | -0.5% (n224) | 26/42 | -0.6% (n137) / -0.4% (n87) | -1.5% (n216) | +0.10 |
| 8 still-listing above-ladders | open | YES | 15-30c | 37 | 138 | 13 v 29.9 | -66.2% (n138) | 5/37 | -62.2% (n78) / -71.4% (n60) | -75.4% (n132) | -1.37 |
| 8 still-listing above-ladders | open | NO | 15-30c | 44 | 125 | 20 v 27.7 | -40.9% (n125) | 8/44 | -58.0% (n82) / -8.3% (n43) | -54.8% (n121) | -0.74 |
| 8 still-listing above-ladders | open | YES/NO | 15-30c | 49 | 263 | 33 v 57.5 | -54.2% (n263) | 11/49 | -60.0% (n160) / -45.1% (n103) | -60.2% (n255) | -1.18 |
| 8 still-listing above-ladders | open | YES | 1-14c | 43 | 165 | 1 v 15.1 | -96.3% (n165) | 1/43 | -106.3% (n61) / -90.4% (n104) | -106.4% (n162) | -1.39 |
| 8 still-listing above-ladders | open | NO | 1-14c | 44 | 156 | 6 v 14.6 | -72.3% (n156) | 2/44 | -70.5% (n90) / -74.8% (n66) | -92.1% (n146) | -1.01 |
| 8 still-listing above-ladders | open | YES/NO | 1-14c | 52 | 321 | 7 v 29.7 | -84.6% (n321) | 3/52 | -84.9% (n151) / -84.3% (n170) | -94.2% (n309) | -1.46 |
| 5 release-driven | open | YES/NO | 70-85c | 24 | 110 | 94 v 85.3 | +8.8% (n110) | 17/24 | +6.9% (n57) / +11.0% (n53) | +7.4% (n102) | +0.73 |
| 5 release-driven | pre | YES/NO | 70-85c | 28 | 56 | 47 v 43.2 | +7.4% (n56) | 20/28 | +10.9% (n29) / +3.7% (n27) | +5.7% (n52) | +0.73 |
| 5 release-driven | open | YES/NO | 15-30c | 30 | 134 | 11 v 29.5 | -70.4% (n134) | 4/30 | -74.3% (n74) / -65.6% (n60) | -76.1% (n131) | -1.42 |
| 5 release-driven | pre | YES/NO | 15-30c | 30 | 60 | 6 v 12.7 | -61.8% (n60) | 5/30 | -94.1% (n29) / -31.6% (n31) | -69.5% (n59) | -1.31 |
| 5 release-driven | open | YES/NO | 1-14c | 32 | 177 | 0 v 15.7 | -106.4% (n177) | 0/32 | -106.3% (n75) / -106.4% (n102) | -106.4% (n176) | -1.49 |
| 5 release-driven | pre | YES/NO | 1-14c | 29 | 116 | 1 v 8.4 | -98.7% (n116) | 1/29 | -106.5% (n55) / -91.6% (n61) | -106.5% (n110) | -1.25 |

## Overconfidence check (both cheap tails beat their price, like album sales and gas)
None. No ladder had cheap YES AND cheap NO (1-30c pooled) both winning more than priced. Every still-listing ladder shows the OPPOSITE shape: cheap rungs on both sides lose almost everything, and 70-85c favourites win at or above price. The tails are overpriced and the ladders are too wide, not too narrow.
- Release-driven cheap rungs 1-14c, open entry: 0 wins of 177 entries priced at 15.7 wins. Pre-release: 1 of 116 (priced 8.4). The conservative clustered z is only -1.5 because a week's rungs move together.
- The one ladder with a cheap tail far above price is US flight cancellations, YES 1-30c: 16 won v 2.7 priced. All 16 came from 2 weeks of disruption, its cheap NO lost, and the series is dormant.
- NJ gas cheap NO 1-30c: 20 v 18.1 (slightly above). Cheap YES: 4 v 15.2. One tail only, so no flag.

## Swing-exit robustness (fill needs >=25 contracts traded at or through the target)
- KXAAAGASWNJ yes 1-14c open 3x sturdy(>=25 ct) ROI +15% older -2% newer +34% ex-best-week -10% weeks+ 3 / 8
- KXAAAGASWNJ no 1-14c open 3x sturdy(>=25 ct) ROI +3% older -93% newer +56% ex-best-week -13% weeks+ 3 / 9
- KXAAAGASWNJ no 15-30c open 3x sturdy(>=25 ct) ROI +5% older -77% newer +127% ex-best-week -12% weeks+ 4 / 9
- KXJETFUEL no 1-14c open 3x sturdy(>=25 ct) ROI +28% older -106% newer +79% ex-best-week -106% weeks+ 1 / 3
- KXIMFTWEETS no 70-85c open 1.5x sturdy(>=25 ct) ROI -3% older -19% newer +17% ex-best-week -8% weeks+ 4 / 6

NJ gas cheap-rung 3x exits looked like +61% (YES 1-14c) and +20-25% (NO). With a 25-contract fill rule, every one of them goes negative after dropping the best week, and the older half fails. Many of the 3x prints were 1-5 contracts. Not real.

## Pre-release v open entry (release-driven series)
The ladder is NOT more mispriced just before the number.
- Pooled 70-85c favourites: pre-release +7.4% (47 v 43.2, 28 market-weeks) v open +8.8% (94 v 85.3, 24 market-weeks). About the same edge.
- Cheap rungs lose almost everything at both entry times (1-14c: 1/116 pre, 0/177 open).
- Per market:
  - Jobless claims NO 70-85c: the same at both times (+28% pre, +29% open). Pre-release found an entry in 8 weeks against 5 at open.
  - Mortgage YES 70-85c: +21% pre-release v +11% at open. The open entry fails the newer half (-14%).
  - EIA crude and SPR: too few in-band rungs at either time. SPR ladders sit almost entirely at 1-14c or 86-99c.

## Verdict per market
| Market | Status | Verdict |
|---|---|---|
| Initial jobless claims (KXJOBLESSCLAIMS) | listing | Cheap 1-14c rungs, both sides: 0 won / 22 at open and 1 / 35 pre-release. NO 70-85c favourite: 9/9 at open (5 weeks; newer half n=1) and **8/8 pre-release (8 weeks, +28%, halves +27% / +29%, ex-best-week +26%, z +1.54)**. YES 70-85c: +11% open, -39% pre, so the edge sits on the "claims come in under the upper rung" side. **Best candidate in the study.** |
| Continuing claims (KXCONTCLAIMS) | listing | Same shape. NO 70-85c at open 10/10 in 6 weeks (+27%), but 5 of the newer weeks had no entry (newer half n=1). Same Thursday release as initial claims, so it is not independent evidence. WATCH. |
| 30-yr mortgage (KX30YMORTW) | listing | Open entries: YES 70-85c +11%, but newer half -14%, so it fails. Pre-release YES 70-85c: 11/12, +21%, halves +33% / +10%, ex-best +19%, passes on 8 weeks. NO 70-85c pre: -16%. Thin; WATCH or a secondary candidate. |
| EIA crude inventories (KXEIACRUDEW) | listing | Few in-band rungs (1-5 weeks per cell). Favourites 70-85c won 25 of 26 across open and pre entries, but only in 2-3 weeks per cell, below the 5-week minimum. Nothing passes. Keep in the pooled release lane only. |
| SPR level (KXSPRLVL) | listing | The ladder is almost all near-certain. Cheap rungs 0 / 54 won; favourites almost never in band. Nothing. |
| NJ gas, AAA (KXAAAGASWNJ) | listing | NO 70-85c passes: 44 v 39.0, +11%, halves +7% / +27%, ex-best +5%, z +0.53. But YES 70-85c is -28%, so it looks like the Sep-Nov falling-price drift paying the "won't be above" side, not structure. Cheap-rung 3x swing does not survive the 25-contract rule. Weak; not recommended over national gas, which is already studied. |
| TSA check-ins (KXTSAW) | listing | Nothing passes. YES 15-30c is +46% on 3 wins but -10% without the best week. |
| Avocado (KXAMSAVO) | listing | <=3 weeks with entries in every cell. Nothing. |
| Gulf jet fuel (KXJETFUEL) | dormant since Jul 8 | 3 weeks with entries. NO cheap 3x swing comes from one week. Nothing. |
| US flight cancellations (KXUSFLYCAN) | dormant since Aug 14 | YES 15-30c 12/12 and 1-14c 4/4, all in 1-2 disruption weeks. A one-off, and the series is dormant. Nothing. |
| Fed tweets (KXFEDTWEETS) | dormant since Sep 17 | Range ladder. YES 1-14c +65% from 2 wins, newer half -106%. Nothing. |
| IMF tweets (KXIMFTWEETS) | dormant since Sep 17 | YES 1-14c technically passes (3 v 1.9, 5 weeks, ex-best +28%) on 3 wins. The series is dormant, so it is untradeable. NO 70-85c 1.5x swing fails the 25-contract rule. Nothing. |
| WEF tweets (KXWEFTWEETS) | dormant since Sep 17 | Nothing (NO 70-85c -52%). |

## Sandbox paper lane candidates
Everything that passes the bar is a 70-85c FAVOURITE on a release-driven ladder. All of them are thin: the conservative clustered z is <=1.54 everywhere, and the bigger cells have 5-8 weeks.
1. **Jobless claims NO 70-85c, pre-release (1-3h before the 8:30 ET Thursday print), hold.** 8 weeks, 8/8, +28%. Both halves positive, survives dropping the best week. This is the only cell that clears the bar cleanly on 8 weeks with entries in both halves.
2. Optional control/companion: the pooled "release favourite 70-85c, either side, pre-release, hold" over jobless + continuing claims + mortgage + EIA crude + SPR. 47 v 43.2, +7.4%, halves +10.9% / +3.7%, ex-best +5.7%, 28 market-weeks, z +0.73.

Caveats:
- Both are price-band-only selections. Under the "no blind selection" rule they are baselines unless a pre-registered filter is added (e.g. side = below the consensus rung).
- Continuing claims, mortgage pre-release and NJ gas NO fav also pass, but on a thin newer half, a single release shared with jobless, or a likely price drift. Keep them as WATCH, not lanes.

Follow-up idea, outside the asked bands: release-driven cheap rungs went 1 for 293 (open + pre). Selling them, i.e. buying the 86-99c side, is the mirror of this result and was not replayed here.

## Skipped series (fewer than 6 settled weeks, or no live KX ticker)
| Series | Settled KX events | Note |
|---|---|---|
| KXMBAAPPS (MBA mortgage apps) | 4 | started Oct 21; pre-release check impossible |
| KXTGAW (Treasury cash balance) | 5 | started mid-Oct |
| KXAIJOBLOSS (AI job losses) | 1 | Mar 20 only |
| TBILL | 0 | no events on the API |
| KXRUBLE | 0 | no events |
| KXFXPESO / KXPESO | 0 KX (1 legacy PESO- event each, 2022) | legacy only |
| KXCNY | 0 KX (1 legacy CNY-, 2022) | legacy only |
| KXFRM | 0 KX (132 legacy FRM-, to Jan 2024) | live mortgage ticker is KX30YMORTW (studied) |
| KXJOBLESS | 0 KX (69 legacy JOBLESS-, 2022) | live ticker is KXJOBLESSCLAIMS (studied) |
| KXOILW | 0 KX (15 legacy OILW-, 2022) | legacy only |
| AAA gas national, diesel weekly | — | already done, excluded by brief |

## Data gaps
- KXJOBLESSCLAIMS-26OCT01: no candles at all in the first 6h after open (the first quote came ~12h in), so no open entry that week. Oct 15 / Oct 22 opened with 89-90c spreads, and Oct 29 had no in-band rung, so jobless open-entry rows are concentrated in September. The pre-release entry covers all 10 weeks.
- One archived week per listing series (wk to Sep 2-4) came from historical endpoints. All jet fuel / flight cancellations weeks and 8 of 10 tweet weeks came from historical endpoints. Trade-print fills there use historical/trades. 0 trade-fetch gaps.
- No order-book depth in candles. The 25-contract rule is applied to swing fills only (cumulative traded contracts at or through the target), not to entries.
- Charts show the open-entry panels only. Pre-release results are in the table.
- Code and cache: /private/tmp/claude-501/-Users-oluwarotimialiu-Predictions--claude-worktrees-trusting-wozniak-d1a022/d8b8f17e-50da-409e-9962-fe20b5518683/scratchpad/econ_weekly/
