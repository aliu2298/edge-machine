"""One display name per lane version, the same on every page (2026-11-29).

A lane version is named by what it backs and the date its rule started, never by "v2": "Crypto favourite band, Yes 70–80 · from Nov 12"
and "Crypto favourite band, Yes 70–80 · from Oct 5" are two versions of one idea, and no two lanes share a name. The registered label, the
source id, the ledgers and the pair keys are untouched: this is the name a page prints, nothing a join reads (sandbox_sources.scoped_rule
applies it, so the Production, Sandbox and Daily Markets pages all print the same words).

`start` is the rule's own start date (its registration, or the day its fresh record began). `pair` is the Production pair key a lane's live
record is read under, where it differs from "<source>|<sport>".
"""
import datetime as dt

# source id -> (plain words, rule start date, section on the Daily Markets page)
LANES = {
    "crypto_fav_band_below": ("Crypto favourite band, No 70–80", "2026-10-18", "Crypto"),
    "crypto_fav_band": ("Crypto favourite band, Yes 70–80", "2026-10-05", "Crypto"),
    "crypto_fav_band_60": ("Crypto favourite band, Yes 60–70", "2026-10-18", "Crypto"),
    "crypto_fav_band_below_60": ("Crypto favourite band, No 60–70", "2026-10-18", "Crypto"),
    "crypto_fav_band_v2": ("Crypto favourite band, Yes 70–80", "2026-11-12", "Crypto"),
    "crypto_eth_fav_both": ("ETH favourite, both sides 60–80", "2026-10-20", "Crypto"),
    "crypto_sol_fav_both": ("SOL favourite, both sides 60–80", "2026-10-20", "Crypto"),
    "gas_week_cheap_no": ("AAA gas weekly, cheap NO 15–30c", "2026-10-27", "Commodities"),
    "gas_cheap_no": ("AAA gas daily, cheap NO 15–30c", "2026-10-27", "Commodities"),
    "wti_cheap_yes": ("WTI oil, cheap YES 15–30c", "2026-10-27", "Commodities"),
    "commod_fav_band": ("Commodities favourite band, Yes 70–80", "2026-10-08", "Commodities"),
    "commod_nc_yes": ("Commodities near-certain, Yes last hour", "2026-10-20", "Commodities"),
    "commod_nc_no": ("Commodities near-certain, No last hour", "2026-10-20", "Commodities"),
    "econ_nc_yes": ("Econ near-certain, Yes last hour", "2026-10-20", "Econ"),
    "econ_nc_no": ("Econ near-certain, No 3h", "2026-10-20", "Econ"),
    "econ_daily_fav_band": ("Econ favourite band, 3h", "2026-10-14", "Econ"),
    "finance_spx_nc_no": ("S&P near-certain, No 90–98¢ 3h", "2026-11-08", "Finance (S&P)"),
    "finance_no80_control": ("S&P No 3h · 80c · control", None, "Finance (S&P)"),
    "finance_no80_filtered": ("S&P No 3h · 80c · filtered", None, "Finance (S&P)"),
    "finance_no60_control": ("S&P No 3h · 60c · control", None, "Finance (S&P)"),
    "finance_no60_filtered": ("S&P No 3h · 60c · filtered", None, "Finance (S&P)"),
    "finance_daily_fav_band": ("S&P favourite band, 3h", "2026-10-14", "Finance (S&P)"),
    "climate_c1v2": ("Cold lean, daily highs", "2026-11-15", "Weather"),
    "climate_l1": ("Warm lean, daily lows", "2026-11-15", "Weather"),
    "sw15c2_10": ("S&P 500 opening sweep, 10c sell 3x", "2026-11-14", "15-Minute"),
    "swing15_s2": ("15-minute favourite at the start", "2026-11-09", "15-Minute"),
    "swing15_s3": ("15-minute favourite at 5 minutes left", "2026-11-09", "15-Minute"),
}
# A lane that went LIVE later than its paper rule started (2026-11-29): its name carries the live date, its paper record keeps `start`.
LIVE_FROM = {}                                   # the S&P 500 opening sweep (live Nov 18 – Dec 22) is back in the Sandbox: named from its rule start again
# A lane whose live record is an own-state lane read from its executor's public decisions (production_live), not an order-placing pair.
OWN_LIVE = {"sw15c2_10": "sp_sweep"}
# The Production pair a lane's live record is read under, where it is not "<source>|<the row's sport>".
PAIRS = {
    "crypto_fav_band_below": "crypto_fav_band_below|crypto_fav", "econ_nc_yes": "econ_nc_yes|econ_daily",
    "finance_spx_nc_no": "finance_spx_nc_no|finance_daily", "gas_week_cheap_no": "gas_week_cheap_no|gas_week",
}


def day(iso):
    d = dt.date.fromisoformat(str(iso)[:10])
    return f"{d:%b} {d.day}"


def display(source):
    """'Crypto favourite band, No 70–80 · from Oct 18', or None for a source with no registered name."""
    x = LANES.get(source)
    if x and x[1] is None:
        return x[0]                      # named by role, no date (the four S&P No 3h paper lanes, Olu's naming preference, 2026-12-03)
    return f"{x[0]} · from {day(LIVE_FROM.get(source) or x[1])}" if x else None


def start(source):
    x = LANES.get(source)
    return x[1] if x else None


def names():
    """Every display name; the test checks none repeats."""
    return [display(s) for s in LANES]
