"""Stage 1 - Load: read the approved raw files and verify the required files exist."""
from pathlib import Path

from . import config
from .errors import DataNotFoundError

REQUIRED_FILES = ("HR.csv", "tags.csv")


def find_protocol_dir(root=None, protocol=None) -> Path:
    """Locate the ANAEROBIC folder anywhere under data/raw."""
    root = Path(root or config.DATA_RAW)
    protocol = protocol or config.PROTOCOL
    if not root.exists():
        raise DataNotFoundError(
            f"Raw data folder not found: {root}. Download the dataset into data/raw (see README)."
        )
    for candidate in sorted(root.rglob(protocol)):
        if candidate.is_dir():
            return candidate
    raise DataNotFoundError(
        f"No '{protocol}' folder found under {root}. Extract the PhysioNet zip into data/raw."
    )


def _read_lines(path: Path):
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    while lines and not lines[-1].strip():
        lines.pop()
    return [ln.strip() for ln in lines]


def load_recordings(protocol_dir: Path):
    """Read HR.csv and tags.csv of every participant folder as raw text (no conversion yet).

    Returns (records, load_errors). A participant with a missing or unreadable file is
    reported in load_errors instead of stopping the whole run.
    """
    folders = sorted(p for p in Path(protocol_dir).iterdir() if p.is_dir())
    if not folders:
        raise DataNotFoundError(f"No participant folders inside {protocol_dir}.")

    records, load_errors = [], []
    for folder in folders:
        missing = [name for name in REQUIRED_FILES if not (folder / name).is_file()]
        if missing:
            load_errors.append({"participant": folder.name, "bout": "", "stage": "1 Load",
                                "reason": "missing file(s): " + ", ".join(missing)})
            continue
        try:
            hr_lines = _read_lines(folder / "HR.csv")
            tag_lines = _read_lines(folder / "tags.csv")
        except (OSError, UnicodeDecodeError) as exc:
            load_errors.append({"participant": folder.name, "bout": "", "stage": "1 Load",
                                "reason": f"could not read files ({exc.__class__.__name__})"})
            continue
        if len(hr_lines) < 3:
            load_errors.append({"participant": folder.name, "bout": "", "stage": "1 Load",
                                "reason": "HR.csv has fewer than 3 lines (start time, rate, values)"})
            continue
        records.append({"id": folder.name, "hr_lines": hr_lines, "tag_lines": tag_lines})

    if not records:
        raise DataNotFoundError("No readable recordings were found (see exclusions for the reasons).")
    return records, load_errors
