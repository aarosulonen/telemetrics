"""Count reacted messages per visible Telegram peer."""

from pathlib import Path
import sys

if __name__ == "__main__":
    directory = Path(__file__).resolve().parent
    sys.path.insert(0, str(directory.parent))
    from telemetrics.cli import run

    run("reactors", session=directory / "Answer_polls",
        defaults={"show": True})
