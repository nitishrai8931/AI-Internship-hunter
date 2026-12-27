"""Private filesystem transport between the worker and network-isolated parser."""
import json
import os
import time
from pathlib import Path
from uuid import UUID

from .resume_storage import MAX_BYTES

MAX_RESULT = 2 * 1024 * 1024


class Exchange:
    def __init__(self, root=None):
        self.root = Path(root or os.environ.get("PARSE_EXCHANGE_ROOT", "/private/parse"))
        if not self.root.is_absolute() or self.root.is_symlink():
            raise ValueError("Invalid exchange root")

    def path(self, lease, suffix):
        if not isinstance(lease, UUID) or suffix not in ("request", "working", "result", "tmp"):
            raise ValueError("Invalid exchange key")
        return self.root / (lease.hex + "." + suffix)

    def write(self, lease, suffix, data):
        tmp = self.path(lease, "tmp")
        fd = os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0), 0o600)
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.path(lease, suffix))
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise

    def read(self, lease, suffix, maximum):
        fd = os.open(self.path(lease, suffix), os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        with os.fdopen(fd, "rb") as f:
            data = f.read(maximum + 1)
        if len(data) > maximum:
            raise ValueError("Exchange limit")
        return data

    def submit(self, lease, media, digest, data):
        if not 0 < len(data) <= MAX_BYTES or len(digest) != 32:
            raise ValueError("Invalid request")
        header = json.dumps({"media": media, "digest": digest.hex()}).encode()
        self.write(lease, "request", header + b"\n" + data)

    def wait(self, lease, timeout=35):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                return json.loads(self.read(lease, "result", MAX_RESULT))
            except FileNotFoundError:
                time.sleep(0.2)
        raise TimeoutError("Parser unavailable")

    def cleanup(self, lease):
        for suffix in ("request", "working", "result", "tmp"):
            self.path(lease, suffix).unlink(missing_ok=True)
