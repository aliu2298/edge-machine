# Weekly v daily Kalshi ladders: bands, swing exits, daily-rule replays (research 2026-11-11)

Source: Kalshi public API. Weekly events: 9 settled weeks (wk to Sep 11 to wk to Nov 6) for Gold/Silver/Copper/Brent/Nat gas (the 10th, wk to Sep 4, is archived: 0 markets on the live endpoint); 10 settled weeks for WTI (wk to Sep 4 to Nov 6) and Diesel (Sep 7 to Nov 9). Open week (Nov 13 / Nov 16) entries are counted in "(open)" and kept out of every result.
Entry: first 1-min candle within 6h of open with a two-sided quote, spread <=10c, side's ask in band (YES ask, or NO ask = 1 - YES bid). One entry per rung, side and band. Taker fee 7% on entry, maker 1.75% on exit sells.
Exits: sell fills only on a TRADE print at/through the target >=60s after entry (markets/trades), targets capped at 98c. "2x printed" = winners / losers whose 2x target (favourites: +10c) printed.
Hold ROI = mean per-bet ROI (equal dollars). $/week/contract = summed hold profit / settled weeks, 1 contract per entry. Halves = older 4 / newer 5 weeks (9-week series) or 5 / 5.
Daily same band = the same bands replayed on the daily ladder (KXGOLDD etc.) in the same weekly windows, HOLD ONLY (no trade-print swing on the daily).
WTI weekly (KXWTIW) is a RANGE-BUCKET ladder, the daily KXWTI is an above-ladder: its daily column is not like for like.
RULE rows = the daily rules replayed on the weekly ladder's last day (hold): fav band YES 70-80c at 3.5-2h, near-certain 90-98c at 75-45m (Diesel: econ NO 85-95 at 3.5-2h; econ YES 90-98 found no entry). No 25-contract depth check (candles carry no depth).

| Market | Side | Band | n (open) | Weeks w/ entry | Won v priced | Hold ROI | Best swing exit (ROI) | 2x (fav: +10c) printed: winners / losers | Weeks + | Older / newer half hold | $/week/contract | Daily same band (hold, n) | Daily v weekly |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Gold | NO | 1-14c | 89 (9) | 9/9 | 5 v 6.1 | -47% | 3x -43% | 5/5 · 22/84 | 2/9 | -66% (n48) / -24% (n41) | -0.17 | -21% (n341, 21 v 25.4) | daily better |
| Gold | NO | 15-30c | 31 (4) | 9/9 | 12 v 6.8 | +72% | half2x/hold +54% | 11/12 · 8/19 | 4/9 | +65% (n13) / +77% (n18) | +0.54 | -23% (n157, 31 v 34.1) | weekly better |
| Gold | NO | 70-85c | 28 (3) | 9/9 | 25 v 21.9 | +13% | half2x/hold +13% | 18/25 · 0/3 | 8/9 | +26% (n13) / +2% (n15) | +0.30 | +11% (n136, 118 v 105.3) | weekly better |
| Gold | YES | 1-14c | 74 (8) | 9/9 | 4 v 5.2 | -45% | half2x/hold -60% | 4/4 · 8/70 | 1/9 | -107% (n36) / +13% (n38) | -0.17 | -69% (n328, 10 v 25.3) | weekly better |
| Gold | YES | 15-30c | 30 (3) | 9/9 | 4 v 6.6 | -38% | half2x/hold -42% | 4/4 · 5/26 | 1/9 | -105% (n14) / +22% (n16) | -0.33 | -61% (n147, 15 v 33.6) | weekly better |
| Gold | YES | 70-85c | 26 (3) | 9/9 | 17 v 20.3 | -17% | 1.5x -14% | 8/17 · 2/9 | 5/9 | -21% (n11) / -15% (n15) | -0.40 | -4% (n136, 104 v 106.5) | daily better |
| Gold | NO | RULE NC NO 90-98 @75-45m | 6 (1) | 6/9 | 6 v 5.8 | +4% | n/a (rule, hold) | — | 6/6 | +4% (n3) / +3% (n3) | +0.02 | — | — |
| Gold | YES | RULE NC YES 90-98 @75-45m | 5 (1) | 5/9 | 5 v 4.8 | +4% | n/a (rule, hold) | — | 5/5 | +3% (n3) / +7% (n2) | +0.02 | — | — |
| Gold | YES | RULE fav band YES 70-80 @3.5-2h | 7 (0) | 7/9 | 7 v 5.2 | +33% | n/a (rule, hold) | — | 7/7 | +35% (n3) / +33% (n4) | +0.19 | — | — |
| Silver | NO | 1-14c | 50 (4) | 9/9 | 5 v 3.3 | -9% | half2x/hold -36% | 5/5 · 6/45 | 4/9 | -79% (n28) / +80% (n22) | +0.16 | +9% (n331, 29 v 24.9) | daily better |
| Silver | NO | 15-30c | 14 (2) | 9/9 | 7 v 3.0 | +138% | half2x/hold +86% | 5/7 · 1/7 | 4/9 | +102% (n5) / +159% (n9) | +0.42 | +1% (n153, 37 v 33.5) | weekly better |
| Silver | NO | 70-85c | 15 (1) | 9/9 | 13 v 11.8 | +8% | +10c +9% | 8/13 · 1/2 | 7/9 | +2% (n6) / +12% (n9) | +0.11 | +17% (n134, 123 v 103.7) | daily better |
| Silver | YES | 1-14c | 42 (4) | 9/9 | 0 v 3.2 | -106% | 2x -69% | 0/0 · 8/42 | 0/9 | -106% (n21) / -106% (n21) | -0.37 | -86% (n326, 6 v 25.2) | daily better |
| Silver | YES | 15-30c | 16 (2) | 9/9 | 2 v 3.6 | -62% | 3x -49% | 2/2 · 2/14 | 2/9 | -58% (n7) / -66% (n9) | -0.20 | -84% (n150, 8 v 34.0) | weekly better |
| Silver | YES | 70-85c | 14 (1) | 9/9 | 7 v 10.9 | -37% | +10c -12% | 5/7 · 4/7 | 4/9 | -17% (n6) / -52% (n8) | -0.45 | -8% (n143, 105 v 111.9) | daily better |
| Silver | NO | RULE NC NO 90-98 @75-45m | 5 (1) | 5/9 | 5 v 4.8 | +3% | n/a (rule, hold) | — | 5/5 | +4% (n4) / +2% (n1) | +0.02 | — | — |
| Silver | YES | RULE NC YES 90-98 @75-45m | 4 (1) | 4/9 | 4 v 3.8 | +6% | n/a (rule, hold) | — | 4/4 | +6% (n4) / — (n0) | +0.02 | — | — |
| Silver | YES | RULE fav band YES 70-80 @3.5-2h | 5 (1) | 5/9 | 3 v 3.8 | -22% | n/a (rule, hold) | — | 3/5 | +30% (n2) / -56% (n3) | -0.09 | — | — |
| Copper | NO | 1-14c | 30 (11) | 6/9 | 0 v 2.7 | -106% | 2x -54% | 0/0 · 8/30 | 0/6 | -106% (n14) / -106% (n16) | -0.31 | -6% (n96, 10 v 7.9) | daily better |
| Copper | NO | 15-30c | 39 (3) | 9/9 | 8 v 8.1 | -3% | half2x/hold -10% | 7/8 · 9/31 | 2/9 | +13% (n18) / -17% (n21) | -0.06 | +45% (n77, 24 v 17.2) | daily better |
| Copper | NO | 70-85c | 40 (4) | 9/9 | 33 v 31.1 | +4% | +10c +8% | 19/33 · 4/7 | 7/9 | -0% (n20) / +9% (n20) | +0.15 | -4% (n129, 99 v 100.8) | weekly better |
| Copper | YES | 1-14c | 118 (0) | 9/9 | 0 v 9.2 | -106% | 1.5x -76% | 0/0 · 15/118 | 0/9 | -106% (n60) / -106% (n58) | -1.09 | -101% (n394, 3 v 28.0) | daily better |
| Copper | YES | 15-30c | 46 (4) | 9/9 | 5 v 9.6 | -60% | 2x -32% | 5/5 · 12/41 | 2/9 | -49% (n23) / -72% (n23) | -0.56 | -27% (n150, 28 v 33.1) | daily better |
| Copper | YES | 70-85c | 36 (4) | 9/9 | 29 v 28.5 | +0% | half2x/hold -0% | 17/29 · 0/7 | 7/9 | -9% (n15) / +7% (n21) | +0.01 | -16% (n74, 49 v 57.6) | weekly better |
| Copper | NO | RULE NC NO 90-98 @75-45m | 5 (1) | 5/9 | 4 v 4.7 | -16% | n/a (rule, hold) | — | 4/5 | +2% (n1) / -20% (n4) | -0.08 | — | — |
| Copper | YES | RULE NC YES 90-98 @75-45m | 9 (1) | 9/9 | 9 v 8.8 | +2% | n/a (rule, hold) | — | 9/9 | +3% (n4) / +2% (n5) | +0.02 | — | — |
| Copper | YES | RULE fav band YES 70-80 @3.5-2h | 9 (1) | 9/9 | 9 v 6.7 | +33% | n/a (rule, hold) | — | 9/9 | +33% (n4) / +34% (n5) | +0.25 | — | — |
| Brent | NO | 1-14c | 49 (5) | 9/9 | 4 v 3.4 | +7% | half2x/hold -14% | 4/4 · 14/45 | 1/9 | -107% (n24) / +115% (n25) | +0.05 | -46% (n123, 10 v 14.5) | weekly better |
| Brent | NO | 15-30c | 20 (2) | 9/9 | 2 v 4.3 | -61% | 1.5x -9% | 2/2 · 7/18 | 1/9 | -105% (n10) / -16% (n10) | -0.28 | -10% (n200, 44 v 45.2) | daily better |
| Brent | NO | 70-85c | 23 (2) | 9/9 | 19 v 18.3 | +2% | +10c +11% | 19/19 · 4/4 | 6/9 | +10% (n10) / -5% (n13) | +0.05 | +6% (n202, 168 v 155.9) | daily better |
| Brent | YES | 1-14c | 54 (7) | 9/9 | 0 v 3.6 | -107% | 3x -2% | 0/0 · 25/54 | 0/9 | -107% (n29) / -106% (n25) | -0.43 | -64% (n109, 6 v 13.7) | daily better |
| Brent | YES | 15-30c | 25 (3) | 9/9 | 3 v 5.2 | -59% | 1.5x -17% | 3/3 · 4/22 | 3/9 | -74% (n12) / -46% (n13) | -0.28 | -39% (n207, 33 v 47.8) | daily better |
| Brent | YES | 70-85c | 22 (2) | 9/9 | 18 v 17.0 | +4% | +20c +5% | 18/18 · 1/4 | 7/9 | +14% (n10) / -3% (n12) | +0.09 | -4% (n196, 148 v 152.4) | weekly better |
| Brent | NO | RULE NC NO 90-98 @75-45m | 9 (1) | 9/9 | 9 v 8.5 | +6% | n/a (rule, hold) | — | 9/9 | +6% (n4) / +5% (n5) | +0.05 | — | — |
| Brent | YES | RULE NC YES 90-98 @75-45m | 7 (1) | 7/9 | 7 v 6.5 | +7% | n/a (rule, hold) | — | 7/7 | +8% (n4) / +5% (n3) | +0.05 | — | — |
| Brent | YES | RULE fav band YES 70-80 @3.5-2h | 8 (1) | 8/9 | 6 v 5.8 | +2% | n/a (rule, hold) | — | 6/8 | +39% (n3) / -20% (n5) | +0.01 | — | — |
| WTI | YES | 1-14c | 209 (25) | 10/10 | 7 v 16.1 | -59% | 1.5x -46% | 7/7 · 55/202 | 0/10 | -63% (n103) / -56% (n106) | -1.01 | -38% (n299, 20 v 26.4) | daily better |
| WTI | YES | 15-30c | 5 (0) | 2/10 | 0 v 0.8 | -106% | 3x +13% | 0/0 · 3/5 | 0/2 | — (n0) / -106% (n5) | -0.08 | +7% (n259, 67 v 57.1) | daily better |
| Nat gas | NO | 1-14c | 43 (6) | 9/9 | 1 v 2.7 | -90% | 3x -52% | 1/1 · 8/42 | 1/9 | -107% (n27) / -62% (n16) | -0.20 | -106% (n109, 0 v 8.0) | weekly better |
| Nat gas | NO | 15-30c | 12 (3) | 8/9 | 4 v 2.7 | +48% | 3x +19% | 4/4 · 1/8 | 3/8 | +3% (n4) / +71% (n8) | +0.12 | -91% (n97, 4 v 23.8) | weekly better |
| Nat gas | NO | 70-85c | 15 (4) | 8/9 | 10 v 11.8 | -18% | +20c -10% | 4/10 · 1/5 | 4/8 | -39% (n4) / -10% (n11) | -0.22 | -20% (n121, 72 v 88.0) | weekly better |
| Nat gas | YES | 1-14c | 44 (5) | 9/9 | 1 v 3.1 | -88% | 1.5x -56% | 1/1 · 8/43 | 1/9 | -106% (n17) / -76% (n27) | -0.25 | -106% (n25, 0 v 2.2) | weekly better |
| Nat gas | YES | 15-30c | 15 (3) | 8/9 | 4 v 3.3 | +21% | 3x +54% | 4/4 · 4/11 | 3/8 | +51% (n4) / +10% (n11) | +0.06 | +14% (n76, 26 v 21.7) | weekly better |
| Nat gas | YES | 70-85c | 11 (3) | 8/9 | 8 v 8.7 | -11% | +10c -9% | 7/8 · 1/3 | 5/8 | -9% (n4) / -12% (n7) | -0.09 | +10% (n124, 104 v 92.7) | daily better |
| Nat gas | NO | RULE NC NO 90-98 @75-45m | 4 (1) | 4/9 | 4 v 3.8 | +4% | n/a (rule, hold) | — | 4/4 | +2% (n1) / +5% (n3) | +0.02 | — | — |
| Nat gas | YES | RULE NC YES 90-98 @75-45m | 2 (1) | 2/9 | 2 v 1.9 | +3% | n/a (rule, hold) | — | 2/2 | +5% (n1) / +2% (n1) | +0.01 | — | — |
| Nat gas | YES | RULE fav band YES 70-80 @3.5-2h | 4 (0) | 4/9 | 4 v 3.0 | +33% | n/a (rule, hold) | — | 4/4 | +34% (n3) / +32% (n1) | +0.11 | — | — |
| Diesel | NO | 1-14c | 76 (1) | 10/10 | 8 v 6.2 | -10% | 3x +18% | 8/8 · 29/68 | 3/10 | -19% (n44) / +3% (n32) | +0.14 | -91% (n274, 5 v 18.4) | weekly better |
| Diesel | NO | 15-30c | 53 (2) | 10/10 | 15 v 11.4 | +21% | 3x +18% | 15/15 · 15/38 | 4/10 | +36% (n30) / +2% (n23) | +0.30 | -35% (n92, 15 v 20.0) | weekly better |
| Diesel | NO | 70-85c | 41 (4) | 10/10 | 31 v 31.7 | -4% | +20c -2% | 31/31 · 3/10 | 6/10 | -33% (n17) / +17% (n24) | -0.12 | +8% (n101, 86 v 78.5) | daily better |
| Diesel | YES | 1-14c | 50 (15) | 9/10 | 9 v 4.3 | +102% | half2x/hold +66% | 6/9 · 15/41 | 2/9 | +508% (n17) / -106% (n33) | +0.44 | -89% (n277, 4 v 19.6) | weekly better |
| Diesel | YES | 15-30c | 51 (4) | 10/10 | 10 v 11.1 | -20% | 2x +1% | 7/10 · 13/41 | 3/10 | +113% (n20) / -106% (n31) | -0.17 | -53% (n111, 13 v 25.0) | weekly better |
| Diesel | YES | 70-85c | 42 (2) | 10/10 | 27 v 32.9 | -19% | half2x/hold -20% | 26/27 · 0/15 | 6/10 | -31% (n23) / -6% (n19) | -0.64 | -2% (n83, 65 v 64.9) | daily better |
| Diesel | NO | RULE NC NO 85-95 @3.5-2h | 4 (1) | 4/10 | 4 v 3.8 | +6% | n/a (rule, hold) | — | 4/4 | +5% (n2) / +6% (n2) | +0.02 | — | — |
| Diesel | YES | RULE fav band YES 70-80 @3.5-2h | 0 (1) | – | – | – | – | – | – | – | – | – | – |

### Pooled across the six above-ladders (Gold, Silver, Copper, Brent, Nat gas, Diesel; WTI weekly is a range-bucket ladder, kept out)

| Side | Band | n | Weeks (market-weeks) | Won v priced | Hold | 1.5x | 2x | 3x | half 2x/hold | +10c | +20c | Market-weeks + | Older / newer half hold |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| YES | 1-14c | 382 | 54 | 14 v 28.6 | -65% | -54% | -53% | -51% | -59% | — | — | 4/54 | -48% (n180) / -80% (n202) |
| YES | 15-30c | 183 | 54 | 28 v 39.5 | -39% | -29% | -27% | -31% | -33% | — | — | 14/54 | -18% (n80) / -55% (n103) |
| YES | 70-85c | 151 | 54 | 106 v 118.2 | -12% | -12% | -12% | -12% | -12% | -14% | -12% | 34/54 | -15% (n69) / -9% (n82) |
| NO | 1-14c | 337 | 52 | 23 v 24.4 | -36% | -52% | -42% | -31% | -39% | — | — | 11/52 | -71% (n185) / +7% (n152) |
| NO | 15-30c | 169 | 54 | 48 v 36.3 | +27% | -9% | +4% | +9% | +16% | — | — | 18/54 | +21% (n80) / +33% (n89) |
| NO | 70-85c | 162 | 54 | 131 v 126.7 | +2% | +1% | +1% | +1% | +2% | +1% | +3% | 38/54 | -4% (n70) / +6% (n92) |

### Daily rules replayed on the weekly ladder's last day, pooled (Gold, Silver, Copper, Brent, Nat gas, Diesel)

| Rule | n | Won v priced | Hold ROI | Older half | Newer half | Calendar weeks + |
|---|---|---|---|---|---|---|
| Fav band YES 70-80c, 3.5-2h | 33 | 29 v 24.4 | +17.5% | 15/15 +34.2% | 14/18 +3.5% | 6/9 |
| Near-certain YES 90-98c, 75-45m | 27 | 27 v 25.8 | +4.4% | 16/16 +5.0% | 11/11 +3.6% | 9/9 |
| Near-certain NO 90-98c (diesel 85-95c) | 33 | 32 v 31.5 | +1.6% | 15/15 +4.3% | 17/18 -0.7% | 12/13 |

### Current DAILY-rule records over the same span (repo ledgers, settled bets)

| Market | commod_fav_band | commod_nc_yes | commod_nc_no |
|---|---|---|---|
| Gold | 5/6, priced 4.5, +9.8% | 8/8, 7.5, +5.8% | 8/8, 7.5, +5.6% |
| Silver | 8/10, 7.6, +3.3% | 7/7, 6.6, +5.2% | 7/7, 6.7, +3.8% |
| Copper | none | 1/1 +1.9% | 1/1 +3.9% |
| Brent | 12/14, 10.5, +13.3% | 5/5, 4.8, +3.1% | 7/7, 6.7, +4.2% |
| WTI | 18/21, 15.8, +12.0% | 10/10, 9.3, +7.2% | 13/14, 13.1, -1.0% |
| Nat gas | 7/7, 5.2, +31.9% | 6/6, 5.7, +5.7% | 6/6, 5.6, +6.6% |
| Diesel | econ_nc_yes 5/5, 4.8, +4.5% | econ_nc_no 9/10, 9.0, -1.3% | |
