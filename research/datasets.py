"""
Audited historical reference datasets and deterministic Shmita / calendar math.

Includes:
  - 99-year S&P 500 Total Return & 3-Month T-Bill series (1928-2026, NYU Stern / Slickcharts)
  - 14 Shmita cycles (1931-2022) + 12 Rosh Hashanah-to-Rosh Hashanah cycles (1944-2022)
  - Exact 1 Tishrei (Rosh Hashanah) Gregorian date lookup (1958-2035, Hebrew yrs 5719-5796)
  - 9-Market Global Shmita Matrix (US, UK, Germany, Japan, HK, India, Israel, Gold, Bitcoin)
  - Structural U.S. Retail vs. Institutional Market Share series (2007-2026)
  - Event Shock & Wild-Goose Impact Graph scenarios
"""

from __future__ import annotations

import math
from bisect import bisect_right
from datetime import date

# ── 1. 99-Year S&P 500 Total Returns & 3-Month T-Bill Yields (1928–2026) ─────

SP500_ANNUAL_TR: dict[int, float] = {
    1928: 0.4381, 1929: -0.0830, 1930: -0.2512, 1931: -0.4384, 1932: -0.0864,
    1933: 0.4998, 1934: -0.0119, 1935: 0.4674, 1936: 0.3194, 1937: -0.3534,
    1938: 0.2928, 1939: -0.0110, 1940: -0.1067, 1941: -0.1277, 1942: 0.1917,
    1943: 0.2506, 1944: 0.1903, 1945: 0.3582, 1946: -0.0843, 1947: 0.0520,
    1948: 0.0570, 1949: 0.1830, 1950: 0.3081, 1951: 0.2368, 1952: 0.1815,
    1953: -0.0121, 1954: 0.5256, 1955: 0.3260, 1956: 0.0744, 1957: -0.1046,
    1958: 0.4372, 1959: 0.1206, 1960: 0.0034, 1961: 0.2664, 1962: -0.0881,
    1963: 0.2261, 1964: 0.1642, 1965: 0.1240, 1966: -0.0997, 1967: 0.2380,
    1968: 0.1081, 1969: -0.0824, 1970: 0.0356, 1971: 0.1422, 1972: 0.1876,
    1973: -0.1431, 1974: -0.2590, 1975: 0.3700, 1976: 0.2383, 1977: -0.0698,
    1978: 0.0651, 1979: 0.1852, 1980: 0.3174, 1981: -0.0470, 1982: 0.2042,
    1983: 0.2234, 1984: 0.0615, 1985: 0.3124, 1986: 0.1849, 1987: 0.0581,
    1988: 0.1654, 1989: 0.3148, 1990: -0.0306, 1991: 0.3023, 1992: 0.0749,
    1993: 0.0997, 1994: 0.0133, 1995: 0.3720, 1996: 0.2268, 1997: 0.3310,
    1998: 0.2834, 1999: 0.2089, 2000: -0.0903, 2001: -0.1185, 2002: -0.2197,
    2003: 0.2836, 2004: 0.1074, 2005: 0.0483, 2006: 0.1561, 2007: 0.0548,
    2008: -0.3655, 2009: 0.2594, 2010: 0.1482, 2011: 0.0210, 2012: 0.1589,
    2013: 0.3215, 2014: 0.1352, 2015: 0.0138, 2016: 0.1177, 2017: 0.2161,
    2018: -0.0423, 2019: 0.3121, 2020: 0.1802, 2021: 0.2871, 2022: -0.1811,
    2023: 0.2629, 2024: 0.2502, 2025: 0.1788, 2026: 0.0980,
}

TBILL_ANNUAL: dict[int, float] = {
    1928: 0.0308, 1929: 0.0316, 1930: 0.0455, 1931: 0.0231, 1932: 0.0107,
    1933: 0.0096, 1934: 0.0028, 1935: 0.0017, 1936: 0.0017, 1937: 0.0028,
    1938: 0.0007, 1939: 0.0005, 1940: 0.0004, 1941: 0.0013, 1942: 0.0034,
    1943: 0.0038, 1944: 0.0038, 1945: 0.0038, 1946: 0.0038, 1947: 0.0060,
    1948: 0.0105, 1949: 0.0112, 1950: 0.0120, 1951: 0.0152, 1952: 0.0172,
    1953: 0.0189, 1954: 0.0094, 1955: 0.0172, 1956: 0.0262, 1957: 0.0322,
    1958: 0.0177, 1959: 0.0339, 1960: 0.0291, 1961: 0.0235, 1962: 0.0277,
    1963: 0.0316, 1964: 0.0355, 1965: 0.0395, 1966: 0.0486, 1967: 0.0433,
    1968: 0.0526, 1969: 0.0656, 1970: 0.0644, 1971: 0.0434, 1972: 0.0407,
    1973: 0.0704, 1974: 0.0778, 1975: 0.0579, 1976: 0.0498, 1977: 0.0526,
    1978: 0.0718, 1979: 0.1005, 1980: 0.1139, 1981: 0.1404, 1982: 0.1060,
    1983: 0.0862, 1984: 0.0954, 1985: 0.0747, 1986: 0.0597, 1987: 0.0578,
    1988: 0.0667, 1989: 0.0811, 1990: 0.0750, 1991: 0.0538, 1992: 0.0343,
    1993: 0.0300, 1994: 0.0425, 1995: 0.0549, 1996: 0.0501, 1997: 0.0506,
    1998: 0.0478, 1999: 0.0464, 2000: 0.0582, 2001: 0.0340, 2002: 0.0161,
    2003: 0.0101, 2004: 0.0137, 2005: 0.0315, 2006: 0.0473, 2007: 0.0436,
    2008: 0.0137, 2009: 0.0015, 2010: 0.0014, 2011: 0.0005, 2012: 0.0009,
    2013: 0.0006, 2014: 0.0003, 2015: 0.0005, 2016: 0.0032, 2017: 0.0093,
    2018: 0.0194, 2019: 0.0206, 2020: 0.0035, 2021: 0.0005, 2022: 0.0202,
    2023: 0.0507, 2024: 0.0497, 2025: 0.0407, 2026: 0.0445,
}

SHMITA_CYCLES_99YR: list[dict] = [
    {"year": 1931, "heb": 5691, "context": "Great Depression Banking Collapse"},
    {"year": 1938, "heb": 5698, "context": "Post-1937 Recession Rebound"},
    {"year": 1945, "heb": 5705, "context": "WWII End Economic Boom"},
    {"year": 1952, "heb": 5712, "context": "Korean War Expansion"},
    {"year": 1959, "heb": 5719, "context": "Post-1958 Bull Recovery"},
    {"year": 1966, "heb": 5726, "context": "1966 Credit Crunch & Vietnam Inflation"},
    {"year": 1973, "heb": 5733, "context": "OPEC Oil Embargo & Stagflation"},
    {"year": 1980, "heb": 5740, "context": "Volcker Inflation Rally"},
    {"year": 1987, "heb": 5747, "context": "Black Monday Crash (Finished Year Green)"},
    {"year": 1994, "heb": 5754, "context": "1994 Bond Massacre / Fed Rate Hikes"},
    {"year": 2001, "heb": 5761, "context": "Dot-Com Bust & 9/11 Shock"},
    {"year": 2008, "heb": 5768, "context": "Global Financial Crisis / Lehman Collapse"},
    {"year": 2015, "heb": 5775, "context": "China Devaluation & Oil Slump"},
    {"year": 2022, "heb": 5782, "context": "Inflation Surge & Fed Tightening Bear"},
]

ROSH_HASHANAH_12_CYCLES: list[dict] = [
    {"cycle": "1944-45", "heb": 5705, "pre_pct": 3.7, "shmita_pct": 26.3, "post_pct": -4.0, "peak": "Sep 1945", "trough": "Sep 1946", "dd_pct": -9.0, "event": "Post-WWII Transition"},
    {"cycle": "1951-52", "heb": 5712, "pre_pct": 25.0, "shmita_pct": 5.6, "post_pct": -3.7, "peak": "Aug 1952", "trough": "Aug 1953", "dd_pct": -8.7, "event": "Post-Korean War Slowdown"},
    {"cycle": "1958-59", "heb": 5719, "pre_pct": 12.9, "shmita_pct": 17.9, "post_pct": -4.6, "peak": "Aug 1959", "trough": "Mar 1960", "dd_pct": -11.9, "event": "1960 Recession"},
    {"cycle": "1965-66", "heb": 5726, "pre_pct": 8.8, "shmita_pct": -12.1, "post_pct": 21.9, "peak": "Feb 1966", "trough": "Oct 1966", "dd_pct": -23.7, "event": "1966 Credit Crunch"},
    {"cycle": "1972-73", "heb": 5733, "pre_pct": 10.2, "shmita_pct": -1.2, "post_pct": -39.1, "peak": "Jan 1973", "trough": "Sep 1974", "dd_pct": -47.3, "event": "OPEC Oil Crisis & Stagflation"},
    {"cycle": "1979-80", "heb": 5740, "pre_pct": 7.7, "shmita_pct": 13.0, "post_pct": -7.4, "peak": "Aug 1980", "trough": "Sep 1981", "dd_pct": -13.8, "event": "Volcker Rate Hikes / Early 80s Recession"},
    {"cycle": "1986-87", "heb": 5747, "pre_pct": 27.8, "shmita_pct": 37.4, "post_pct": -16.9, "peak": "Aug 1987", "trough": "Oct 1987", "dd_pct": -35.9, "event": "Black Monday Crash (Oct 19, 1987)"},
    {"cycle": "1993-94", "heb": 5754, "pre_pct": 11.4, "shmita_pct": 2.0, "post_pct": 23.5, "peak": "Jan 1994", "trough": "Apr 1994", "dd_pct": -9.7, "event": "1994 Bond Market Massacre"},
    {"cycle": "2000-01", "heb": 5761, "pre_pct": 6.3, "shmita_pct": -27.7, "post_pct": -13.9, "peak": "Mar 2000", "trough": "Jul 2002", "dd_pct": -50.0, "event": "Dot-Com Bubble Burst & 9/11"},
    {"cycle": "2007-08", "heb": 5768, "pre_pct": 11.9, "shmita_pct": -24.8, "post_pct": -3.4, "peak": "Oct 2007", "trough": "Mar 2009", "dd_pct": -57.7, "event": "Global Financial Crisis / Lehman"},
    {"cycle": "2014-15", "heb": 5775, "pre_pct": 20.9, "shmita_pct": -1.9, "post_pct": 10.6, "peak": "May 2015", "trough": "Feb 2016", "dd_pct": -15.2, "event": "China Devaluation & Oil Crash"},
    {"cycle": "2021-22", "heb": 5782, "pre_pct": 36.6, "shmita_pct": -18.6, "post_pct": 20.5, "peak": "Jan 2022", "trough": "Oct 2022", "dd_pct": -27.5, "event": "Inflation Surge & Fed Tightening Bear"},
]

CYCLE_ROADMAP_2025_2030: list[dict] = [
    {"cycle_year": 4, "heb": 5786, "window": "Sep 23, 2025 – Sep 11, 2026", "hist_avg_pct": 5.5, "status": "Completed"},
    {"cycle_year": 5, "heb": 5787, "window": "Sep 12, 2026 – Oct 1, 2027", "hist_avg_pct": 14.1, "status": "Current Window"},
    {"cycle_year": 6, "heb": 5788, "window": "Oct 2, 2027 – Sep 20, 2028", "hist_avg_pct": 15.3, "status": "Pre-Shmita Year"},
    {"cycle_year": 7, "heb": 5789, "window": "Sep 21, 2028 – Sep 9, 2029", "hist_avg_pct": 1.3, "status": "Next Shmita Year"},
    {"cycle_year": 1, "heb": 5790, "window": "Sep 10, 2029 – Sep 27, 2030", "hist_avg_pct": -1.9, "status": "Post-Shmita Year 1"},
]

# 1 Tishrei (Rosh Hashanah) Gregorian dates: Hebrew year % 7 == 0 => Shmita year
ROSH_HASHANAH_TABLE: dict[int, str] = {
    5719: "1958-09-15", 5720: "1959-10-03", 5721: "1960-09-22", 5722: "1961-09-11",
    5723: "1962-09-29", 5724: "1963-09-19", 5725: "1964-09-07", 5726: "1965-09-27",
    5727: "1966-09-15", 5728: "1967-10-05", 5729: "1968-09-23", 5730: "1969-09-13",
    5731: "1970-10-01", 5732: "1971-09-20", 5733: "1972-09-09", 5734: "1973-09-27",
    5735: "1974-09-17", 5736: "1975-09-06", 5737: "1976-09-25", 5738: "1977-09-13",
    5739: "1978-10-02", 5740: "1979-09-22", 5741: "1980-09-11", 5742: "1981-09-29",
    5743: "1982-09-18", 5744: "1983-09-08", 5745: "1984-09-27", 5746: "1985-09-16",
    5747: "1986-10-04", 5748: "1987-09-24", 5749: "1988-09-12", 5750: "1989-09-30",
    5751: "1990-09-20", 5752: "1991-09-09", 5753: "1992-09-28", 5754: "1993-09-16",
    5755: "1994-09-06", 5756: "1995-09-25", 5757: "1996-09-14", 5758: "1997-10-02",
    5759: "1998-09-21", 5760: "1999-09-11", 5761: "2000-09-30", 5762: "2001-09-18",
    5763: "2002-09-07", 5764: "2003-09-27", 5765: "2004-09-16", 5766: "2005-10-04",
    5767: "2006-09-23", 5768: "2007-09-13", 5769: "2008-09-30", 5770: "2009-09-19",
    5771: "2010-09-09", 5772: "2011-09-29", 5773: "2012-09-17", 5774: "2013-09-05",
    5775: "2014-09-25", 5776: "2015-09-14", 5777: "2016-10-03", 5778: "2017-09-21",
    5779: "2018-09-10", 5780: "2019-09-30", 5781: "2020-09-19", 5782: "2021-09-07",
    5783: "2022-09-26", 5784: "2023-09-16", 5785: "2024-10-03", 5786: "2025-09-23",
    5787: "2026-09-12", 5788: "2027-10-02", 5789: "2028-09-21", 5790: "2029-09-10",
    5791: "2030-09-28", 5792: "2031-09-18", 5793: "2032-09-06", 5794: "2033-09-24",
    5795: "2034-09-14", 5796: "2035-10-04",
}

# ── 2. Global 9-Market Multi-Asset Shmita Matrix (1972–2022) ─────────────────

GLOBAL_CYCLES: list[str] = [
    "1972-73", "1979-80", "1986-87", "1993-94", "2000-01", "2007-08", "2014-15", "2021-22"
]

GLOBAL_9_MARKETS: list[dict] = [
    {
        "id": "sp500", "name": "US — S&P 500", "short": "S&P 500", "region": "North America", "asset_class": "Equities",
        "cycles": {
            "1972-73": {"pre": 15.6, "shmita": -17.4, "post": -29.7, "dd": -48.2, "driver": "Oil embargo & stagflation"},
            "1979-80": {"pre": 12.3, "shmita": 25.8, "post": -9.7, "dd": -27.1, "driver": "Volcker rate shock"},
            "1986-87": {"pre": 14.6, "shmita": 2.0, "post": 12.4, "dd": -33.5, "driver": "Black Monday crash"},
            "1993-94": {"pre": 7.1, "shmita": -1.5, "post": 34.1, "dd": -8.9, "driver": "1994 Bond Massacre / Fed hikes"},
            "2000-01": {"pre": -10.1, "shmita": -13.0, "post": -23.4, "dd": -49.1, "driver": "Dot-com bust & 9/11"},
            "2007-08": {"pre": 3.5, "shmita": -38.5, "post": 23.5, "dd": -56.8, "driver": "Global Financial Crisis"},
            "2014-15": {"pre": 11.4, "shmita": -0.7, "post": 9.5, "dd": -14.2, "driver": "China devaluation & oil crash"},
            "2021-22": {"pre": 26.9, "shmita": -19.4, "post": 24.2, "dd": -25.4, "driver": "Global inflation & rate hikes"},
        },
    },
    {
        "id": "ftse", "name": "UK — FTSE 100", "short": "FTSE 100", "region": "Europe", "asset_class": "Equities",
        "cycles": {
            "1986-87": {"pre": 18.9, "shmita": 2.1, "post": 4.6, "dd": -34.0, "driver": "Black Monday global contagion"},
            "1993-94": {"pre": 20.1, "shmita": -10.3, "post": 20.3, "dd": -16.5, "driver": "Global bond sell-off"},
            "2000-01": {"pre": -10.2, "shmita": -16.2, "post": -24.5, "dd": -52.6, "driver": "Tech bust & European slowdown"},
            "2007-08": {"pre": 3.8, "shmita": -31.3, "post": 22.1, "dd": -47.8, "driver": "UK banking crisis & GFC"},
            "2014-15": {"pre": -2.7, "shmita": -4.9, "post": 14.4, "dd": -22.0, "driver": "Commodity slump & Brexit jitters"},
            "2021-22": {"pre": 14.3, "shmita": 0.9, "post": 3.8, "dd": -11.5, "driver": "Energy/commodity tilt cushioned index"},
        },
    },
    {
        "id": "dax", "name": "Germany — DAX", "short": "DAX", "region": "Europe", "asset_class": "Equities",
        "cycles": {
            "1993-94": {"pre": 46.7, "shmita": -7.1, "post": 7.0, "dd": -15.4, "driver": "European bond repricing"},
            "2000-01": {"pre": -7.5, "shmita": -19.8, "post": -43.9, "dd": -72.7, "driver": "Neuer Markt & dot-com collapse"},
            "2007-08": {"pre": 22.3, "shmita": -40.4, "post": 23.8, "dd": -54.8, "driver": "Global Financial Crisis"},
            "2014-15": {"pre": 2.7, "shmita": 9.6, "post": 6.9, "dd": -29.0, "driver": "Greek debt crisis & China slowdown"},
            "2021-22": {"pre": 15.8, "shmita": -12.3, "post": 20.3, "dd": -26.5, "driver": "European energy crisis & ECB hikes"},
        },
    },
    {
        "id": "nikkei", "name": "Japan — Nikkei 225", "short": "Nikkei 225", "region": "Asia-Pacific", "asset_class": "Equities",
        "cycles": {
            "1972-73": {"pre": 91.9, "shmita": -17.3, "post": -10.9, "dd": -37.4, "driver": "First Oil Shock"},
            "1979-80": {"pre": 9.5, "shmita": 7.5, "post": 8.8, "dd": -12.0, "driver": "Resilient Japanese export boom"},
            "1986-87": {"pre": 43.9, "shmita": 14.6, "post": 39.9, "dd": -21.1, "driver": "Asset bubble shrugged off 1987"},
            "1993-94": {"pre": 2.9, "shmita": 13.2, "post": 0.7, "dd": -19.2, "driver": "Post-bubble stagnation"},
            "2000-01": {"pre": -27.2, "shmita": -23.5, "post": -18.6, "dd": -63.4, "driver": "Global tech bust & deflation"},
            "2007-08": {"pre": -11.1, "shmita": -42.1, "post": 19.0, "dd": -61.4, "driver": "GFC & surging Yen"},
            "2014-15": {"pre": 7.1, "shmita": 9.1, "post": 0.4, "dd": -28.6, "driver": "Abenomics wobble & China shock"},
            "2021-22": {"pre": 4.9, "shmita": -9.4, "post": 28.2, "dd": -19.5, "driver": "Weak Yen cushioned JPY returns"},
        },
    },
    {
        "id": "hsi", "name": "Hong Kong — Hang Seng", "short": "Hang Seng", "region": "Asia-Pacific", "asset_class": "Equities",
        "cycles": {
            "1986-87": {"pre": 46.5, "shmita": -10.3, "post": 16.7, "dd": -52.0, "driver": "HK exchange closed 4 days in Oct 1987"},
            "1993-94": {"pre": 115.7, "shmita": -31.1, "post": 23.0, "dd": -43.5, "driver": "Fed hikes hit HKD peg liquidity"},
            "2000-01": {"pre": -11.0, "shmita": -24.5, "post": -18.2, "dd": -54.0, "driver": "Dot-com bust & SARS"},
            "2007-08": {"pre": 39.3, "shmita": -48.3, "post": 52.0, "dd": -65.2, "driver": "GFC & China credit unwind"},
            "2014-15": {"pre": 1.3, "shmita": -7.2, "post": 0.4, "dd": -36.0, "driver": "2015 Chinese equity bubble burst"},
            "2021-22": {"pre": -14.1, "shmita": -15.5, "post": -13.8, "dd": -52.8, "driver": "China tech crackdown & Zero-COVID"},
        },
    },
    {
        "id": "nifty", "name": "India — Nifty 50", "short": "Nifty 50", "region": "Emerging Markets", "asset_class": "Equities",
        "cycles": {
            "1993-94": {"pre": 36.9, "shmita": 13.4, "post": -23.1, "dd": -34.0, "driver": "Domestic liquidity tightening"},
            "2000-01": {"pre": -14.7, "shmita": -16.2, "post": 3.3, "dd": -48.0, "driver": "Dot-com & domestic market scandal"},
            "2007-08": {"pre": 54.8, "shmita": -51.8, "post": 75.8, "dd": -60.0, "driver": "Foreign capital flight during GFC"},
            "2014-15": {"pre": 31.4, "shmita": -4.1, "post": 3.0, "dd": -24.5, "driver": "EM outflows & bank NPA stress"},
            "2021-22": {"pre": 24.1, "shmita": 4.3, "post": 20.0, "dd": -17.5, "driver": "Domestic SIP inflows outperformed"},
        },
    },
    {
        "id": "ta35", "name": "Israel — TA-35", "short": "TA-35", "region": "Middle East", "asset_class": "Equities",
        "cycles": {
            "1993-94": {"pre": 25.0, "shmita": -26.8, "post": 18.2, "dd": -38.0, "driver": "Tel Aviv 1994 bubble burst"},
            "2000-01": {"pre": 3.9, "shmita": -9.2, "post": -27.3, "dd": -43.0, "driver": "Global tech bust & Second Intifada"},
            "2007-08": {"pre": 31.4, "shmita": -46.2, "post": 74.9, "dd": -52.5, "driver": "Global Financial Crisis spillover"},
            "2014-15": {"pre": 10.2, "shmita": 4.4, "post": -3.8, "dd": -18.5, "driver": "Pharma & global volatility"},
            "2021-22": {"pre": 31.9, "shmita": -9.2, "post": 3.8, "dd": -16.8, "driver": "Rate hikes; beat US tech"},
        },
    },
    {
        "id": "gold", "name": "Gold — XAU/USD", "short": "Gold", "region": "Global Macro", "asset_class": "Commodities",
        "cycles": {
            "1972-73": {"pre": 49.0, "shmita": 72.9, "post": 66.1, "dd": -15.0, "driver": "End of Gold Standard & oil shock"},
            "1979-80": {"pre": 126.5, "shmita": 15.2, "post": -32.6, "dd": -64.0, "driver": "$850 parabolic blow-off & Volcker"},
            "1986-87": {"pre": 19.2, "shmita": 24.5, "post": -15.3, "dd": -18.0, "driver": "Safe-haven bid during 1987 crash"},
            "1993-94": {"pre": 17.6, "shmita": -2.1, "post": 1.0, "dd": -8.5, "driver": "Range-bound during bond shock"},
            "2000-01": {"pre": -5.4, "shmita": 2.5, "post": 24.8, "dd": -15.2, "driver": "Secular bottom; rallied as stocks fell"},
            "2007-08": {"pre": 31.0, "shmita": 5.5, "post": 24.4, "dd": -29.5, "driver": "GFC safe-haven surge"},
            "2014-15": {"pre": -1.5, "shmita": -10.4, "post": 8.6, "dd": -24.0, "driver": "Strong USD & Fed liftoff"},
            "2021-22": {"pre": -3.6, "shmita": -0.3, "post": 13.1, "dd": -20.8, "driver": "Held flat while stocks & bonds fell"},
        },
    },
    {
        "id": "btc", "name": "Bitcoin — BTC/USD", "short": "Bitcoin", "region": "Crypto (24/7)", "asset_class": "Crypto",
        "cycles": {
            "2014-15": {"pre": -30.0, "shmita": 34.5, "post": 123.8, "dd": -83.0, "driver": "Mt. Gox unwind & early cycle reset"},
            "2021-22": {"pre": 59.7, "shmita": -64.3, "post": 155.4, "dd": -77.5, "driver": "Rate hikes, Luna & FTX collapse"},
        },
    },
]

# ── 3. Rise of Social Media & Non-Professional ("49% Late") Retail Share ─────
# Structural estimates synthesized from SIFMA, Cboe EDGX, FINRA TRF off-exchange
# volume reports, and academic Boehmer et al. sub-penny retail flow studies.

RETAIL_PARTICIPATION_HISTORY: list[dict] = [
    {"year": 2007, "all_day_retail_pct": 10.2, "after_hours_retail_pct": 24.0, "off_exchange_pct": 21.5, "social_velocity_idx": 8, "milestone": "Pre-smartphone brokerages ($7-$10 commissions)"},
    {"year": 2008, "all_day_retail_pct": 11.0, "after_hours_retail_pct": 25.5, "off_exchange_pct": 24.2, "social_velocity_idx": 11, "milestone": "GFC volatility & early Stocktwits cashtags"},
    {"year": 2009, "all_day_retail_pct": 12.4, "after_hours_retail_pct": 27.0, "off_exchange_pct": 27.8, "social_velocity_idx": 13, "milestone": "Post-GFC retail dip buying"},
    {"year": 2010, "all_day_retail_pct": 11.2, "after_hours_retail_pct": 26.0, "off_exchange_pct": 29.5, "social_velocity_idx": 14, "milestone": "Flash Crash; HFT market-making rise"},
    {"year": 2011, "all_day_retail_pct": 10.8, "after_hours_retail_pct": 25.8, "off_exchange_pct": 31.0, "social_velocity_idx": 15, "milestone": "Eurozone debt volatility"},
    {"year": 2012, "all_day_retail_pct": 10.5, "after_hours_retail_pct": 26.2, "off_exchange_pct": 32.8, "social_velocity_idx": 17, "milestone": "r/wallstreetbets founded"},
    {"year": 2013, "all_day_retail_pct": 11.1, "after_hours_retail_pct": 27.5, "off_exchange_pct": 34.5, "social_velocity_idx": 20, "milestone": "Mobile brokerage apps launch"},
    {"year": 2014, "all_day_retail_pct": 11.6, "after_hours_retail_pct": 28.4, "off_exchange_pct": 35.4, "social_velocity_idx": 22, "milestone": "Zero-commission mobile waitlists open"},
    {"year": 2015, "all_day_retail_pct": 12.3, "after_hours_retail_pct": 30.1, "off_exchange_pct": 36.2, "social_velocity_idx": 26, "milestone": "Robinhood public app rollout"},
    {"year": 2016, "all_day_retail_pct": 12.8, "after_hours_retail_pct": 31.5, "off_exchange_pct": 37.0, "social_velocity_idx": 29, "milestone": "Fractional & mobile alerts grow"},
    {"year": 2017, "all_day_retail_pct": 13.6, "after_hours_retail_pct": 33.8, "off_exchange_pct": 37.4, "social_velocity_idx": 38, "milestone": "Crypto retail boom & mobile options rollout"},
    {"year": 2018, "all_day_retail_pct": 14.5, "after_hours_retail_pct": 35.2, "off_exchange_pct": 38.1, "social_velocity_idx": 43, "milestone": "Volmageddon (XIV/SVXY) retail shock"},
    {"year": 2019, "all_day_retail_pct": 15.8, "after_hours_retail_pct": 37.6, "off_exchange_pct": 39.2, "social_velocity_idx": 51, "milestone": "Schwab/TD/Fidelity cut commissions to $0 (Oct 2019)"},
    {"year": 2020, "all_day_retail_pct": 20.5, "after_hours_retail_pct": 43.5, "off_exchange_pct": 43.8, "social_velocity_idx": 84, "milestone": "COVID lockdowns & stimulus social trading wave"},
    {"year": 2021, "all_day_retail_pct": 24.2, "after_hours_retail_pct": 46.8, "off_exchange_pct": 47.2, "social_velocity_idx": 100, "milestone": "GME/AMC meme-stock peak (single-day spikes >35%)"},
    {"year": 2022, "all_day_retail_pct": 19.1, "after_hours_retail_pct": 42.9, "off_exchange_pct": 44.6, "social_velocity_idx": 72, "milestone": "Bear market reset; daily 0DTE index options launch"},
    {"year": 2023, "all_day_retail_pct": 19.8, "after_hours_retail_pct": 44.7, "off_exchange_pct": 46.1, "social_velocity_idx": 78, "milestone": "AI mega-cap rally & 0DTE retail options boom"},
    {"year": 2024, "all_day_retail_pct": 20.6, "after_hours_retail_pct": 46.2, "off_exchange_pct": 48.3, "social_velocity_idx": 83, "milestone": "Spot Bitcoin ETFs (IBIT) & leveraged ETF surge"},
    {"year": 2025, "all_day_retail_pct": 21.3, "after_hours_retail_pct": 47.4, "off_exchange_pct": 49.6, "social_velocity_idx": 88, "milestone": "Overnight ATS sessions & SOXL/TQQQ volume records"},
    {"year": 2026, "all_day_retail_pct": 21.9, "after_hours_retail_pct": 48.3, "off_exchange_pct": 50.4, "social_velocity_idx": 91, "milestone": "23/5 trading expansion (~48% after-hours retail) & Reddit API/RSS shutdown"},
]

# ── 4. Event Shock & Wild-Goose Scenarios ────────────────────────────────────

EVENT_SCENARIOS: dict[str, dict] = {
    "autopilot_universe": {
        "id": "autopilot_universe",
        "title": "Autopilot Live Sleeves & Core Macro Universe",
        "headline": "Live Crowd-vs-Pro scan across TradeBot Autopilot funds, yardstick & T-bill cash tank",
        "gdelt_query": "Nasdaq OR Bitcoin OR VIX stock market",
        "buckets": [
            ("QQQ", "Autopilot_Trend_Anchor", "Nasdaq-100"),
            ("TQQQ", "Autopilot_Turbo_Sleeve", "ProShares"),
            ("SVXY", "Autopilot_Short_Vol", "CBOE_Volatility_Index"),
            ("IBIT", "Autopilot_Bitcoin_Sleeve", "Bitcoin"),
            ("SPY", "Benchmark_SP500", "S%26P_500"),
            ("SGOV", "TBill_Cash_Tank", "United_States_Treasury_security"),
            ("GLD", "Global_Safe_Haven", "Gold"),
            ("EFA", "Global_Intl_Developed", "MSCI_EAFE"),
            ("EEM", "Global_Emerging_Mkts", "Emerging_market"),
            ("SOXL", "Retail_Leveraged_Bellwether", "Semiconductor_industry"),
        ],
    },
    "cuba_shock": {
        "id": "cuba_shock",
        "title": "Geopolitical Shock Blueprint: Caribbean / Cuba Escalation",
        "headline": "US military strikes targets in Cuba amid Caribbean escalation",
        "gdelt_query": "Cuba Caribbean military sanctions shipping",
        "buckets": [
            ("LMT", "1st_Order_Up", "Lockheed_Martin"),
            ("RTX", "1st_Order_Up", "RTX_Corporation"),
            ("GLD", "1st_Order_Up", "Gold"),
            ("CCL", "1st_Order_Down", "Carnival_Corporation_%26_plc"),
            ("RCL", "1st_Order_Down", "Royal_Caribbean_Group"),
            ("AAL", "1st_Order_Down", "American_Airlines"),
            ("USO", "2nd_Order_Macro", "Petroleum"),
            ("PICK", "2nd_Order_Macro", "Nickel"),
            ("ILF", "2nd_Order_Macro", "Economy_of_Latin_America"),
            ("HYG", "2nd_Order_Macro", "High-yield_debt"),
            ("HERZ", "Wild_Goose_Trap", "Cuba"),
        ],
    },
    "ai_semi_chase": {
        "id": "ai_semi_chase",
        "title": "AI & Leveraged Semiconductor Crowd Euphoria vs. Pro Flow",
        "headline": "Retail overnight flows surge into 3x semiconductor & Nasdaq funds on AI headlines",
        "gdelt_query": "artificial intelligence semiconductor Nvidia chips",
        "buckets": [
            ("NVDA", "1st_Order_Up", "Nvidia"),
            ("SMH", "1st_Order_Up", "Semiconductor_industry"),
            ("QQQ", "1st_Order_Up", "Nasdaq-100"),
            ("AVGO", "2nd_Order_Macro", "Broadcom"),
            ("TSM", "2nd_Order_Macro", "TSMC"),
            ("XLU", "2nd_Order_Macro", "Electric_power_industry"),
            ("SOXL", "Wild_Goose_Trap", "Semiconductor_industry"),
            ("TQQQ", "Wild_Goose_Trap", "Nasdaq-100"),
        ],
    },
    "oil_rate_shock": {
        "id": "oil_rate_shock",
        "title": "Inflation / Energy Spike & Rate Repricing",
        "headline": "Crude oil supply shock sparks Treasury yield jump and rate-cut repricing",
        "gdelt_query": "crude oil inflation Federal Reserve interest rates",
        "buckets": [
            ("USO", "1st_Order_Up", "Petroleum"),
            ("XLE", "1st_Order_Up", "Energy_industry"),
            ("UUP", "1st_Order_Up", "United_States_dollar"),
            ("JETS", "1st_Order_Down", "Airline"),
            ("TLT", "2nd_Order_Macro", "United_States_Treasury_security"),
            ("HYG", "2nd_Order_Macro", "High-yield_debt"),
            ("GLD", "2nd_Order_Macro", "Gold"),
            ("SGOV", "2nd_Order_Macro", "Treasury_bill"),
        ],
    },
}

PLACEBO_LONG_PERIOD_YRS = 5.7
PLACEBO_FAST_PERIOD_YRS = 10.3 / 12.0


# ── 5. Deterministic Calendar & Shmita Phase Math ────────────────────────────

_SORTED_RH: list[tuple[int, date]] = sorted(
    ((yr, date.fromisoformat(d)) for yr, d in ROSH_HASHANAH_TABLE.items()),
    key=lambda kv: kv[1],
)
_RH_YEARS: list[int] = [k for k, _ in _SORTED_RH]
_RH_DATES: list[date] = [v for _, v in _SORTED_RH]


def shmita_features(day_iso: str) -> dict:
    """
    Continuous Rosh Hashanah-anchored 7-year Shmita phase (phi in [0, 7)),
    annual fiscal seasonality, and non-harmonic placebo cycles (zero lookahead).
    """
    d = date.fromisoformat(day_iso[:10])
    idx = max(0, min(bisect_right(_RH_DATES, d) - 1, len(_RH_DATES) - 2))
    heb_yr = _RH_YEARS[idx]
    rh_curr, rh_next = _RH_DATES[idx], _RH_DATES[idx + 1]

    year_idx = (heb_yr - 1) % 7            # 0..5 => Cycle Years 1..6; 6 => Year 7 (Shmita)
    span = max(1, (rh_next - rh_curr).days)
    frac = min(0.9999, max(0.0, (d - rh_curr).days / span))
    phi = year_idx + frac

    doy = (d - date(d.year, 1, 1)).days / 365.25
    yrs_elapsed = (d - date(1960, 1, 1)).days / 365.25

    # Find next Shmita (Hebrew year divisible by 7)
    next_shmita_heb = heb_yr if heb_yr % 7 == 0 else heb_yr + (7 - (heb_yr % 7))
    shmita_start = ROSH_HASHANAH_TABLE.get(next_shmita_heb, "")
    shmita_end = ROSH_HASHANAH_TABLE.get(next_shmita_heb + 1, "")

    return {
        "date": d.isoformat(),
        "hebrew_year": heb_yr,
        "cycle_year": year_idx + 1,        # 1..7 (7 = Shmita)
        "year_progress_pct": round(frac * 100.0, 1),
        "shmita_phase": round(phi, 4),
        "is_shmita_year": int(heb_yr % 7 == 0),
        "current_rosh_hashanah": rh_curr.isoformat(),
        "next_rosh_hashanah": rh_next.isoformat(),
        "next_shmita_hebrew_year": next_shmita_heb,
        "next_shmita_start": shmita_start,
        "next_shmita_end": shmita_end,
        "days_until_next_shmita": max(0, (date.fromisoformat(shmita_start) - d).days) if shmita_start else None,
        "shmita_sin": math.sin(2.0 * math.pi * phi / 7.0),
        "shmita_cos": math.cos(2.0 * math.pi * phi / 7.0),
        "annual_sin": math.sin(2.0 * math.pi * doy),
        "annual_cos": math.cos(2.0 * math.pi * doy),
        "placebo_cycle_sin": math.sin(2.0 * math.pi * yrs_elapsed / PLACEBO_LONG_PERIOD_YRS),
        "placebo_cycle_cos": math.cos(2.0 * math.pi * yrs_elapsed / PLACEBO_LONG_PERIOD_YRS),
        "placebo_fast_sin": math.sin(2.0 * math.pi * yrs_elapsed / PLACEBO_FAST_PERIOD_YRS),
        "placebo_fast_cos": math.cos(2.0 * math.pi * yrs_elapsed / PLACEBO_FAST_PERIOD_YRS),
    }


def simulate_99yr_shmita(
    start_year: int = 1928,
    end_year: int = 2026,
    trim_pct: float = 100.0,
    taxable: bool = False,
    use_tbills: bool = True,
    exclude_1931: bool = False,
    exclude_2008: bool = False,
    initial_capital: float = 10_000.0,
) -> dict:
    """
    Exact average cost-basis 99-year S&P 500 vs. Shmita trim simulator.
    Matches the browser's interactive JS engine so results can be cross-checked.
    """
    shmita_years = {c["year"] for c in SHMITA_CYCLES_99YR}
    years = [y for y in range(start_year, end_year + 1) if y in SP500_ANNUAL_TR]
    trim = max(0.0, min(1.0, trim_pct / 100.0))

    eq_val = initial_capital
    eq_basis = initial_capital
    cash_val = 0.0
    peak = initial_capital
    max_dd = 0.0
    curve: list[dict] = []

    for yr in years:
        is_shmita = (
            yr in shmita_years
            and not (yr == 1931 and exclude_1931)
            and not (yr == 2008 and exclude_2008)
        )
        w_target = (1.0 - trim) if is_shmita else 1.0
        total = eq_val + cash_val
        trade = (total * w_target) - eq_val

        if trade < -1e-6:
            sell_amt = -trade
            frac_sold = sell_amt / eq_val if eq_val > 0 else 0.0
            basis_sold = eq_basis * frac_sold
            gain = max(0.0, sell_amt - basis_sold)
            tax = gain * 0.15 if taxable else 0.0
            eq_val -= sell_amt
            eq_basis -= basis_sold
            cash_val += max(0.0, sell_amt - tax)
        elif trade > 1e-6:
            buy_amt = min(trade, cash_val)
            cash_val -= buy_amt
            eq_val += buy_amt
            eq_basis += buy_amt

        eq_val *= 1.0 + SP500_ANNUAL_TR[yr]
        raw_tb = TBILL_ANNUAL[yr] if use_tbills else 0.0
        cash_val *= 1.0 + (raw_tb * (1.0 - 0.22) if taxable else raw_tb)

        end_total = eq_val + cash_val
        peak = max(peak, end_total)
        dd = (end_total / peak) - 1.0
        max_dd = min(max_dd, dd)
        curve.append({"year": yr, "value": round(end_total, 2), "dd_pct": round(dd * 100.0, 2), "is_shmita": is_shmita})

    pre_liq = eq_val + cash_val
    liq_tax = max(0.0, eq_val - eq_basis) * 0.15 if taxable else 0.0
    post_liq = pre_liq - liq_tax
    n_yrs = max(1, len(years))
    cagr = (post_liq / initial_capital) ** (1.0 / n_yrs) - 1.0
    calmar = cagr / abs(max_dd) if max_dd < 0 else 0.0

    return {
        "start_year": years[0],
        "end_year": years[-1],
        "years_count": n_yrs,
        "final_pre_liq": round(pre_liq, 2),
        "final_post_liq": round(post_liq, 2),
        "cagr_pct": round(cagr * 100.0, 2),
        "max_dd_pct": round(max_dd * 100.0, 2),
        "calmar": round(calmar, 3),
        "curve": curve,
    }
