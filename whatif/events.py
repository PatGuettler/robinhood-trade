"""
The invented events. To add one, add a line and run `python -m whatif events "Its name"`.

  path   {trading days after the event starts: S&P 500 level, 1 = just before it}. Borrow the size from something that really happened.
  vol    how jumpy prices are, 1 = normal, 3 = 2008 or March 2020
  tilt   [(which stocks, extra move as a natural log, over how many days)], on top of the market
  shut   trading days the market stays closed
  bills  the T-bill fund's own move, for a missed debt payment
  flash  how far stocks fall for a moment on the first day
"""

AIR = {"Airlines", "Passenger Airlines", "Hotels, Resorts & Cruise Lines"}
GROUPS = {
    "defense": lambda t, sector, industry: "Aerospace" in industry,
    "chips": lambda t, sector, industry: "Semicond" in industry,
    "tech": lambda t, sector, industry: sector == "Information Technology",
    "banks": lambda t, sector, industry: sector == "Financials",
    "energy": lambda t, sector, industry: sector == "Energy",
    "power": lambda t, sector, industry: sector == "Utilities",
    "travel": lambda t, sector, industry: industry in AIR,
    "gold": lambda t, sector, industry: t in {"NEM", "GLD"},
    "bitcoin": lambda t, sector, industry: t in {"IBIT", "COIN", "MSTR"},
    "quantum": lambda t, sector, industry: t in {"IONQ", "RGTI", "QBTS"},
    "quantum giants": lambda t, sector, industry: t in {"IBM", "GOOGL", "GOOG", "NVDA"},
    "security": lambda t, sector, industry: t in {"CRWD", "PANW", "FTNT"},
    "tech funds": lambda t, sector, industry: t in {"QQQ", "SMH"},
}

EVENTS = {
    "Nothing special": dict(path={110: 1.04}, vol=1),
    "Unexpected election": dict(path={1: .97, 25: .90, 60: .97, 110: 1.02}, vol=1.4),                              # the 2000 recount
    "President refuses to leave": dict(path={3: .93, 20: .80, 60: .72, 110: .78}, vol=2.2, tilt=[("gold", .3, 40), ("banks", -.15, 30)]),
    "Congress stops, US misses a debt payment": dict(path={10: .90, 22: .83, 45: .88, 110: .98}, vol=1.9, bills=-.01, tilt=[("defense", -.1, 20), ("gold", .2, 30)]),   # 2011
    "World war, markets stay open": dict(path={5: .85, 30: .65, 110: .72}, vol=3,                                  # 1940, but bigger
        tilt=[("defense", .35, 30), ("energy", .3, 20), ("travel", -.35, 15), ("chips", -.25, 15), ("tech funds", -.08, 15), ("gold", .3, 30)]),
    "World war, markets shut 3 months": dict(path={1: .72, 20: .64, 45: .72}, vol=3, shut=60,                      # 1914 closed for 4 months
        tilt=[("defense", .35, 1), ("energy", .3, 1), ("travel", -.4, 1), ("chips", -.3, 1), ("tech funds", -.1, 1), ("gold", .3, 1)]),
    "Cyber attack, markets shut a week": dict(path={1: .91, 8: .86, 50: .97, 110: 1.02}, vol=2, shut=5,            # 9/11
        tilt=[("banks", -.15, 5), ("power", -.12, 5), ("security", .25, 10)]),
    "Quantum solved: codes broken, then a boom": dict(path={4: .92, 25: .97, 110: 1.22}, vol=1.7,
        tilt=[("bitcoin", -1.9, 10), ("banks", -.2, 10), ("quantum giants", .35, 20), ("quantum", 1.3, 30)]),
    "Quantum boom, then a bust": dict(path={60: 1.32, 75: 1.05, 110: .92}, vol=1.8,                                # 1999 to 2000, faster
        tilt=[("bitcoin", -1.2, 10), ("tech", .12, 50), ("tech funds", .07, 50), ("quantum", 1.0, 50)]),
    "New pandemic": dict(path={5: .89, 23: .66, 60: .85, 105: 1.0}, vol=3,                                         # 2020
        tilt=[("travel", -.45, 23), ("energy", -.25, 23), ("tech", .08, 30), ("tech funds", .05, 30)]),
    "AI spending collapses": dict(path={15: .90, 60: .77, 110: .66}, vol=1.7, tilt=[("chips", -.4, 80), ("tech", -.12, 80), ("tech funds", -.12, 80)]),
    "Chip supply from Taiwan cut off": dict(path={5: .88, 35: .76, 110: .86}, vol=2.3, tilt=[("chips", -.45, 10), ("tech funds", -.12, 10), ("defense", .15, 20)]),
    "One-day flash crash": dict(path={1: .99, 110: 1.03}, vol=1.1, flash=.10),                                     # May 2010
    "Runaway good news": dict(path={110: 1.30}, vol=1),
}
