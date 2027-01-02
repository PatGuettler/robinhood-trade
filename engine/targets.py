"""
Tech, biotech and peptide stocks picked by research on 2027-01-02, at the owner's request: half of what the two 10% plans watch and own.
How they were picked, and who was left out and why: docs/ENGINE.md. In each list the first choice comes first.
"""

from __future__ import annotations

PICKED, SINCE = "2027-01-02", "2026-12-31"   # the day of the research; the evening whose orders are the first to use it
HALF = 50                                    # stocks watched
SPOTS = {"tech": 4, "bio": 3, "peptide": 3}  # places in the account: half of the 20
RISKY = 1                                    # of each group's places, for a high-risk stock
NAMES = {"tech": "Tech", "bio": "Biotech", "peptide": "Peptides"}
AFTER_STOP = 20                              # trading days before buying one again after a stop loss
SECTORS = {"Information Technology": "tech", "Health Care": "bio"}       # the other half of the plans leaves these to this list

_TRUSTED, _HIGH = "trusted", "high risk"
_LIST = {
    ("tech", _TRUSTED): {
        "AVGO": "Raised its 2027 AI chip sales goal to $125 billion, and the best-rated big chip stock",
        "MSFT": "Morgan Stanley's top big software pick for 2027",
        "TSM": "Makes the chips for most AI companies; sales up 41% in its last reported quarter",
        "PANW": "Security software led tech in 2026, and it raised its yearly forecast",
        "ANET": "Networks for AI data centers, in a steady climb",
        "ADI": "A Wells Fargo top chip pick for 2027",
        "AMD": "A top 2027 chip pick at both Cantor and Wells Fargo",
        "META": "Near its high while most big tech fell",
        "ASML": "The only maker of the most advanced chip machines; a Cantor and Wells Fargo pick",
        "FTNT": "Security software, near its high",
        "CRWD": "Security leader; buying Zscaler for about $44 billion is the risk to watch",
        "AMZN": "A common Wall Street pick for 2027, but it rarely moves 10% quickly"},
    ("tech", _HIGH): {
        "SNOW": "Cloud data company in a climb, with big swings",
        "NET": "Doubled in 2026, so much good news is already in the price",
        "MRVL": "A Bank of America top chip pick for 2027, after falling by half",
        "MU": "Record sales, but it fell hard in December on worries about memory prices",
        "COHR": "Lasers for AI data centers; a Bank of America pick that swings 7% a day",
        "MPWR": "Power chips for AI; a Wells Fargo pick for 2027",
        "DDOG": "Cloud monitoring; analysts like it, but software was weak in 2026",
        "PLTR": "Record high and very expensive",
        "SHOP": "Online stores, in a climb",
        "TEM": "AI for medical data; still a young company",
        "ARM": "The stock the 10% idea started with; far under its long-term average"},
    ("bio", _TRUSTED): {
        "VRTX": "A favorite at UBS and Bank of America; FDA decision on a kidney drug due February 28",
        "REGN": "A Bank of America favorite for 2027, near its high",
        "BIIB": "A UBS top pick for 2027, in a steady climb",
        "UTHR": "A Wells Fargo top pick for 2027, with a lung drug launch ahead",
        "ARGX": "Its immune drugs sell well, and it reached 10% five times in the past year",
        "TMO": "Sells the tools every drug maker needs",
        "EXEL": "Profitable cancer drug maker with small daily swings",
        "HALO": "Earns fees when others use its injection technology"},
    ("bio", _HIGH): {
        "RVMD": "Cancer drug with a strong start; analysts see more than 50% upside",
        "TGTX": "Sales of its MS drug rose 61%",
        "BBIO": "A UBS top pick for 2027, with a heart drug on the market",
        "ALKS": "A Wells Fargo pick; sleep drug results due in 2027 could go either way",
        "NTRA": "Cancer blood tests; growing fast with big swings",
        "MDGL": "First liver disease drug of its kind, but it depends on that one drug",
        "MRNA": "Up 765% in 2026 on its cancer vaccine, so it can fall fast"},
    ("peptide", _TRUSTED): {
        "LLY": "Leader in weight-loss peptides, with its next one going to the FDA early in 2027",
        "ASND": "Hormone peptides; sales of its main drug doubled in a year. Largest holding of the peptide fund PEPT",
        "AMGN": "Testing a monthly weight-loss shot; steady and profitable",
        "BMRN": "Sells a peptide for children's growth; a UBS top pick for 2027",
        "TEVA": "Sells low-cost copies of peptide drugs",
        "WST": "Makes parts for injection pens and vials",
        "NVO": "Its new weight-loss shot starts selling in January, but it cut its US prices"},
    ("peptide", _HIGH): {
        "PTGX": "Invented Johnson & Johnson's psoriasis peptide pill and earns a share of sales",
        "MBX": "Hormone and weight-loss peptides in trials, no sales yet, but money into 2029",
        "XERS": "Sells an emergency glucagon shot; the price already more than doubled",
        "AMRX": "Makes low-cost injectables and peptide drugs",
        "VKTX": "Weight-loss peptide in final trials; fell 28% on December 21 when a buyer chose a rival"},
}
LIST = {t: {"group": g, "risk": r, "about": why} for (g, r), x in _LIST.items() for t, why in x.items()}


def kind(t: str, sectors: dict[str, str]) -> str | None:
    """tech, bio or peptide; None for everything else."""
    return LIST[t]["group"] if t in LIST else SECTORS.get(sectors.get(t, ""))


def choose(points: dict[str, dict], owned, room: int, sectors: dict[str, str], resting=()) -> list[str]:
    """Which targets get a buy order. `points`: today's price and buy limit of each, `owned`: stocks that stay, `resting`: stopped out not long ago."""
    out: list[str] = []
    rank = {t: i for i, t in enumerate(LIST)}
    key = lambda t: (0, rank[t]) if points[t]["price"] <= points[t]["limit"] else (1, points[t]["price"] / points[t]["limit"])
    left = sorted((t for t in LIST if t in points and t not in owned and t not in resting), key=key)     # those at their buy price first, in order of preference
    while len(out) < room:
        have = {g: [t for t in [*owned, *out] if kind(t, sectors) == g] for g in SPOTS}
        risky = {g: sum(LIST.get(t, {}).get("risk") == _HIGH for t in x) for g, x in have.items()}
        fits = [t for t in left if len(have[g := LIST[t]["group"]]) < SPOTS[g]
                and (risky[g] < RISKY if LIST[t]["risk"] == _HIGH else len(have[g]) - risky[g] < SPOTS[g] - RISKY)]
        if not fits:
            break
        need = max(SPOTS[LIST[t]["group"]] - len(have[LIST[t]["group"]]) for t in fits)
        pick = next(t for t in sorted(fits, key=lambda t: LIST[t]["risk"] == _HIGH) if SPOTS[LIST[t]["group"]] - len(have[LIST[t]["group"]]) == need)      # the group with most room, trusted first
        out.append(pick)
        left.remove(pick)
    return out
