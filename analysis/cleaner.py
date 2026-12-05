"""Stages 2-4 - Standardize, Filter and Clean. Raw files are never modified."""
import hashlib
import re

import numpy as np
import pandas as pd

from . import config
from .errors import EmptySubsetError


def _parse_dt(values):
    series = pd.Series(list(values), dtype="object")
    try:
        return pd.to_datetime(series, format="ISO8601", errors="coerce")
    except (ValueError, TypeError):
        return pd.to_datetime(series, errors="coerce")


# --------------------------------------------------------------------------- Stage 2
def standardize(records):
    """Convert text to numbers and timestamps; count every conversion failure.

    HR.csv layout (Empatica E4): line 1 = start time, line 2 = sampling rate in Hz,
    then one heart-rate value (bpm) per sample. tags.csv = one timestamp per button press.
    Tag times become seconds since the HR recording start. Heart rate is already in bpm.
    """
    out, excluded = [], []
    summary = {"hr_values_read": 0, "hr_conversion_failures": 0,
               "tag_values_read": 0, "tag_conversion_failures": 0}
    for rec in records:
        start = _parse_dt([rec["hr_lines"][0]]).iloc[0]
        fs = pd.to_numeric(pd.Series([rec["hr_lines"][1]]), errors="coerce").iloc[0]
        if pd.isna(start) or pd.isna(fs) or fs <= 0:
            excluded.append({"participant": rec["id"], "bout": "", "stage": "2 Standardize",
                             "reason": "invalid HR header (start time or sampling rate)"})
            continue
        hr = pd.to_numeric(pd.Series(rec["hr_lines"][2:], dtype="object"), errors="coerce")
        hr_failures = int(hr.isna().sum())
        if rec["tag_lines"]:
            tags = _parse_dt(rec["tag_lines"])
            tags_s = (tags - start).dt.total_seconds().to_numpy(float)
        else:
            tags_s = np.array([], dtype=float)
        tag_failures = int(np.isnan(tags_s).sum())

        summary["hr_values_read"] += int(len(hr))
        summary["hr_conversion_failures"] += hr_failures
        summary["tag_values_read"] += int(len(tags_s))
        summary["tag_conversion_failures"] += tag_failures
        out.append({"id": rec["id"], "start": start, "fs": float(fs),
                    "hr": hr.to_numpy(float), "tags_s": tags_s})
    return out, summary, excluded


# --------------------------------------------------------------------------- Stage 3
def apply_filter(records):
    """Apply the approved unique filter in Python. Each condition is logged with its stage."""
    log, excluded = [], []
    current = list(records)

    def step(condition, keep, why):
        nonlocal current
        before, kept = len(current), []
        for rec in current:
            if keep(rec):
                kept.append(rec)
            else:
                excluded.append({"participant": rec["id"], "bout": "", "stage": "3 Filter",
                                 "reason": why(rec)})
        current = kept
        log.append({"condition": condition, "stage": "3 Filter", "before": before, "after": len(kept)})

    pattern = re.compile(config.COHORT_PATTERN)
    step(f"Cohort V1: folder name matches {config.COHORT_PATTERN}",
         lambda r: bool(pattern.match(r["id"])),
         lambda r: "outside cohort V1 or a split recording (name does not match pattern)")
    if config.INCLUDE_IDS:
        wanted = set(config.INCLUDE_IDS)
        step(f"Assigned participant list ({len(wanted)} IDs)",
             lambda r: r["id"] in wanted, lambda r: "not in the assigned participant list")
    step(f"Complete event sequence: exactly {config.EXPECTED_TAGS} tags",
         lambda r: len(r["tags_s"]) == config.EXPECTED_TAGS,
         lambda r: f"{len(r['tags_s'])} tags found, {config.EXPECTED_TAGS} expected")

    if not current:
        raise EmptySubsetError("The unique filter retained no recordings. Check COHORT_PATTERN, "
                               "INCLUDE_IDS and EXPECTED_TAGS in analysis/config.py.")
    return current, log, excluded


# --------------------------------------------------------------------------- Stage 4
def _fill_short_gaps(hr, max_gap):
    hr = hr.copy()
    missing = np.isnan(hr)
    filled, i, n = 0, 0, len(hr)
    while i < n:
        if not missing[i]:
            i += 1
            continue
        j = i
        while j < n and missing[j]:
            j += 1
        run = j - i
        if i > 0 and j < n and run <= max_gap:
            hr[i:j] = np.interp(np.arange(i, j), [i - 1, j], [hr[i - 1], hr[j]])
            filled += run
        i = j
    return hr, filled


def _timing_problem(t, duration_s):
    if np.isnan(t).any():
        return "a tag timestamp could not be converted"
    if t[0] < 0 or (np.diff(t) <= 0).any():
        return "tags are not in increasing order after the recording start"
    if t[-1] > duration_s:
        return "the last tag is after the end of the HR recording"
    lo_e, hi_e = config.EFFORT_RANGE_S
    lo_c, hi_c = config.COOLDOWN_RANGE_S
    for b in range(config.N_BOUTS):
        effort = t[2 * b + 1] - t[2 * b]
        cool = t[2 * b + 2] - t[2 * b + 1]
        if not lo_e <= effort <= hi_e:
            return f"effort {b + 1} lasts {effort:.0f} s (accepted {lo_e:.0f}-{hi_e:.0f} s)"
        if not lo_c <= cool <= hi_c:
            return f"cooldown {b + 1} lasts {cool:.0f} s (accepted {lo_c:.0f}-{hi_c:.0f} s)"
    return None


def _window_frame(pid, bout, hr, fs, i0, i1, i2):
    parts = []
    for phase, idx, ref in (("effort", np.arange(i0, i1), i0), ("cooldown", np.arange(i1, i2), i1)):
        parts.append(pd.DataFrame({
            "participant": pid, "bout": bout, "phase": phase,
            "t_phase_s": (idx - ref) / fs,
            "t_since_effort_end_s": (idx - i1) / fs,
            "hr_bpm": hr[idx],
        }))
    return pd.concat(parts, ignore_index=True)


def clean(records):
    """Flag invalid values, fill only short gaps, drop duplicates, validate timing, cut windows.

    Rules (documented, applied in this order):
    1. Duplicate recordings (identical HR series) are removed, keeping the first.
    2. HR outside HR_MIN-HR_MAX is flagged invalid and set to missing (never to zero).
    3. Missing runs up to MAX_GAP_FILL_S seconds are linearly interpolated; longer runs stay missing.
    4. Recordings whose tag timing does not match the protocol are excluded with the reason.
    5. Each bout is cut into an effort window and a cooldown window; duplicate rows are dropped.
    """
    frames, excluded, seen = [], [], {}
    summary = {"duplicate_recordings_removed": 0, "invalid_hr_flagged": 0,
               "short_gap_values_interpolated": 0, "duplicate_rows_removed": 0}
    for rec in records:
        hr, fs = rec["hr"].copy(), rec["fs"]
        digest = hashlib.md5(hr.tobytes()).hexdigest()
        if digest in seen:
            summary["duplicate_recordings_removed"] += 1
            excluded.append({"participant": rec["id"], "bout": "", "stage": "4 Clean",
                             "reason": f"duplicate of recording {seen[digest]}"})
            continue
        seen[digest] = rec["id"]

        invalid = (hr < config.HR_MIN) | (hr > config.HR_MAX)
        summary["invalid_hr_flagged"] += int(invalid.sum())
        hr[invalid] = np.nan
        hr, filled = _fill_short_gaps(hr, int(round(config.MAX_GAP_FILL_S * fs)))
        summary["short_gap_values_interpolated"] += int(filled)

        problem = _timing_problem(rec["tags_s"], len(hr) / fs)
        if problem:
            excluded.append({"participant": rec["id"], "bout": "", "stage": "4 Clean", "reason": problem})
            continue

        t = rec["tags_s"]
        for b in range(config.N_BOUTS):
            i0, i1, i2 = (int(round(t[k] * fs)) for k in (2 * b, 2 * b + 1, 2 * b + 2))
            frames.append(_window_frame(rec["id"], b + 1, hr, fs, i0, i1, i2))

    if not frames:
        raise EmptySubsetError("Cleaning left no usable recordings. See the exclusion table for reasons.")
    df = pd.concat(frames, ignore_index=True)
    dup = df.duplicated(subset=["participant", "bout", "phase", "t_phase_s"])
    summary["duplicate_rows_removed"] = int(dup.sum())
    df = df.loc[~dup].reset_index(drop=True)
    summary["missing_hr_remaining"] = int(df["hr_bpm"].isna().sum())
    summary["final_rows"] = int(len(df))
    summary["participants_kept"] = int(df["participant"].nunique())
    return df, summary, excluded
