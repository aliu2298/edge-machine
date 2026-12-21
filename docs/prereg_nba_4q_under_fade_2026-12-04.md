# Pre-registration: Fade · 4Q under · filtered (2026-12-04)

Lane id `qlines_fade_qlines_4Q_under`. Paper only. Written and committed before its first entry.

**Why it starts.** On Dec 4 the three 4Q under filtered rules (`qlines_4Q_under`, `nba_qlines_v2_4Q_under_cushion`,
`nba_qlines_v2_4Q_under_value`) retired with their final records. The 90% filter picked worse than every game and missed the
90% hit bar. On the 16 games the filtered rule picked before Dec 5, the opposite side would have gone 6–10. That figure is
in-sample. It is the reason this lane exists and is never part of its record.

**The rule.**
- **Games:** every game the 4Q under filtered rule (`qlines_4Q_under`) would still pick. Its gate and rung choice run unchanged; it just logs nothing of its own.
- **Bet:** YES on the exact contract that rule would have bought NO on, at the YES ask.
- **Gates:** the same read window (15 to 40 minutes before the tip) and the same 5c spread gate as every Club 90 lane.
- **Holding and costs:** held to settlement, Kalshi taker fee, one contract a pick.
- **One row:** the cushion and value versions pick the same games, so only this fade exists.

**Control (inside the row):** the every-game 4Q over (`qlines_4Q_over_blind`), on the same nights, from Dec 5.

**Record:** fresh from the night of 2026-12-05 (ET). Read at 10 settled; decide at 30.

**Unchanged:** the 4Q under every-game control keeps running. Open picks of the retired rules still settle.
