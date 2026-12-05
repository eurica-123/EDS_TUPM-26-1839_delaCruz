"""Stage 6a - three static graphs (histogram, boxplot, scatter) saved as PNG."""
import matplotlib

matplotlib.use("Agg")  # no display needed; safe inside Flask
import matplotlib.pyplot as plt
from matplotlib.ticker import MaxNLocator
import numpy as np

from . import config

COLORS = {1: "#1f77b4", 2: "#ff7f0e", 3: "#2ca02c"}


def _save(fig, name):
    config.OUT_STATIC.mkdir(parents=True, exist_ok=True)
    path = config.OUT_STATIC / name
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return name


def plot_histogram(hrr, stats):
    x = hrr["hrr60_bpm"].to_numpy(float)
    d = stats["descriptive"]["hrr60_bpm"]
    fig, ax = plt.subplots(figsize=(7, 4.5))
    ax.hist(x, bins=min(max(int(np.ceil(np.sqrt(len(x)))), 5), 20), color="#90caf9", edgecolor="#0d47a1")
    ax.axvline(d["mean"], color="#d32f2f", ls="--", label=f"Mean {d['mean']:.1f} bpm")
    ax.axvline(d["median"], color="#2e7d32", ls=":", label=f"Median {d['median']:.1f} bpm")
    ax.set_xlabel("HRR60 (bpm)")
    ax.set_ylabel("Number of recovery windows")
    ax.yaxis.set_major_locator(MaxNLocator(integer=True))
    ax.set_title(f"Distribution of HRR60 (n = {len(x)} windows)")
    ax.legend()
    ax.grid(alpha=0.3)
    return _save(fig, "hrr60_histogram.png")


def plot_boxplot(hrr):
    bouts = sorted(hrr["bout"].unique())
    data = [hrr.loc[hrr["bout"] == b, "hrr60_bpm"].to_numpy(float) for b in bouts]
    rng = np.random.default_rng(config.RANDOM_SEED)
    fig, ax = plt.subplots(figsize=(7, 4.5))
    ax.boxplot(data, widths=0.5, showfliers=False)
    for i, (b, vals) in enumerate(zip(bouts, data), start=1):
        ax.scatter(i + rng.uniform(-0.12, 0.12, len(vals)), vals, s=22, alpha=0.7, color=COLORS.get(b, "gray"))
    ax.set_xticks(range(1, len(bouts) + 1))
    ax.set_xticklabels([f"Cooldown {b}\n(n = {len(v)})" for b, v in zip(bouts, data)])
    ax.set_ylabel("HRR60 (bpm)")
    ax.set_title("HRR60 by cooldown (whiskers: 1.5 x IQR; dots: participants)")
    ax.grid(alpha=0.3, axis="y")
    return _save(fig, "hrr60_boxplot_by_cooldown.png")


def plot_scatter(hrr, stats):
    fig, ax = plt.subplots(figsize=(7, 4.5))
    for b in sorted(hrr["bout"].unique()):
        g = hrr[hrr["bout"] == b]
        ax.scatter(g["peak_hr_bpm"], g["hrr60_bpm"], s=34, color=COLORS.get(b, "gray"),
                   alpha=0.8, label=f"Cooldown {b}")
    c = stats["correlation"]["all_windows"]
    title = "Peak heart rate vs HRR60"
    if c["pearson_r"] is not None:
        slope, intercept = np.polyfit(hrr["peak_hr_bpm"], hrr["hrr60_bpm"], 1)
        xs = np.linspace(hrr["peak_hr_bpm"].min(), hrr["peak_hr_bpm"].max(), 50)
        ax.plot(xs, slope * xs + intercept, color="black", lw=1.2,
                label=f"Linear fit (r = {c['pearson_r']:.2f}, n = {c['n']})")
        title += f" (Pearson r = {c['pearson_r']:.2f})"
    ax.set_xlabel("Peak heart rate (bpm)")
    ax.set_ylabel("HRR60 (bpm)")
    ax.set_title(title)
    ax.legend()
    ax.grid(alpha=0.3)
    return _save(fig, "peak_hr_vs_hrr60_scatter.png")
