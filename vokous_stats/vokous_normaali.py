"""Show ten-minute counts of candidate opening times outside 06:00–09:59."""

from pathlib import Path
import sys

if __name__ == "__main__":
    directory = Path(__file__).resolve().parent
    sys.path.insert(0, str(directory.parent))
    from telemetrics.cli import run

    run("meetings", session=directory / "Answer_polls",
        defaults={"plot": True, "bin_minutes": 10, "exclude_hours": (6, 7, 8, 9)},
        legacy_cache_dir=directory / "cache")
