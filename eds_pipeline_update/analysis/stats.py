"""Stage 5 - Analyze. NumPy does the statistics; pandas only prepares the data."""
import numpy as np
import pandas as pd

from . import config
from .errors import EmptySubsetError, InsufficientDataError

VARIABLES = {"peak_hr_bpm": "Peak heart rate (bpm)", "hrr60_bpm": "HRR60 (bpm)"}


# ------------------------------------------------------------------ HRR60 per window
def compute_hrr(df):
    """HRR60 = HR_peak - HR(t_peak + 60 s), one value per participant and cooldown.

    The peak is the highest HR from the effort start to PEAK_LAG_S after the effort end
    (wrist HR lags the effort). Ties take the earliest sample. Windows with missing samples
    in the peak window, or too short for the 60 s look-ahead, are excluded with a reason.
    """
    rows, excluded = [], []
    for (pid, bout), g in df.groupby(["participant", "bout"], sort=True):
        g = g.sort_values("t_since_effort_end_s")
        tau = g["t_since_effort_end_s"].to_numpy(float)
        hr = g["hr_bpm"].to_numpy(float)
        step = float(np.median(np.diff(tau))) if len(tau) > 1 else 1.0
        in_peak = tau <= config.PEAK_LAG_S
        if np.isnan(hr[in_peak]).any():
            excluded.append({"participant": pid, "bout": int(bout), "stage": "5 Analyze",
                             "reason": "missing heart rate inside the peak window"})
            continue
        k = int(np.argmax(hr[in_peak]))
        t_peak, peak = float(tau[in_peak][k]), float(hr[in_peak][k])
        target = t_peak + config.HRR_S
        if target > tau.max() + 1e-9:
            excluded.append({"participant": pid, "bout": int(bout), "stage": "5 Analyze",
                             "reason": f"cooldown ends before {config.HRR_S:.0f} s after the peak"})
            continue
        j = int(np.argmin(np.abs(tau - target)))
        if abs(tau[j] - target) > step or np.isnan(hr[j]):
            excluded.append({"participant": pid, "bout": int(bout), "stage": "5 Analyze",
                             "reason": f"no valid HR sample {config.HRR_S:.0f} s after the peak"})
            continue
        rows.append({"participant": pid, "bout": int(bout), "peak_hr_bpm": peak,
                     "t_peak_s": t_peak, "hr_after_60s_bpm": float(hr[j]),
                     "hrr60_bpm": peak - float(hr[j]),
                     "effort_s": float(-tau.min()), "cooldown_s": float(tau.max() + step)})
    if not rows:
        raise InsufficientDataError("No recovery window had enough valid data to compute HRR60.")
    return pd.DataFrame(rows), excluded


# ------------------------------------------------------------------ statistics helpers
def skewness(x):
    """Fisher-Pearson moment coefficient g1 = m3 / m2**1.5 (population moments, as SciPy's default)."""
    x = np.asarray(x, float)
    if x.size < 3:
        return None
    m2 = float(np.mean((x - x.mean()) ** 2))
    return None if m2 == 0 else float(np.mean((x - x.mean()) ** 3) / m2 ** 1.5)


def iqr_fences(x, k=None):
    k = config.IQR_K if k is None else k
    q1, q3 = np.percentile(x, [25, 75])
    return float(q1 - k * (q3 - q1)), float(q3 + k * (q3 - q1))


def describe(x, ddof=None):
    """Descriptive statistics. A statistic that cannot be computed is None (never 0)."""
    ddof = config.DDOF if ddof is None else ddof
    x = np.asarray(x, float)
    x = x[~np.isnan(x)]
    keys = ["mean", "median", "std", "variance", "skewness", "min", "max", "range",
            "q1", "q3", "iqr", "lower_fence", "upper_fence", "outlier_count"]
    out = {k: None for k in keys}
    out["count"] = int(x.size)
    if x.size == 0:
        return out
    q1, q3 = np.percentile(x, [25, 75])
    lo, hi = iqr_fences(x)
    out.update(mean=float(x.mean()), median=float(np.median(x)), min=float(x.min()),
               max=float(x.max()), range=float(np.ptp(x)), q1=float(q1), q3=float(q3),
               iqr=float(q3 - q1), lower_fence=lo, upper_fence=hi,
               outlier_count=int(((x < lo) | (x > hi)).sum()), skewness=skewness(x))
    if x.size > ddof:
        out["std"] = float(x.std(ddof=ddof))
        out["variance"] = float(x.var(ddof=ddof))
    return out


def correlation(x, y):
    x, y = np.asarray(x, float), np.asarray(y, float)
    ok = ~(np.isnan(x) | np.isnan(y))
    x, y = x[ok], y[ok]
    res = {"n": int(x.size), "pearson_r": None, "spearman_rho": None, "note": ""}
    if x.size < 3:
        res["note"] = "fewer than 3 pairs, coefficient not computed"
    elif np.ptp(x) == 0 or np.ptp(y) == 0:
        res["note"] = "one variable is constant, coefficient undefined"
    else:
        res["pearson_r"] = float(np.corrcoef(x, y)[0, 1])
        rx, ry = pd.Series(x).rank().to_numpy(), pd.Series(y).rank().to_numpy()
        res["spearman_rho"] = float(np.corrcoef(rx, ry)[0, 1])
    return res


def compare_bouts(hrr, a, b):
    """Paired comparison of HRR60 between cooldown a and cooldown b (same participants)."""
    wide = hrr.pivot(index="participant", columns="bout", values="hrr60_bpm")
    res = {"bout_a": a, "bout_b": b, "n_a": 0, "n_b": 0, "n_pairs": 0, "mean_a": None,
           "mean_b": None, "mean_diff": None, "sd_diff": None, "dz": None, "note": ""}
    if a not in wide.columns or b not in wide.columns:
        res["note"] = "one comparison group has no valid windows"
        return res
    res["n_a"], res["n_b"] = int(wide[a].notna().sum()), int(wide[b].notna().sum())
    pair = wide[[a, b]].dropna()
    res["n_pairs"] = int(len(pair))
    res["mean_a"], res["mean_b"] = float(wide[a].mean()), float(wide[b].mean())
    if len(pair) < 2:
        res["note"] = "fewer than 2 complete pairs, paired statistics not computed"
        return res
    diff = (pair[b] - pair[a]).to_numpy(float)
    res["mean_diff"] = float(diff.mean())
    res["sd_diff"] = float(diff.std(ddof=config.DDOF))
    res["dz"] = float(diff.mean() / res["sd_diff"]) if res["sd_diff"] > 0 else None
    return res


def run_statistics(hrr):
    if len(hrr) < 3:
        raise InsufficientDataError("Fewer than 3 valid HRR60 windows; statistics would not be meaningful.")
    descriptive = {c: describe(hrr[c]) for c in VARIABLES}
    per_bout = {int(b): {c: describe(g[c]) for c in VARIABLES} for b, g in hrr.groupby("bout")}
    corr = {"all_windows": correlation(hrr["peak_hr_bpm"], hrr["hrr60_bpm"])}
    for b, g in hrr.groupby("bout"):
        corr[f"cooldown_{int(b)}"] = correlation(g["peak_hr_bpm"], g["hrr60_bpm"])
    outliers = []
    for col in VARIABLES:
        x = hrr[col].to_numpy(float)
        lo, hi = iqr_fences(x[~np.isnan(x)])
        for _, r in hrr[(hrr[col] < lo) | (hrr[col] > hi)].iterrows():
            outliers.append({"variable": col, "participant": r["participant"],
                             "bout": int(r["bout"]), "value": float(r[col])})
    a, b = config.COMPARE_BOUTS
    return {
        "descriptive": descriptive, "per_bout": per_bout, "correlation": corr,
        "comparison": compare_bouts(hrr, a, b), "outliers": outliers,
        "definitions": {
            "variance_sd": "Sample variance and standard deviation (NumPy ddof=1); variance is in bpm squared.",
            "skewness": "Fisher-Pearson moment coefficient g1 = m3 / m2^1.5 using population moments.",
            "outlier_rule": "Flag values below Q1 - 1.5 IQR or above Q3 + 1.5 IQR (NumPy linear percentiles).",
            "correlation": "Pearson r (linear) with Spearman rho as a rank-based check; windows from the "
                           "same participant are not independent.",
            "comparison": "Paired difference (later cooldown minus earlier cooldown) over participants "
                          "with both windows; dz = mean difference / SD of differences.",
        },
    }
