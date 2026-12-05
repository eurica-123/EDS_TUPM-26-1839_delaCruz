"""Optional pipeline runner: python main.py"""
from analysis.errors import PipelineError
from analysis.pipeline import run_pipeline

if __name__ == "__main__":
    try:
        res = run_pipeline()
    except PipelineError as exc:
        raise SystemExit(f"Analysis failed: {exc}")
    m = res["meta"]
    print(f"Done in {m['elapsed_s']} s: {m['n_participants']} participants, {m['n_windows']} recovery windows.")
    print("Stage timings (s):", m["stage_timings_s"])
