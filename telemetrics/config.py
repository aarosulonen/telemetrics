"""Local configuration and CLI defaults."""
import os
from pathlib import Path

_SOURCE_ROOT = Path(__file__).resolve().parents[1]
ROOT = _SOURCE_ROOT if (_SOURCE_ROOT / "telegram_tools.py").is_file() else Path.cwd()


def session_path(name):
    current = ROOT / name
    legacy = ROOT / "poll_voters" / name
    if not current.with_suffix(".session").exists() and legacy.with_suffix(".session").exists():
        return legacy
    return current


def load_credentials(api_file=None):
    api_id = os.environ.get("TELEGRAM_API_ID")
    api_hash = os.environ.get("TELEGRAM_API_HASH")
    if not api_id and not api_hash:
        if api_file is None:
            api_file = ROOT / "api.txt"
            legacy = ROOT / "poll_voters" / "api.txt"
            if not api_file.exists() and legacy.exists():
                api_file = legacy
        try:
            parts = Path(api_file).read_text(encoding="utf-8").split()
        except FileNotFoundError:
            raise ValueError("Set TELEGRAM_API_ID and TELEGRAM_API_HASH, or create api.txt.") from None
        if len(parts) != 2:
            raise ValueError("api.txt must contain an API ID and API hash separated by whitespace.")
        api_id, api_hash = parts
    if not api_id or not api_hash:
        raise ValueError("Set both TELEGRAM_API_ID and TELEGRAM_API_HASH.")
    try:
        api_id = int(api_id)
    except ValueError:
        raise ValueError("TELEGRAM_API_ID must be a positive integer.") from None
    if api_id <= 0:
        raise ValueError("TELEGRAM_API_ID must be a positive integer.")
    return api_id, api_hash
