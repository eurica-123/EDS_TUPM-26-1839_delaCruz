"""Stage 6b - two playable Plotly animations exported as self-contained HTML."""
import numpy as np
import plotly.graph_objects as go

from . import config

COLORS = {1: "#1f77b4", 2: "#ff7f0e", 3: "#2ca02c"}


def _play_controls(frame_ms, slider_prefix, slider_suffix=""):
    buttons = [{"type": "buttons", "direction": "left", "showactive": False,
                "x": 0.0, "y": -0.22, "xanchor": "left", "yanchor": "top",
                "buttons": [
                    {"label": "Play", "method": "animate",
                     "args": [None, {"frame": {"duration": frame_ms, "redraw": True},
                                     "fromcurrent": True, "transition": {"duration": 0}}]},
                    {"label": "Pause", "method": "animate",
                     "args": [[None], {"frame": {"duration": 0, "redraw": False},
                                       "mode": "immediate", "transition": {"duration": 0}}]}]}]
    slider = {"active": 0, "x": 0.18, "len": 0.8, "y": -0.12, "yanchor": "top",
              "currentvalue": {"prefix": slider_prefix, "suffix": slider_suffix}, "steps": []}
    return buttons, slider


def _step(name):
    return {"label": name, "method": "animate",
            "args": [[name], {"mode": "immediate", "frame": {"duration": 0, "redraw": True},
                              "transition": {"duration": 0}}]}


def animate_recovery_curves(df, path):
    """Animation 1: mean HR curve of each cooldown revealed second by second after the effort end."""
    horizon = int(config.HORIZON_S)
    secs = np.arange(horizon)
    cool = df[(df["phase"] == "cooldown") & (df["t_phase_s"] < horizon)].copy()
    cool["sec"] = np.floor(cool["t_phase_s"]).astype(int)
    means, counts, summary = {}, {}, {}
    for b, g in cool.groupby("bout"):
        wide = g.pivot_table(index="participant", columns="sec", values="hr_bpm", aggfunc="mean")
        wide = wide.reindex(columns=secs)
        means[int(b)] = wide.mean(axis=0, skipna=True).to_numpy(float)
        counts[int(b)] = int(wide.dropna(how="all").shape[0])
        m = means[int(b)]
        summary[int(b)] = {"n": counts[int(b)],
                           "hr_end": None if np.isnan(m[0]) else float(m[0]),
                           "hr_60": None if horizon <= 60 or np.isnan(m[60]) else float(m[60])}
    bouts = sorted(means)
    finite = np.concatenate([means[b][~np.isnan(means[b])] for b in bouts])
    y_lo, y_hi = float(np.floor(finite.min() - 5)), float(np.ceil(finite.max() + 5))

    steps = list(range(int(config.FRAME_STEP_S), horizon + 1, int(config.FRAME_STEP_S)))

    def frame_data(k):
        return [{"type": "scatter", "mode": "lines", "x": secs[:k].tolist(), "y": np.round(means[b][:k], 2).tolist()}
                for b in bouts]

    traces = [{**tr, "name": f"Cooldown {b} (n = {counts[b]})", "line": {"color": COLORS.get(b), "width": 3}}
              for tr, b in zip(frame_data(steps[0]), bouts)]
    frames = [{"name": str(k), "data": frame_data(k), "traces": list(range(len(bouts)))} for k in steps]
    buttons, slider = _play_controls(150, "Seconds since effort end: ", " s")
    slider["steps"] = [_step(str(k)) for k in steps]

    fig = go.Figure(data=traces, frames=frames, layout={
        "title": {"text": "Mean heart-rate recovery after each 30 s maximal effort"},
        "xaxis": {"title": {"text": "Seconds since end of effort (s)"}, "range": [0, horizon]},
        "yaxis": {"title": {"text": "Mean heart rate (bpm)"}, "range": [y_lo, y_hi]},
        "updatemenus": buttons, "sliders": [slider], "margin": {"b": 130},
        "legend": {"orientation": "h", "y": 1.02, "x": 0}})
    fig.write_html(str(path), include_plotlyjs=True, full_html=True, auto_play=False,
                   config={"displaylogo": False})
    return summary


def animate_cumulative_hrr(hrr, path):
    """Animation 2: participants added one at a time; dots = HRR60 values, diamonds = running means."""
    hrr = hrr.sort_values(["participant", "bout"]).reset_index(drop=True)
    rng = np.random.default_rng(config.RANDOM_SEED)
    hrr["x_jit"] = hrr["bout"] + rng.uniform(-0.18, 0.18, len(hrr))
    people = sorted(hrr["participant"].unique())
    y_lo = float(np.floor(hrr["hrr60_bpm"].min() - 5))
    y_hi = float(np.ceil(hrr["hrr60_bpm"].max() + 5))

    def frame_data(k):
        sub = hrr[hrr["participant"].isin(people[:k])]
        run = sub.groupby("bout")["hrr60_bpm"].mean()
        return [
            {"type": "scatter", "mode": "markers", "x": np.round(sub["x_jit"], 3).tolist(),
             "y": np.round(sub["hrr60_bpm"], 2).tolist(),
             "marker": {"color": [COLORS.get(int(b), "gray") for b in sub["bout"]], "size": 9, "opacity": 0.75}},
            {"type": "scatter", "mode": "markers", "x": [int(b) for b in run.index],
             "y": np.round(run.to_numpy(float), 2).tolist(),
             "marker": {"symbol": "diamond", "size": 16, "color": "white",
                        "line": {"color": "black", "width": 2}}},
        ]

    first = frame_data(1)
    traces = [{**first[0], "name": "Participant HRR60"}, {**first[1], "name": "Running mean"}]
    frames = [{"name": str(k), "data": frame_data(k), "traces": [0, 1],
               "layout": {"title": {"text": f"HRR60 by cooldown - {k} of {len(people)} participants included"}}}
              for k in range(1, len(people) + 1)]
    buttons, slider = _play_controls(700, "Participants included: ")
    slider["steps"] = [_step(str(k)) for k in range(1, len(people) + 1)]

    fig = go.Figure(data=traces, frames=frames, layout={
        "title": {"text": f"HRR60 by cooldown - 1 of {len(people)} participants included"},
        "xaxis": {"title": {"text": "Cooldown number"}, "range": [0.5, 3.5],
                  "tickvals": [1, 2, 3], "ticktext": ["Cooldown 1", "Cooldown 2", "Cooldown 3"]},
        "yaxis": {"title": {"text": "HRR60 (bpm)"}, "range": [y_lo, y_hi]},
        "updatemenus": buttons, "sliders": [slider], "margin": {"b": 130},
        "legend": {"orientation": "h", "y": 1.02, "x": 0}})
    fig.write_html(str(path), include_plotlyjs=True, full_html=True, auto_play=False,
                   config={"displaylogo": False})
    return {"participants": len(people)}
