"""
Point-in-time Regime ML, Walk-Forward Ablation Gate, & Crowd-vs-Pro Divergence math.

Pure Python (no heavy compiled wheels required) so GitHub Actions and local runs
stay fast, deterministic, and easy to audit.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from research.datasets import shmita_features

BASE_MACRO_FEATURES: list[str] = [
    "px_to_sma10",
    "sma10_slope_3m",
    "ret_3m",
    "ret_6m",
    "ret_12m",
    "dd_from_52w_high",
    "vol_21d",
    "vol_63d",
    "vol_ratio_21_63",
    "term_spread_10y_3m",
    "credit_spread_baa_10y",
    "credit_spread_z36",
    "fedfunds_chg_12m",
    "cpi_yoy",
    "sahm_rule",
]

CALENDAR_FEATURES: list[str] = [
    "shmita_sin",
    "shmita_cos",
    "annual_sin",
    "annual_cos",
]

PLACEBO_FEATURES: list[str] = [
    "placebo_cycle_sin",
    "placebo_cycle_cos",
    "placebo_fast_sin",
    "placebo_fast_cos",
]

ABLATION_FEATURE_SETS: dict[str, list[str]] = {
    "Model_A_Base": BASE_MACRO_FEATURES,
    "Model_B_Calendar": BASE_MACRO_FEATURES + CALENDAR_FEATURES,
    "Model_C_Placebo": BASE_MACRO_FEATURES + PLACEBO_FEATURES,
}

# 5 Purged Expanding-Window Walk-Forward Folds (strict 6-month purge gap)
WALK_FORWARD_FOLDS: list[tuple[str, str, str, str]] = [
    ("Fold_1_1990_1996", "1989-06", "1990-01", "1996-12"),
    ("Fold_2_1997_2003", "1996-06", "1997-01", "2003-12"),
    ("Fold_3_2004_2010", "2003-06", "2004-01", "2010-12"),
    ("Fold_4_2011_2017", "2010-06", "2011-01", "2017-12"),
    ("Fold_5_2018_2025", "2017-06", "2018-01", "2025-12"),
]

FWD_HORIZON_MONTHS = 6
FWD_DD_THRESHOLD = -0.10


@dataclass(frozen=True)
class PortfolioConfig:
    initial_capital: float = 10_000.0
    rebalance_deadband: float = 0.10
    core_slippage_bps: float = 5.0
    tactical_slippage_bps: float = 20.0
    ltcg_tax_rate: float = 0.15
    ord_income_tax_rate: float = 0.22
    max_tactical_sleeve_pct: float = 0.20
    atr_stop_multiplier: float = 1.5
    allow_after_hours_market_orders: bool = False


# ── Rolling & Statistical Helpers ────────────────────────────────────────────

def _sigmoid(x: float) -> float:
    if x >= 0:
        z = math.exp(-min(x, 60.0))
        return 1.0 / (1.0 + z)
    z = math.exp(max(x, -60.0))
    return z / (1.0 + z)


def rolling_zscore(values: list[float], window: int = 20, min_periods: int | None = None) -> list[float]:
    """Strictly backward-looking rolling sample z-score with zero-variance guard."""
    mp = min_periods if min_periods is not None else max(5, window // 2)
    out: list[float] = []
    for i in range(len(values)):
        seg = values[max(0, i + 1 - window): i + 1]
        if len(seg) < mp:
            out.append(0.0)
            continue
        mu = sum(seg) / len(seg)
        var = sum((v - mu) ** 2 for v in seg) / max(1, len(seg) - 1)
        sd = math.sqrt(var)
        out.append((values[i] - mu) / sd if sd > 1e-12 else 0.0)
    return out


def brier_score(y_true: list[int], y_prob: list[float]) -> float:
    if not y_true:
        return 0.0
    return sum((yt - yp) ** 2 for yt, yp in zip(y_true, y_prob)) / len(y_true)


def log_loss_score(y_true: list[int], y_prob: list[float]) -> float:
    if not y_true:
        return 0.0
    acc = 0.0
    for yt, yp in zip(y_true, y_prob):
        p = min(1.0 - 1e-6, max(1e-6, yp))
        acc -= yt * math.log(p) + (1 - yt) * math.log(1.0 - p)
    return acc / len(y_true)


def roc_auc(y_true: list[int], y_prob: list[float]) -> float:
    """Exact tie-aware Mann-Whitney U ROC-AUC."""
    n_pos = sum(1 for y in y_true if y == 1)
    n_neg = len(y_true) - n_pos
    if n_pos == 0 or n_neg == 0:
        return 0.5
    pairs = sorted(zip(y_prob, y_true), key=lambda t: t[0])
    rank_sum_pos = 0.0
    i = 0
    n = len(pairs)
    while i < n:
        j = i + 1
        while j < n and abs(pairs[j][0] - pairs[i][0]) <= 1e-12:
            j += 1
        avg_rank = 0.5 * ((i + 1) + j)
        pos_in_tie = sum(1 for k in range(i, j) if pairs[k][1] == 1)
        rank_sum_pos += pos_in_tie * avg_rank
        i = j
    u = rank_sum_pos - (n_pos * (n_pos + 1)) / 2.0
    return u / (n_pos * n_neg)


# ── Pure-Python Regularized Models (ElasticNet LR & Shallow Depth-2 GBDT) ────

class ElasticNetLogistic:
    """Standardized ElasticNet Logistic Regression via ISTA proximal gradient."""

    def __init__(self, C: float = 0.2, l1_ratio: float = 0.5, max_iter: int = 350):
        self.C = C
        self.l1_ratio = l1_ratio
        self.max_iter = max_iter
        self.means_: list[float] = []
        self.stds_: list[float] = []
        self.coef_: list[float] = []
        self.intercept_: float = 0.0

    def fit(self, X: list[list[float]], y: list[int]) -> ElasticNetLogistic:
        n = len(X)
        p = len(X[0]) if n else 0
        self.means_ = [sum(row[j] for row in X) / n for j in range(p)]
        self.stds_ = []
        for j in range(p):
            mu = self.means_[j]
            sd = math.sqrt(sum((row[j] - mu) ** 2 for row in X) / max(1, n - 1))
            self.stds_.append(sd if sd > 1e-12 else 1.0)

        Xs = [[(row[j] - self.means_[j]) / self.stds_[j] for j in range(p)] for row in X]
        pos_rate = min(0.99, max(0.01, sum(y) / max(1, n)))
        b = math.log(pos_rate / (1.0 - pos_rate))
        w = [0.0] * p

        reg_scale = 1.0 / max(1e-6, self.C * n)
        lam1 = self.l1_ratio * reg_scale
        lam2 = (1.0 - self.l1_ratio) * reg_scale
        lr = 1.0 / (0.25 * max(1, p) + lam2 + 0.5)

        for _ in range(self.max_iter):
            grad_w = [0.0] * p
            grad_b = 0.0
            for i in range(n):
                z = b + sum(w[j] * Xs[i][j] for j in range(p))
                err = _sigmoid(z) - y[i]
                grad_b += err
                for j in range(p):
                    grad_w[j] += err * Xs[i][j]
            b -= lr * (grad_b / n)
            max_delta = 0.0
            thresh = lr * lam1
            for j in range(p):
                v = w[j] - lr * (grad_w[j] / n + lam2 * w[j])
                if v > thresh:
                    nw = v - thresh
                elif v < -thresh:
                    nw = v + thresh
                else:
                    nw = 0.0
                max_delta = max(max_delta, abs(nw - w[j]))
                w[j] = nw
            if max_delta < 1e-6:
                break

        self.coef_ = w
        self.intercept_ = b
        return self

    def predict_proba(self, X: list[list[float]]) -> list[float]:
        p = len(self.coef_)
        out: list[float] = []
        for row in X:
            z = self.intercept_ + sum(
                self.coef_[j] * ((row[j] - self.means_[j]) / self.stds_[j]) for j in range(p)
            )
            out.append(_sigmoid(z))
        return out


class ShallowGBDT:
    """
    Regularized Depth-2 Gradient Boosted Decision Trees (max 4 leaves/tree).
    Learns 2-way macro + trend interactions without overfitting scarce crises.
    """

    def __init__(
        self,
        n_estimators: int = 90,
        learning_rate: float = 0.04,
        min_samples_leaf: int = 35,
        reg_lambda: float = 5.0,
    ):
        self.n_estimators = n_estimators
        self.learning_rate = learning_rate
        self.min_samples_leaf = min_samples_leaf
        self.reg_lambda = reg_lambda
        self.base_score_: float = 0.0
        self.trees_: list[dict] = []
        self.feature_importances_: list[float] = []

    def _best_split(
        self,
        X: list[list[float]],
        idxs: list[int],
        g: list[float],
        h: list[float],
        thresholds: list[list[float]],
    ) -> tuple[int, float, float, list[int], list[int]] | None:
        if len(idxs) < 2 * self.min_samples_leaf:
            return None
        g_tot = sum(g[i] for i in idxs)
        h_tot = sum(h[i] for i in idxs)
        parent_score = (g_tot * g_tot) / (h_tot + self.reg_lambda)
        best: tuple[int, float, float, list[int], list[int]] | None = None
        best_gain = 1e-7

        for j, cand_ts in enumerate(thresholds):
            for thr in cand_ts:
                left = [i for i in idxs if X[i][j] <= thr]
                n_l = len(left)
                n_r = len(idxs) - n_l
                if n_l < self.min_samples_leaf or n_r < self.min_samples_leaf:
                    continue
                g_l = sum(g[i] for i in left)
                h_l = sum(h[i] for i in left)
                g_r = g_tot - g_l
                h_r = h_tot - h_l
                gain = 0.5 * (
                    (g_l * g_l) / (h_l + self.reg_lambda)
                    + (g_r * g_r) / (h_r + self.reg_lambda)
                    - parent_score
                )
                if gain > best_gain:
                    right = [i for i in idxs if X[i][j] > thr]
                    best_gain = gain
                    best = (j, thr, gain, left, right)
        return best

    def fit(self, X: list[list[float]], y: list[int]) -> ShallowGBDT:
        n = len(X)
        p = len(X[0]) if n else 0
        pos_rate = min(0.99, max(0.01, sum(y) / max(1, n)))
        self.base_score_ = math.log(pos_rate / (1.0 - pos_rate))
        F = [self.base_score_] * n
        self.trees_ = []
        gains = [0.0] * p

        # Precompute 16 quantile thresholds per feature on training set
        thresholds: list[list[float]] = []
        for j in range(p):
            col = sorted(row[j] for row in X)
            ts = sorted({col[min(n - 1, int(q * n / 17))] for q in range(1, 17)})
            thresholds.append(ts)

        all_idxs = list(range(n))
        leaf_val = lambda subset, g, h: -self.learning_rate * (
            sum(g[i] for i in subset) / (sum(h[i] for i in subset) + self.reg_lambda)
        )

        for _ in range(self.n_estimators):
            probs = [_sigmoid(f) for f in F]
            g = [probs[i] - y[i] for i in range(n)]
            h = [max(1e-6, probs[i] * (1.0 - probs[i])) for i in range(n)]

            root = self._best_split(X, all_idxs, g, h, thresholds)
            if root is None:
                break
            rj, rthr, rgain, left_idx, right_idx = root
            gains[rj] += rgain

            l_split = self._best_split(X, left_idx, g, h, thresholds)
            if l_split is not None:
                lj, lthr, lgain, ll, lr_idx = l_split
                gains[lj] += lgain
                left_node = {"feat": lj, "thr": lthr, "left": leaf_val(ll, g, h), "right": leaf_val(lr_idx, g, h)}
                for i in ll:
                    F[i] += left_node["left"]
                for i in lr_idx:
                    F[i] += left_node["right"]
            else:
                lv = leaf_val(left_idx, g, h)
                left_node = {"leaf": lv}
                for i in left_idx:
                    F[i] += lv

            r_split = self._best_split(X, right_idx, g, h, thresholds)
            if r_split is not None:
                rrj, rrthr, rrgain, rl, rr = r_split
                gains[rrj] += rrgain
                right_node = {"feat": rrj, "thr": rrthr, "left": leaf_val(rl, g, h), "right": leaf_val(rr, g, h)}
                for i in rl:
                    F[i] += right_node["left"]
                for i in rr:
                    F[i] += right_node["right"]
            else:
                rv = leaf_val(right_idx, g, h)
                right_node = {"leaf": rv}
                for i in right_idx:
                    F[i] += rv

            self.trees_.append({"feat": rj, "thr": rthr, "left": left_node, "right": right_node})

        tot_g = sum(gains) or 1.0
        self.feature_importances_ = [v / tot_g for v in gains]
        return self

    @staticmethod
    def _eval_sub(node: dict, row: list[float]) -> float:
        if "leaf" in node:
            return node["leaf"]
        return node["left"] if row[node["feat"]] <= node["thr"] else node["right"]

    def predict_proba(self, X: list[list[float]]) -> list[float]:
        out: list[float] = []
        for row in X:
            f = self.base_score_
            for t in self.trees_:
                branch = t["left"] if row[t["feat"]] <= t["thr"] else t["right"]
                f += self._eval_sub(branch, row)
            out.append(_sigmoid(f))
        return out


# ── Phase 1 Dataset Construction & Walk-Forward Ablation ─────────────────────

def build_phase1_monthly_rows(
    daily_days: list[str],
    daily_wealth: list[float],
    fred_monthly: dict[str, dict[str, float]],
) -> list[dict]:
    """
    Assemble strictly point-in-time monthly features + 6-month forward labels.
    FRED macro series are shifted by +1 month so month M macro releases are
    only visible at month M+1 close.
    """
    n_d = len(daily_days)
    daily_ret = [0.0] + [daily_wealth[i] / daily_wealth[i - 1] - 1.0 for i in range(1, n_d)]

    # Daily rolling 21d/63d annualized vol and 252d rolling high
    vol21: list[float | None] = [None] * n_d
    vol63: list[float | None] = [None] * n_d
    hi252: list[float | None] = [None] * n_d
    for i in range(n_d):
        if i >= 21:
            seg = daily_ret[i - 20: i + 1]
            mu = sum(seg) / 21.0
            vol21[i] = math.sqrt(sum((x - mu) ** 2 for x in seg) / 20.0) * math.sqrt(252.0)
        if i >= 63:
            seg = daily_ret[i - 62: i + 1]
            mu = sum(seg) / 63.0
            vol63[i] = math.sqrt(sum((x - mu) ** 2 for x in seg) / 62.0) * math.sqrt(252.0)
        if i >= 251:
            hi252[i] = max(daily_wealth[i - 251: i + 1])

    # Group daily indices by YYYY-MM, taking last trading day of each month
    month_end_idx: dict[str, int] = {}
    for i, d in enumerate(daily_days):
        month_end_idx[d[:7]] = i
    ym_list = sorted(ym for ym in month_end_idx if ym in fred_monthly)
    if len(ym_list) < 36:
        return []

    # Build lagged macro arrays (+1 month lag!)
    lagged_credit_raw: list[float] = []
    for k, ym in enumerate(ym_list):
        prev_ym = ym_list[max(0, k - 1)]
        fm = fred_monthly[prev_ym]
        lagged_credit_raw.append(fm["baa"] - fm["gs10"])
    credit_z36 = rolling_zscore(lagged_credit_raw, window=36, min_periods=24)

    m_wealth = [daily_wealth[month_end_idx[ym]] for ym in ym_list]
    rows: list[dict] = []

    for k, ym in enumerate(ym_list):
        if k < 13:
            continue
        di = month_end_idx[ym]
        if vol21[di] is None or vol63[di] is None or hi252[di] is None:
            continue

        sma10 = sum(m_wealth[k - 9: k + 1]) / 10.0
        sma10_prev3 = sum(m_wealth[k - 12: k - 2]) / 10.0
        eq_ret_1m = m_wealth[k] / m_wealth[k - 1] - 1.0

        # Contemporaneous 1-month T-bill yield for cash accounting
        tb_curr = fred_monthly[ym]["tb3ms"]
        tbill_ret_1m = (1.0 + max(0.0, tb_curr) / 100.0) ** (1.0 / 12.0) - 1.0

        # Strictly +1 month lagged FRED macro indicators
        fm_lag = fred_monthly[ym_list[k - 1]]
        fm_lag13 = fred_monthly[ym_list[k - 13]]
        cpi_prev = fm_lag13["cpi"] if fm_lag13["cpi"] > 0 else fm_lag["cpi"]

        cal = shmita_features(daily_days[di])

        # Forward 6-month target (strictly future: k+1 .. k+6)
        target_def: int | None = None
        fwd_dd: float | None = None
        fwd_excess: float | None = None
        if k + FWD_HORIZON_MONTHS < len(ym_list):
            end_di = month_end_idx[ym_list[k + FWD_HORIZON_MONTHS]]
            win = daily_wealth[di: end_di + 1]
            if len(win) >= 90:
                pk = win[0]
                mdd = 0.0
                for wv in win:
                    pk = max(pk, wv)
                    mdd = min(mdd, wv / pk - 1.0)
                fwd_dd = mdd
                fwd_eq = m_wealth[k + FWD_HORIZON_MONTHS] / m_wealth[k] - 1.0
                fwd_tb = 1.0
                for j in range(1, FWD_HORIZON_MONTHS + 1):
                    tb_j = (1.0 + max(0.0, fred_monthly[ym_list[k + j]]["tb3ms"]) / 100.0) ** (1.0 / 12.0)
                    fwd_tb *= tb_j
                fwd_tb -= 1.0
                fwd_excess = max(-0.25, min(0.25, fwd_eq - fwd_tb))
                target_def = int(mdd <= FWD_DD_THRESHOLD or fwd_eq < fwd_tb)

        rows.append(
            {
                "ym": ym,
                "date": daily_days[di],
                "sp500_wealth": round(m_wealth[k], 4),
                "eq_ret_1m": eq_ret_1m,
                "tbill_ret_1m": tbill_ret_1m,
                "tb3ms_pct": round(tb_curr, 2),
                "gs10_pct": round(fm_lag["gs10"], 2),
                "baa_pct": round(fm_lag["baa"], 2),
                "fedfunds_pct": round(fm_lag["fedfunds"], 2),
                "px_to_sma10": m_wealth[k] / sma10 - 1.0,
                "above_sma10": int(m_wealth[k] > sma10),
                "sma10_slope_3m": sma10 / sma10_prev3 - 1.0,
                "ret_3m": m_wealth[k] / m_wealth[k - 3] - 1.0,
                "ret_6m": m_wealth[k] / m_wealth[k - 6] - 1.0,
                "ret_12m": m_wealth[k] / m_wealth[k - 12] - 1.0,
                "dd_from_52w_high": m_wealth[k] / hi252[di] - 1.0,
                "vol_21d": vol21[di],
                "vol_63d": vol63[di],
                "vol_ratio_21_63": vol21[di] / max(1e-6, vol63[di]),
                "term_spread_10y_3m": fm_lag["gs10"] - fm_lag["tb3ms"],
                "credit_spread_baa_10y": lagged_credit_raw[k],
                "credit_spread_z36": credit_z36[k],
                "fedfunds_chg_12m": fm_lag["fedfunds"] - fm_lag13["fedfunds"],
                "cpi_yoy": fm_lag["cpi"] / cpi_prev - 1.0,
                "sahm_rule": fm_lag["sahm"],
                **cal,
                "fwd_6m_max_dd": fwd_dd,
                "fwd_6m_excess_ret": fwd_excess,
                "target_defensive": target_def,
            }
        )
    return rows


def _ym_months_apart(ym_a: str, ym_b: str) -> int:
    ya, ma = int(ym_a[:4]), int(ym_a[5:7])
    yb, mb = int(ym_b[:4]), int(ym_b[5:7])
    return (yb - ya) * 12 + (mb - ma)


def run_walk_forward_ablation(rows: list[dict]) -> dict:
    """
    Runs 5-fold purged expanding-window walk-forward training across
    ElasticNet_LR and Shallow_GBDT x (Model_A_Base, Model_B_Calendar, Model_C_Placebo).
    Enforces >= 6-month purge gap and >= 3/5 fold Calendar Gate.
    """
    labeled = [r for r in rows if r["target_defensive"] is not None]
    factories = {
        "ElasticNet_LR": lambda: ElasticNetLogistic(C=0.2, l1_ratio=0.5),
        "Shallow_GBDT": lambda: ShallowGBDT(n_estimators=85, learning_rate=0.04, min_samples_leaf=32, reg_lambda=5.0),
    }

    fold_metrics: list[dict] = []
    oos_by_ym: dict[str, dict[str, float]] = {}

    for algo_name, factory in factories.items():
        for set_name, feats in ABLATION_FEATURE_SETS.items():
            key = f"{algo_name}__{set_name}"
            for fold_name, train_end, test_start, test_end in WALK_FORWARD_FOLDS:
                tr = [r for r in labeled if r["ym"] <= train_end]
                te = [r for r in labeled if test_start <= r["ym"] <= test_end]
                if len(tr) < 40 or not te:
                    continue
                gap_mo = _ym_months_apart(tr[-1]["ym"], te[0]["ym"])
                if gap_mo < FWD_HORIZON_MONTHS:
                    raise AssertionError(f"Purge gap violated in {fold_name}: {gap_mo} months")

                X_tr = [[float(r[f]) for f in feats] for r in tr]
                y_tr = [int(r["target_defensive"]) for r in tr]
                X_te = [[float(r[f]) for f in feats] for r in te]
                y_te = [int(r["target_defensive"]) for r in te]

                model = factory().fit(X_tr, y_tr)
                probs = model.predict_proba(X_te)
                for r, p in zip(te, probs):
                    oos_by_ym.setdefault(r["ym"], {})[key] = p

                fold_metrics.append(
                    {
                        "algo": algo_name,
                        "ablation": set_name,
                        "fold": fold_name,
                        "n_train": len(tr),
                        "n_test": len(te),
                        "brier": round(brier_score(y_te, probs), 4),
                        "logloss": round(log_loss_score(y_te, probs), 4),
                        "roc_auc": round(roc_auc(y_te, probs), 4),
                    }
                )

    common_yms = sorted(
        ym for ym, d in oos_by_ym.items()
        if len(d) == len(factories) * len(ABLATION_FEATURE_SETS)
    )
    row_by_ym = {r["ym"]: r for r in labeled}
    y_oos = [int(row_by_ym[ym]["target_defensive"]) for ym in common_yms]

    ablation_summary: list[dict] = []
    gate_decisions: dict[str, bool] = {}

    for algo_name in factories:
        b_wins = 0
        folds_seen = sorted({m["fold"] for m in fold_metrics if m["algo"] == algo_name})
        for fn in folds_seen:
            fb = {
                m["ablation"]: m["brier"]
                for m in fold_metrics
                if m["algo"] == algo_name and m["fold"] == fn
            }
            if (
                "Model_B_Calendar" in fb
                and fb["Model_B_Calendar"] < fb.get("Model_A_Base", 9.0)
                and fb["Model_B_Calendar"] < fb.get("Model_C_Placebo", 9.0)
            ):
                b_wins += 1
        gate_decisions[algo_name] = b_wins >= 3

        for set_name in ABLATION_FEATURE_SETS:
            key = f"{algo_name}__{set_name}"
            p_oos = [oos_by_ym[ym][key] for ym in common_yms]
            ablation_summary.append(
                {
                    "algo": algo_name,
                    "ablation": set_name,
                    "pooled_brier": round(brier_score(y_oos, p_oos), 4),
                    "pooled_logloss": round(log_loss_score(y_oos, p_oos), 4),
                    "pooled_auc": round(roc_auc(y_oos, p_oos), 4),
                    "b_wins_vs_a_and_c": b_wins if set_name == "Model_B_Calendar" else None,
                    "pass_calendar_gate": (b_wins >= 3) if set_name == "Model_B_Calendar" else None,
                }
            )

    best_row = min(ablation_summary, key=lambda r: r["pooled_brier"]) if ablation_summary else {"algo": "ElasticNet_LR"}
    best_algo = best_row["algo"]
    use_cal = gate_decisions.get(best_algo, False)
    chosen_set = "Model_B_Calendar" if use_cal else "Model_A_Base"
    chosen_feats = ABLATION_FEATURE_SETS[chosen_set]

    # Fit production model on all labeled history and score all rows (including latest live month!)
    X_all_lab = [[float(r[f]) for f in chosen_feats] for r in labeled]
    y_all_lab = [int(r["target_defensive"]) for r in labeled]
    prod_model = factories[best_algo]().fit(X_all_lab, y_all_lab)

    # Also fit ElasticNet_LR on chosen_feats so signed linear drivers are always transparent
    lr_explain = ElasticNetLogistic(C=0.2, l1_ratio=0.5).fit(X_all_lab, y_all_lab)
    signed_drivers = {f: round(w, 4) for f, w in zip(chosen_feats, lr_explain.coef_)}
    if best_algo == "Shallow_GBDT":
        raw_imp = {f: round(w, 4) for f, w in zip(chosen_feats, prod_model.feature_importances_)}
    else:
        raw_imp = signed_drivers

    all_probs = prod_model.predict_proba([[float(r[f]) for f in chosen_feats] for r in rows])
    chosen_oos_key = f"{best_algo}__{chosen_set}"
    for r, p_in in zip(rows, all_probs):
        # Use strictly out-of-sample prediction wherever available; live tail uses trained prod_model
        r["p_defensive"] = round(oos_by_ym.get(r["ym"], {}).get(chosen_oos_key, p_in), 4)

    return {
        "algo": best_algo,
        "feature_set": chosen_set,
        "calendar_gate_passed": use_cal,
        "features": chosen_feats,
        "drivers": raw_imp,
        "signed_drivers": signed_drivers,
        "fold_metrics": fold_metrics,
        "ablation_summary": ablation_summary,
        "oos_yms": common_yms,
        "oos_by_ym": oos_by_ym,
    }


# ── Portfolio Sizing & Tax-Aware Monthly Backtest ────────────────────────────

def prob_to_equity_weight(p_defensive: float, mode: str = "conservative") -> float:
    if mode == "conservative":
        if p_defensive < 0.45:
            return 1.00
        if p_defensive < 0.65:
            return 0.90
        return 0.80
    if mode == "aggressive":
        if p_defensive <= 0.40:
            return 1.00
        if p_defensive >= 0.75:
            return 0.20
        return 1.00 - 0.80 * (p_defensive - 0.40) / 0.35
    raise ValueError(f"Unknown mode: {mode}")


def simulate_core_portfolio(
    eq_rets: list[float],
    tb_rets: list[float],
    target_weights: list[float],
    cfg: PortfolioConfig = PortfolioConfig(),
    taxable: bool = False,
) -> dict:
    """Monthly simulator with 1-month execution lag, 10% deadband, slippage & LTCG tax."""
    eq_val = cfg.initial_capital
    eq_basis = cfg.initial_capital
    cash_val = 0.0
    turnover_sum = 0.0
    curve: list[float] = []

    for i, (er, tr) in enumerate(zip(eq_rets, tb_rets)):
        w_tgt = 1.0 if i == 0 else target_weights[i - 1]   # 1-month execution lag
        total = eq_val + cash_val
        w_curr = eq_val / total if total > 0 else 0.0

        if abs(w_tgt - w_curr) >= cfg.rebalance_deadband:
            trade = (total * w_tgt) - eq_val
            cost = abs(trade) * (cfg.core_slippage_bps / 10_000.0)
            turnover_sum += abs(trade) / max(1e-9, total)

            if trade < 0:
                sell_amt = -trade
                frac = sell_amt / max(1e-9, eq_val)
                basis_sold = eq_basis * frac
                gain = max(0.0, sell_amt - basis_sold)
                tax = gain * cfg.ltcg_tax_rate if taxable else 0.0
                eq_val -= sell_amt
                eq_basis -= basis_sold
                cash_val += max(0.0, sell_amt - tax - cost)
            else:
                buy_amt = min(trade, cash_val)
                net_buy = max(0.0, buy_amt - cost)
                cash_val -= buy_amt
                eq_val += net_buy
                eq_basis += net_buy

        eq_val *= 1.0 + er
        cash_val *= 1.0 + tr * (1.0 - cfg.ord_income_tax_rate if taxable else 1.0)
        curve.append(eq_val + cash_val)

    if not curve:
        return {"final_post_liq": cfg.initial_capital, "cagr_pct": 0.0, "ann_vol_pct": 0.0,
                "max_dd_pct": 0.0, "calmar": 0.0, "sharpe": 0.0, "ann_turnover_pct": 0.0}

    final_pre_liq = curve[-1]
    final_tax = max(0.0, eq_val - eq_basis) * cfg.ltcg_tax_rate if taxable else 0.0
    final_post_liq = final_pre_liq - final_tax

    n_yrs = max(1e-6, len(curve) / 12.0)
    cagr = (final_post_liq / cfg.initial_capital) ** (1.0 / n_yrs) - 1.0
    pk = cfg.initial_capital
    max_dd = 0.0
    m_rets: list[float] = []
    prev = cfg.initial_capital
    for v in curve:
        pk = max(pk, v)
        max_dd = min(max_dd, v / pk - 1.0)
        m_rets.append(v / prev - 1.0)
        prev = v

    mu_m = sum(m_rets) / len(m_rets)
    sd_m = math.sqrt(sum((x - mu_m) ** 2 for x in m_rets) / max(1, len(m_rets) - 1))
    ann_vol = sd_m * math.sqrt(12.0)
    excess = [mr - tr for mr, tr in zip(m_rets, tb_rets)]
    ex_mu = sum(excess) / len(excess)
    ex_sd = math.sqrt(sum((x - ex_mu) ** 2 for x in excess) / max(1, len(excess) - 1))
    sharpe = (ex_mu * 12.0) / max(1e-9, ex_sd * math.sqrt(12.0))
    calmar = cagr / abs(max_dd) if max_dd < 0 else 0.0

    return {
        "final_post_liq": round(final_post_liq, 2),
        "cagr_pct": round(cagr * 100.0, 2),
        "ann_vol_pct": round(ann_vol * 100.0, 2),
        "max_dd_pct": round(max_dd * 100.0, 2),
        "calmar": round(calmar, 3),
        "sharpe": round(sharpe, 3),
        "ann_turnover_pct": round((turnover_sum / n_yrs) * 100.0, 1),
    }


def run_oos_strategy_table(rows: list[dict], wf: dict) -> list[dict]:
    """Compare OOS ML strategies vs. Buy & Hold, 10M SMA, and Strict Shmita."""
    row_by_ym = {r["ym"]: r for r in rows}
    yms = [ym for ym in wf["oos_yms"] if ym in row_by_ym]
    if not yms:
        return []
    eq_r = [row_by_ym[ym]["eq_ret_1m"] for ym in yms]
    tb_r = [row_by_ym[ym]["tbill_ret_1m"] for ym in yms]

    schedules: dict[str, list[float]] = {
        "Buy & Hold (100% S&P 500)": [1.0 for _ in yms],
        "10-Month (200-Day) SMA Filter": [float(row_by_ym[ym]["above_sma10"]) for ym in yms],
        "Strict Shmita Calendar (100% T-Bills Yr 7)": [1.0 - float(row_by_ym[ym]["is_shmita_year"]) for ym in yms],
    }
    best_base = f"{wf['algo']}__Model_A_Base"
    best_cal = f"{wf['algo']}__Model_B_Calendar"
    for label, key in [("ML Base Macro", best_base), ("ML Macro + Calendar", best_cal)]:
        if all(key in wf["oos_by_ym"][ym] for ym in yms):
            ps = [wf["oos_by_ym"][ym][key] for ym in yms]
            schedules[f"{label} (80/20 Tilt)"] = [prob_to_equity_weight(p, "conservative") for p in ps]
            schedules[f"{label} (Dynamic IRA)"] = [prob_to_equity_weight(p, "aggressive") for p in ps]

    out: list[dict] = []
    cfg = PortfolioConfig()
    for name, w in schedules.items():
        for acct, is_tax in [("IRA / Tax-Free", False), ("Taxable (15% LTCG)", True)]:
            out.append({"strategy": name, "account": acct, **simulate_core_portfolio(eq_r, tb_r, w, cfg, is_tax)})
    out.sort(key=lambda r: (r["account"], -r["calmar"]))
    return out


# ── Phase 2 & 3: OHLCV Crowd-vs-Pro Fingerprint & Divergence Index D ─────────

def compute_subpenny_mroib(trades: list[dict]) -> list[dict]:
    """
    Boehmer et al. sub-penny retail order imbalance (MROIB) for off-exchange TRF ticks.
    Excludes [0.40, 0.60] cent institutional dark-pool midpoints.
    """
    by_day: dict[str, list[float]] = {}
    for t in trades:
        sub_penny = round((float(t["price"]) * 100.0) % 1.0, 4)
        sz = float(t["size"])
        day = str(t["timestamp"])[:10]
        acc = by_day.setdefault(day, [0.0, 0.0])
        if 0.60 < sub_penny < 0.999:
            acc[0] += sz
        elif 0.001 < sub_penny < 0.40:
            acc[1] += sz
    days = sorted(by_day)
    mroibs = [
        (by_day[d][0] - by_day[d][1]) / (by_day[d][0] + by_day[d][1])
        if (by_day[d][0] + by_day[d][1]) > 0 else 0.0
        for d in days
    ]
    zs = rolling_zscore(mroibs, window=20, min_periods=5)
    return [{"day": d, "mroib": round(m, 4), "z_retail_mroib": round(z, 3)} for d, m, z in zip(days, mroibs, zs)]


def compute_ohlcv_fingerprint(
    days: list[str],
    opens: list[float],
    highs: list[float],
    lows: list[float],
    closes: list[float],
    volumes: list[float],
    bench_days: list[str],
    bench_closes: list[float],
) -> dict | None:
    """
    Universal daily OHLCV Crowd-vs-Pro Microstructure Fingerprint:
      - z_retail: Overnight gap chase + abnormal volume surge + fading gap churn.
      - z_pro: Closing-auction CLV conviction confirmed by 5-day benchmark trend.
      - vwap_5d exhaustion check + 14-day ATR stop distance.
    """
    n = len(days)
    if n < 22:
        return None

    bench_map = dict(zip(bench_days, bench_closes))
    aligned_bench: list[float] = []
    last_b = bench_closes[0] if bench_closes else 100.0
    for d in days:
        if d in bench_map:
            last_b = bench_map[d]
        aligned_bench.append(last_b)

    log_vols = [math.log1p(max(0.0, v)) for v in volumes]
    vol_z = rolling_zscore(log_vols, window=20, min_periods=5)

    retail_raw: list[float] = []
    pro_raw: list[float] = []
    vwap_5d: list[float] = []
    tr_list: list[float] = []

    for i in range(n):
        prev_c = closes[i - 1] if i > 0 else closes[i]
        o, h, lo, c, v = opens[i], highs[i], lows[i], closes[i], volumes[i]
        rng = h - lo
        gap = (o / prev_c - 1.0) if prev_c > 0 else 0.0
        ret_1d = (c / prev_c - 1.0) if prev_c > 0 else 0.0
        intra = (c / o - 1.0) if o > 0 else 0.0
        clv = (((c - lo) - (h - c)) / rng) if rng > 1e-9 else 0.0

        v_win = volumes[max(0, i - 19): i + 1]
        v_avg = sum(v_win) / len(v_win) if v_win else 1.0
        rel_vol = (v / v_avg) if v_avg > 0 else 1.0

        sign_gap = 1.0 if gap > 0 else (-1.0 if gap < 0 else 0.0)
        sign_ret = 1.0 if ret_1d > 0 else (-1.0 if ret_1d < 0 else 0.0)
        churn = rel_vol if (rel_vol > 1.8 and gap > 0.015 and intra < 0) else 0.0
        retail_raw.append(sign_gap * abs(gap) * 10.0 + 0.5 * vol_z[i] * sign_ret + churn)

        b_ret5 = (aligned_bench[i] / aligned_bench[i - 5] - 1.0) if i >= 5 and aligned_bench[i - 5] > 0 else 0.0
        s_ret5 = (c / closes[i - 5] - 1.0) if i >= 5 and closes[i - 5] > 0 else b_ret5
        pro_raw.append(clv * min(2.5, max(0.5, rel_vol)) + 15.0 * (0.4 * s_ret5 + 0.6 * b_ret5))

        # 5-day rolling VWAP
        w0 = max(0, i - 4)
        num_vw = sum(((highs[k] + lows[k] + closes[k]) / 3.0) * volumes[k] for k in range(w0, i + 1))
        den_vw = sum(volumes[k] for k in range(w0, i + 1))
        vwap_5d.append(num_vw / den_vw if den_vw > 0 else c)

        tr = max(h - lo, abs(h - prev_c), abs(lo - prev_c))
        tr_list.append(tr)

    z_ret = rolling_zscore(retail_raw, window=20, min_periods=10)
    z_pro = rolling_zscore(pro_raw, window=20, min_periods=10)
    atr_14 = sum(tr_list[-14:]) / min(14, len(tr_list))
    last_c = closes[-1]
    prev_c = closes[-2]
    exhausted = bool((last_c < vwap_5d[-1]) or (last_c < lows[-2]))
    atr_pct = atr_14 / max(1e-9, last_c)

    v_avg20 = sum(volumes[-20:]) / 20.0 or 1.0
    return {
        "as_of": days[-1],
        "close": round(last_c, 2),
        "ret_1d_pct": round((last_c / prev_c - 1.0) * 100.0, 2) if prev_c > 0 else 0.0,
        "ret_5d_pct": round((last_c / closes[-6] - 1.0) * 100.0, 2) if n >= 6 and closes[-6] > 0 else 0.0,
        "ret_20d_pct": round((last_c / closes[-21] - 1.0) * 100.0, 2) if n >= 21 and closes[-21] > 0 else 0.0,
        "overnight_gap_pct": round((opens[-1] / prev_c - 1.0) * 100.0, 2) if prev_c > 0 else 0.0,
        "rel_vol": round(volumes[-1] / v_avg20, 2),
        "vwap_5d": round(vwap_5d[-1], 2),
        "exhausted": exhausted,
        "atr_14": round(atr_14, 3),
        "stop_distance_pct": round(atr_pct * 1.5 * 100.0, 2),
        "z_retail": round(z_ret[-1], 2),
        "z_pro": round(z_pro[-1], 2),
    }


def classify_divergence(
    z_attn: float, z_retail: float, z_pro: float, exhaustion_confirmed: bool
) -> tuple[float, str, str]:
    """
    Two-Sided Retail-Pro Divergence Index & 4-Regime Classifier:
      signed_attn = sign(z_retail) * max(0, z_attn)
      D_{i,t}     = (0.5 * signed_attn + 0.5 * z_retail) - z_pro
    """
    direction = 1.0 if z_retail >= 0.0 else -1.0
    signed_attn = direction * max(0.0, z_attn)
    d_score = (0.5 * signed_attn + 0.5 * z_retail) - z_pro

    if z_retail > 2.0 and z_pro < -1.5:
        return round(d_score, 2), "EXIT_LIQUIDITY_TRAP", "DE_RISK_TO_TBILLS"

    if d_score > 2.0 and z_pro <= 0.5:
        if exhaustion_confirmed:
            return round(d_score, 2), "WILD_GOOSE_EXHAUSTED", "FADE_MEAN_REVERT"
        return round(d_score, 2), "WILD_GOOSE_ACCELERATING", "WAIT_FOR_EXHAUSTION_DO_NOT_SHORT"

    if d_score < -2.0 and z_retail < -1.8 and z_pro >= -0.5:
        if exhaustion_confirmed:
            return round(d_score, 2), "WILD_GOOSE_PANIC_EXHAUSTED", "BUY_PANIC_REVERSAL"
        return round(d_score, 2), "WILD_GOOSE_PANIC_FALLING", "WAIT_FOR_STABILIZATION"

    if abs(z_attn) < 1.2 and z_pro > 1.5 and d_score < -1.5:
        return round(d_score, 2), "QUIET_PRO_REPOSITIONING", "FOLLOW_INSTITUTIONAL_TREND"

    if z_attn > 1.5 and abs(z_retail) > 1.5 and abs(z_pro) > 1.5 and (z_retail * z_pro > 0):
        return round(d_score, 2), "CONFIRMED_MACRO_SHOCK", "SKIP_1ST_ORDER_TRADE_2ND_ORDER"

    return round(d_score, 2), "NEUTRAL", "HOLD_CORE_ALLOCATION"
