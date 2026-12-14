"""Publish reports only after their contents have been written successfully."""

from contextlib import contextmanager
import os
from pathlib import Path
from tempfile import NamedTemporaryFile


@contextmanager
def atomic_text_output(path, *, newline=None):
    """Keep the previous report on failure; stage in the destination directory."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", newline=newline,
                                dir=path.parent, prefix=f".{path.name}.",
                                suffix=".tmp", delete=False) as stream:
            temporary = Path(stream.name)
            yield stream
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
