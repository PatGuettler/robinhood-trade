"""The Regime & Crowd data (research/), said in everyday words. For reading only: none of it sends emails."""

from __future__ import annotations


def readings(report: dict | None) -> list[dict]:
    """[{topic, now, meaning, mood}] where mood is good, bad or neutral for stocks."""
    if not report or report["meta"].get("synthetic"):
        return []
    m, out = report["phase1_macro"]["latest"], []

    def add(topic, now, meaning, mood):
        out.append({"topic": topic, "now": now, "meaning": meaning, "mood": mood})

    sahm = m["sahm_rule"]
    add("Jobs", f"Recession alarm at {sahm:.2f}, rings at 0.50",
        "Unemployment is rising the way it does early in a recession." if sahm >= 0.5
        else "Unemployment is creeping up. Worth watching." if sahm >= 0.3 else "No sign of a recession in the job market.",
        "bad" if sahm >= 0.5 else "neutral" if sahm >= 0.3 else "good")
    t = m["term_spread_pct"]
    add("Interest rates", f"10-year bonds pay {abs(t):.1f} points {'more' if t >= 0 else 'less'} than T-bills",
        "Normal. The warning sign is when they pay less." if t >= 0
        else "Upside down. This came before most US recessions, often by a year or more.", "good" if t >= 0 else "bad")
    z = m["credit_spread_z36"]
    add("Company debt", f"Lenders charge riskier companies {m['credit_spread_pct']:.1f} points extra",
        "More than usual for the last 3 years: lenders are nervous." if z > 1
        else "Less than usual for the last 3 years: lenders are relaxed." if z < -1 else "About usual for the last 3 years.",
        "bad" if z > 1 else "good" if z < -1 else "neutral")
    c = m["cpi_yoy_pct"]
    add("Inflation", f"Prices up {c:.1f}% in a year",
        "Well above the Fed's 2% goal, so rate cuts are less likely." if c > 3 else "Close to the Fed's 2% goal.",
        "bad" if c > 3 else "good")
    add("T-bills", f"Pay {m['tb3ms_pct']:.1f}% a year", "What you earn while waiting in cash.", "neutral")
    sp = next((x for x in report["phase2_crowd_pro"]["cftc_cot"] if x["id"] == "sp500_fut"), None)
    if sp:
        r, p = sp["z_retail"], sp["z_pro"]
        side = lambda v: "bought much more than usual" if v > 1.5 else "sold much more than usual" if v < -1.5 else "did nothing unusual"
        add("Small vs. big traders", f"Last week small traders {side(r)}, big funds {side(p)}",
            "They are on opposite sides. Interesting, but this site has not tested whether it predicts anything."
            if r * p < 0 and min(abs(r), abs(p)) > 1.5 else "No clear split between them.", "neutral")
    gate = report["phase1_macro"]["model_gate"]
    auc = next((a["pooled_auc"] for a in gate["ablation_summary"]
                if a["algo"] == gate["algo"] and a["ablation"] == gate["feature_set"]), None)
    if auc is not None:
        add("Computer model", f"{m['p_defensive']:.0%} chance of a rough 6 months",
            f"Don't lean on it. Given a rough and a calm month, it picks the rough one {auc:.0%} of the time. "
            "A coin flip gets 50%.", "neutral")
    return out
