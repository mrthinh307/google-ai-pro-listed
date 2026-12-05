"""Prevent concurrent project sessions from sharing the Frida server/port."""

import os
from pathlib import Path
import tempfile


class SessionLease:
    def __init__(self, path=None):
        self.path = Path(path) if path else Path(tempfile.gettempdir()) / "google-ai-pro-frida.lock"
        self.file = None

    def __enter__(self):
        stream = self.path.open("a+b")
        if stream.seek(0, os.SEEK_END) == 0:
            stream.write(b"0")
            stream.flush()
        stream.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            stream.close()
            raise RuntimeError("Another trial session is active. Finish it before scanning here.") from exc
        self.file = stream
        return self

    def __exit__(self, *_args):
        if self.file is not None:
            stream, self.file = self.file, None
            stream.close()  # Closing the handle releases the OS lock, even after a crash.
