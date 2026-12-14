"""Prevent this tool from using the same Telethon session concurrently."""

from contextlib import contextmanager
from pathlib import Path
import os


@contextmanager
def session_lock(session):
    session_file = session if session.endswith(".session") else f"{session}.session"
    lock_file = Path(f"{session_file}.lock").resolve()
    with lock_file.open("a+b") as stream:
        stream.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise ValueError(f"Cannot lock session {session_file!r}: {error}") from error
        yield
