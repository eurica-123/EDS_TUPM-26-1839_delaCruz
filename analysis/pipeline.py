"""Runs the eight stages in order and exports every result. Flask only calls run_pipeline()."""
import json
import math
import platform
import time
from datetime import datetime

import numpy as np
import pandas as pd

from . import animations, cleaner, config, interpret, loader, plots, stats

RESULTS_FILE = "results.json"


def _jsonable(o):
    if isinstance(o, dict):
        return {str(k): _jsonable(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_jsonable(v) for v in o]
    if isinstance(o, np.bool_):
        return bool(o)
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, (np.floating, float)):
        f = float(o)
        return None if math.isnan(f) or math.isinf(f) else f
    if isinstance(o, pd.Timestamp):
        return o.isoformat()
    return o


def load_cached_results():
    """Return the last saved results, or None when the analysis has not been run yet."""
    path = config.OUT_TABLES / RESULTS_FILE
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _filter_description():
    text = (f"{config.PROTOCOL.title()} protocol, cohort V1 (folders matching {config.COHORT_PATTERN}), "
            f"complete {config.EXPECTED_TAGS}-tag sequence, effort {config.EFFORT_RANGE_S[0]:.0f}-"
            f"{config.EFFORT_RANGE_S[1]:.0f} s and cooldown {config.COOLDOWN_RANGE_S[0]:.0f}-"
            f"{config.COOLDOWN_RANGE_S[1]:.0f} s")
    if config.INCLUDE_IDS:
        text += f", restricted to {len(config.INCLUDE_IDS)} assigned participants"
    return text


def run_pipeline():
    """Stages 1-6 and 8. Stage 7 (Present) is the Flask dashboard. Raises PipelineError subclasses."""
    timings = {}
    t_all = time.perf_counter()

    def stage(name, fn, *args):
        t0 = time.perf_counter()
        result = fn(*args)
        timings[name] = round(time.perf_counter() - t0, 4)
        return result

    for folder in (config.DATA_CLEAN, config.OUT_STATIC, config.OUT_ANIM, config.OUT_TABLES):
        folder.mkdir(parents=True, exist_ok=True)

    # 1 Load
    protocol_dir = loader.find_protocol_dir()
    raw, load_errors = stage("1_load", loader.load_recordings, protocol_dir)
    # 2 Standardize
    std, std_summary, std_excl = stage("2_standardize", cleaner.standardize, raw)
    # 3 Filter
    kept, filter_log, filter_excl = stage("3_filter", cleaner.apply_filter, std)
    # 4 Clean
    df, clean_summary, clean_excl = stage("4_clean", cleaner.clean, kept)
    # 5 Analyze
    hrr, window_excl = stage("5_analyze_hrr", stats.compute_hrr, df)
    st = stage("5_analyze_stats", stats.run_statistics, hrr)
    n_people = int(hrr["participant"].nunique())

    # 6 Visualize (graphs and animations come from the same cleaned/analysis data)
    t0 = time.perf_counter()
    figures = [
        {"file": "static/" + plots.plot_histogram(hrr, st), "title": "Histogram of HRR60",
         "question": "How is HRR60 distributed across all recovery windows?"},
        {"file": "static/" + plots.plot_boxplot(hrr), "title": "Boxplot of HRR60 by cooldown",
         "question": "Does HRR60 differ between the first, second and third cooldown?"},
        {"file": "static/" + plots.plot_scatter(hrr, st), "title": "Peak HR versus HRR60",
         "question": "Is a higher peak heart rate associated with a larger HRR60?"},
    ]
    curve_summary = animations.animate_recovery_curves(df, config.OUT_ANIM / "recovery_curves.html")
    animations.animate_cumulative_hrr(hrr, config.OUT_ANIM / "cumulative_hrr60.html")
    timings["6_visualize"] = round(time.perf_counter() - t0, 4)

    text = interpret.build(st, n_people, curve_summary)
    for fig, key in zip(figures, ("hist", "box", "scatter")):
        fig["finding"] = text[key]
    anims = [
        {"file": "animations/recovery_curves.html", "title": "Animation 1: recovery curves",
         "frame_variable": "Seconds since the end of the maximal effort (s), 0 to "
                           f"{config.HORIZON_S} s in {config.FRAME_STEP_S} s steps", "finding": text["anim1"]},
        {"file": "animations/cumulative_hrr60.html", "title": "Animation 2: cumulative HRR60 reveal",
         "frame_variable": "Cumulative participant count (cross-sectional frames, not time)",
         "finding": text["anim2"]},
    ]

    # 8 Export
    t0 = time.perf_counter()
    summary = {
        "recordings_readable": len(raw), "recordings_unreadable": len(load_errors),
        "recordings_after_standardize": len(std), "recordings_after_filter": len(kept),
        "recordings_after_clean": clean_summary["participants_kept"],
        "recovery_windows_possible": int(df.groupby(["participant", "bout"]).ngroups),
        "recovery_windows_valid": int(len(hrr)),
        **std_summary, **clean_summary,
    }
    exclusions = load_errors + std_excl + filter_excl + clean_excl + window_excl
    outliers = st["outliers"]
    df.to_csv(config.DATA_CLEAN / "cleaned_hr_windows.csv", index=False)
    hrr.to_csv(config.OUT_TABLES / "hrr_results.csv", index=False)
    rows = [{"variable": v, "group": "all", **s} for v, s in st["descriptive"].items()]
    for b, per in st["per_bout"].items():
        rows += [{"variable": v, "group": f"cooldown_{b}", **s} for v, s in per.items()]
    pd.DataFrame(rows).to_csv(config.OUT_TABLES / "descriptive_stats.csv", index=False)
    pd.DataFrame([st["comparison"]]).to_csv(config.OUT_TABLES / "group_comparison.csv", index=False)
    pd.DataFrame([{"measure": k, "value": v} for k, v in summary.items()]).to_csv(
        config.OUT_TABLES / "cleaning_summary.csv", index=False)
    pd.DataFrame(filter_log).to_csv(config.OUT_TABLES / "filter_log.csv", index=False)
    pd.DataFrame(exclusions, columns=["participant", "bout", "stage", "reason"]).to_csv(
        config.OUT_TABLES / "exclusions.csv", index=False)
    pd.DataFrame(outliers, columns=["variable", "participant", "bout", "value"]).to_csv(
        config.OUT_TABLES / "outliers.csv", index=False)
    timings["8_export"] = round(time.perf_counter() - t0, 4)

    meta = {
        "title": config.PROJECT_TITLE, "topic_id": config.TOPIC_ID, "dataset": config.DATASET,
        "dataset_folder": protocol_dir.parents[1].name if len(protocol_dir.parents) > 1 else protocol_dir.name,
        "subset": _filter_description(), "n_participants": n_people, "n_windows": int(len(hrr)),
        "n_cleaned_rows": int(len(df)), "hr_rows_loaded": int(sum(len(r["hr"]) for r in std)),
        "run_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "elapsed_s": round(time.perf_counter() - t_all, 3), "stage_timings_s": timings,
        "environment": {"python": platform.python_version(), "numpy": np.__version__,
                        "pandas": pd.__version__, "os": platform.system()},
        "hrr_definition": (f"HRR60 = HR_peak - HR(t_peak + {config.HRR_S:.0f} s), in bpm. The peak is the highest "
                           f"HR from the effort start to {config.PEAK_LAG_S:.0f} s after the effort end."),
        "cleaning_rules": [
            "Duplicate recordings (identical HR series) removed, first kept.",
            f"HR outside {config.HR_MIN:.0f}-{config.HR_MAX:.0f} bpm flagged invalid and set to missing.",
            f"Missing runs up to {config.MAX_GAP_FILL_S} s linearly interpolated; longer runs stay missing.",
            "Recordings whose tag timing does not fit the protocol excluded with the reason shown.",
            "Windows with missing HR in the peak window or too short for the look-ahead excluded.",
        ],
    }
    preview = df.head(15).round(2).to_dict(orient="records")
    results = _jsonable({
        "meta": meta, "cleaning_summary": summary, "filter_log": filter_log, "exclusions": exclusions,
        "stats": st, "interpretation": text, "figures": figures, "animations": anims, "preview": preview,
        "hrr_rows": hrr.round(2).to_dict(orient="records"),
    })
    results["meta"]["elapsed_s"] = round(time.perf_counter() - t_all, 3)
    (config.OUT_TABLES / RESULTS_FILE).write_text(json.dumps(results, indent=2), encoding="utf-8")
    return results
