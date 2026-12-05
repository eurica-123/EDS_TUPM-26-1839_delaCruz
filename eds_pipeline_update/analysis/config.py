"""All adjustable settings in one place. Change the filter here, then press Refresh results."""
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_RAW = BASE_DIR / "data" / "raw"
DATA_CLEAN = BASE_DIR / "data" / "cleaned"
OUT_STATIC = BASE_DIR / "outputs" / "static"
OUT_ANIM = BASE_DIR / "outputs" / "animations"
OUT_TABLES = BASE_DIR / "outputs" / "tables"

PROJECT_TITLE = "Heart Rate Recovery After Maximal-Effort Cycling Measured by a Wrist-Worn Wearable"
TOPIC_ID = "BIO-01"

DATASET = {
    "title": "Wearable Device Dataset from Induced Stress and Structured Exercise Sessions",
    "authors": "Hongn, A., Bosch, F., Prado, L., & Bonomini, P.",
    "year": 2025,
    "version": "1.0.1",
    "provider": "PhysioNet",
    "doi": "10.13026/he0v-tf17",
    "license": "Open Data Commons Attribution License v1.0",
}

# ---- unique filter (Stage 3) -------------------------------------------------
PROTOCOL = "ANAEROBIC"               # folder name inside Wearable_Dataset
COHORT_PATTERN = r"^S\d{2}$"         # first cohort (V1); S16_a and S16_b do not match
INCLUDE_IDS = None                   # e.g. ["S01", "S02", "S03"] for an instructor-assigned subset
EXPECTED_TAGS = 7                    # 3 efforts + 3 cooldowns need 7 button presses
N_BOUTS = 3

# ---- cleaning rules (Stage 4) ------------------------------------------------
HR_MIN, HR_MAX = 30.0, 220.0         # bpm outside this range is flagged invalid and set to missing
MAX_GAP_FILL_S = 5                   # missing runs up to this length are linearly interpolated
EFFORT_RANGE_S = (20.0, 60.0)        # accepted duration of a maximal effort (protocol: 30 s)
COOLDOWN_RANGE_S = (180.0, 300.0)    # accepted duration of a cooldown (protocol: 4 min)

# ---- analysis definitions (Stage 5) -----------------------------------------
PEAK_LAG_S = 20.0                    # peak is searched from effort start to this many s after effort end
HRR_S = 60.0                         # HRR60 = HR_peak - HR(t_peak + 60 s)
DDOF = 1                             # sample variance and standard deviation
IQR_K = 1.5                          # outlier rule: outside Q1 - 1.5 IQR and Q3 + 1.5 IQR
COMPARE_BOUTS = (1, 3)               # the two comparison groups: cooldown 1 vs cooldown 3

# ---- animation ---------------------------------------------------------------
HORIZON_S = 180                      # seconds of cooldown shown in animation 1
FRAME_STEP_S = 5
RANDOM_SEED = 0                      # only used for plot jitter, so figures are reproducible
