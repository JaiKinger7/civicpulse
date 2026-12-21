"""Central configuration for CivicPulse."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"


def db_path() -> Path:
    """SQLite file location. Can be overridden with CIVICPULSE_DB (used by tests)."""
    return Path(os.environ.get("CIVICPULSE_DB", BASE_DIR / "civicpulse.db"))


# Numeric value of each severity label (0..1). This is the starting impact S_i.
SEVERITY_LEVELS = {"Low": 0.25, "Medium": 0.50, "High": 0.75, "Critical": 1.00}

INCIDENT_TYPES = [
    "Power failure",
    "Equipment breakdown",
    "Flooding",
    "Fire",
    "Cyber / control-system outage",
    "Communication outage",
    "Other",
]

# Impacts below this are ignored (treated as negligible) to keep results readable.
MIN_IMPACT = 0.05

# Risk-level thresholds applied to risk = effective_impact * criticality.
LEVEL_THRESHOLDS = [("Critical", 0.65), ("High", 0.40), ("Medium", 0.20), ("Low", 0.0)]

METHODS = {
    "max_path": "Strongest single dependency path (conservative, never double counts)",
    "noisy_or": "Combine all incoming dependencies as independent causes (noisy-OR)",
}
