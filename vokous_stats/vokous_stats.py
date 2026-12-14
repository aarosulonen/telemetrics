"""Show an hourly chart of candidate meeting opening times."""

from pathlib import Path
import sys

if __name__ == "__main__":
    directory = Path(__file__).resolve().parent
    sys.path.insert(0, str(directory.parent))
    from telemetrics.cli import run

    run("meetings", session=directory / "Answer_polls",
        defaults={"plot": True}, legacy_cache_dir=directory / "cache")
