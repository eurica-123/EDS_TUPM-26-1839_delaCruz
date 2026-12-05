"""Plain-language findings generated from the computed numbers (nothing is hard-coded)."""


def _f(v, d=1):
    return "undefined" if v is None else f"{v:.{d}f}"


def _strength(r):
    a = abs(r)
    return ("very weak" if a < 0.2 else "weak" if a < 0.4 else "moderate" if a < 0.6
            else "strong" if a < 0.8 else "very strong")


def build(stats, n_participants, curve_summary):
    d = stats["descriptive"]["hrr60_bpm"]
    p = stats["descriptive"]["peak_hr_bpm"]
    n = d["count"]
    t = {}

    s = (f"Across {n} recovery windows from {n_participants} participants, mean HRR60 was {_f(d['mean'])} bpm "
         f"(median {_f(d['median'])} bpm, sample SD {_f(d['std'])} bpm). Mean peak heart rate was "
         f"{_f(p['mean'])} bpm (median {_f(p['median'])} bpm, sample SD {_f(p['std'])} bpm). ")
    if d["mean"] is not None and d["median"] is not None and d["std"]:
        gap = d["mean"] - d["median"]
        if abs(gap) < 0.1 * d["std"]:
            s += "The mean and median are close, so both describe typical recovery similarly."
        else:
            s += (f"The mean is {abs(gap):.1f} bpm {'above' if gap > 0 else 'below'} the median, so a few "
                  f"{'high' if gap > 0 else 'low'} values pull the average.")
    t["descriptive"] = s

    g1 = d["skewness"]
    if g1 is None:
        sk = "Skewness is undefined for this sample."
    elif abs(g1) < 0.5:
        sk = f"HRR60 is roughly symmetric (skewness {g1:.2f})."
    elif g1 > 0:
        sk = f"HRR60 is right-skewed (skewness {g1:.2f}): a tail of unusually large recoveries."
    else:
        sk = f"HRR60 is left-skewed (skewness {g1:.2f}): a tail of unusually small recoveries."
    t["distribution"] = (f"{sk} The range is {_f(d['range'])} bpm and the interquartile range is "
                         f"{_f(d['iqr'])} bpm, so the middle half of windows spans that width.")

    t["outliers"] = (f"The 1.5 x IQR rule flagged {d['outlier_count']} of {n} HRR60 values and "
                     f"{p['outlier_count']} of {p['count']} peak-HR values. A flag is not a fault: it may be real "
                     "between-participant variation, an unusually hard or easy effort, or wrist-sensor "
                     "artifact. This analysis cannot tell which.")

    c = stats["correlation"]["all_windows"]
    if c["pearson_r"] is None:
        t["correlation"] = f"Correlation not computed: {c['note']}."
    else:
        r = c["pearson_r"]
        t["correlation"] = (f"Peak HR and HRR60 show a {_strength(r)} {'positive' if r > 0 else 'negative'} "
                            f"linear association (Pearson r = {r:.2f}, Spearman rho = {_f(c['spearman_rho'], 2)}, "
                            f"n = {c['n']} windows). Windows from the same participant are not independent, "
                            "and association does not show cause.")

    cmp_ = stats["comparison"]
    if cmp_["mean_diff"] is None:
        t["comparison"] = f"Comparison not computed: {cmp_['note']}."
    else:
        dif = cmp_["mean_diff"]
        t["comparison"] = (f"Mean HRR60 was {_f(cmp_['mean_a'])} bpm after cooldown {cmp_['bout_a']} and "
                           f"{_f(cmp_['mean_b'])} bpm after cooldown {cmp_['bout_b']} (n = {cmp_['n_a']} and "
                           f"{cmp_['n_b']}). Among {cmp_['n_pairs']} participants with both windows, cooldown "
                           f"{cmp_['bout_b']} was {abs(dif):.1f} bpm {'higher' if dif > 0 else 'lower'} on average "
                           f"(SD of differences {_f(cmp_['sd_diff'])} bpm). This describes the observed sample only.")

    t["hist"] = t["descriptive"] + " " + t["distribution"]
    meds = ", ".join(f"cooldown {b}: {_f(v['hrr60_bpm']['median'])} bpm (n = {v['hrr60_bpm']['count']})"
                     for b, v in stats["per_bout"].items())
    t["box"] = f"Median HRR60 by cooldown - {meds}. " + t["comparison"]
    t["scatter"] = t["correlation"]

    ends = [f"cooldown {b}: {v['hr_end']:.0f} to {v['hr_60']:.0f} bpm (n = {v['n']})"
            for b, v in sorted(curve_summary.items())
            if v["hr_end"] is not None and v["hr_60"] is not None]
    t["anim1"] = ("Each frame extends the mean heart-rate curve for the three cooldowns up to that second after "
                  "the end of a 30 s maximal effort (frame variable: seconds since effort end, s; axes are fixed). "
                  + ("Mean HR at the effort-end tag and 60 s later - " + "; ".join(ends) + "." if ends else ""))
    t["anim2"] = ("Each frame adds one participant (frame variable: cumulative participant count, not time). "
                  "Dots are individual HRR60 values, one per cooldown, and diamonds are running means. "
                  "The last frame matches the box plot.")
    return t
