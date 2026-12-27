"""Private, immutable objects addressed only by server-generated UUIDs."""
import hashlib
import os
from pathlib import Path
from uuid import UUID

MAX_BYTES = 10 * 1024 * 1024


class LocalStorage:
    def __init__(self, root=None):
        self.root = Path(root or os.environ.get("RESUME_STORAGE_ROOT", "/private/resumes"))
        if not self.root.is_absolute() or self.root.is_symlink():
            raise ValueError("Invalid private storage root")

    def path(self, key):
        if not isinstance(key, UUID):
            raise TypeError("Invalid object key")
        return self.root / key.hex

    def put(self, key, data):
        if not 0 < len(data) <= MAX_BYTES:
            raise ValueError("Invalid size")
        path = self.path(key)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(path, flags, 0o600)
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
        except BaseException:
            path.unlink(missing_ok=True)
            raise
        return hashlib.sha256(data).digest()

    def read(self, key, expected_digest):
        fd = os.open(self.path(key), os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        with os.fdopen(fd, "rb") as f:
            data = f.read(MAX_BYTES + 1)
        if not 0 < len(data) <= MAX_BYTES or hashlib.sha256(data).digest() != expected_digest:
            raise ValueError("Object integrity failure")
        return data

    def remove_unreferenced(self, key):
        self.path(key).unlink(missing_ok=True)
