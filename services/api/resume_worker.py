"""Restricted quarantine scanner. Only a real configured ClamAV can release files."""
import logging
import os
import socket
import struct
import time
from typing import Literal

from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from .config import DatabaseSettings
from .resume_storage import LocalStorage

log = logging.getLogger(__name__)


class ScanSettings(DatabaseSettings):
    postgres_user: Literal["hunter_scan"] = "hunter_scan"


class ClamAV:
    def __init__(self, host, port=3310, timeout=20):
        if not host:
            raise ValueError("Scanner host required")
        self.host, self.port, self.timeout = host, port, timeout

    @staticmethod
    def receive(sock):
        result = bytearray()
        while len(result) < 4096:
            chunk = sock.recv(1024)
            if not chunk:
                break
            result.extend(chunk)
            if b"\0" in chunk:
                break
        if b"\0" not in result:
            raise OSError("Incomplete scanner response")
        return bytes(result).split(b"\0", 1)[0]

    def ping(self):
        with socket.create_connection((self.host, self.port), self.timeout) as sock:
            sock.settimeout(self.timeout)
            sock.sendall(b"zPING\0")
            if self.receive(sock) != b"PONG":
                raise OSError("Scanner unavailable")

    def scan(self, data):
        with socket.create_connection((self.host, self.port), self.timeout) as sock:
            sock.settimeout(self.timeout)
            deadline = time.monotonic() + self.timeout
            def remaining():
                seconds = deadline - time.monotonic()
                if seconds <= 0:
                    raise TimeoutError("Scanner deadline")
                sock.settimeout(seconds)
            remaining()
            sock.sendall(b"zINSTREAM\0")
            for start in range(0, len(data), 65536):
                part = data[start:start + 65536]
                remaining()
                sock.sendall(struct.pack(">I", len(part)) + part)
            remaining()
            sock.sendall(struct.pack(">I", 0))
            remaining()
            result = self.receive(sock)
            if result == b"stream: OK":
                return "clean"
            if result.startswith(b"stream: ") and result.endswith(b" FOUND"):
                return "rejected"
            raise OSError("Scanner failed")


def process_one(engine, storage, scanner):
    # Do not claim work while the scanner is unavailable.
    scanner.ping()
    with engine.begin() as conn:
        job = conn.execute(text("SELECT * FROM app.claim_resume()")).first()
    if job is None:
        return False
    try:
        data = storage.read(job.object_key, bytes(job.digest))
        outcome = scanner.scan(data)
        if outcome not in ("clean", "rejected"):
            outcome = "retry"
    except (OSError, ValueError, TimeoutError):
        outcome = "retry"
    with engine.begin() as conn:
        conn.execute(text("SELECT app.finish_resume(:v,:l,:r)"),
                     {"v": job.version_id, "l": job.lease, "r": outcome})
    return True


def main():
    scanner = ClamAV(os.environ.get("RESUME_SCANNER_HOST", ""))
    engine = create_engine(ScanSettings().url(), hide_parameters=True, pool_pre_ping=True,
                           connect_args={"connect_timeout": 3, "options": "-c statement_timeout=3000"})
    storage = LocalStorage()
    while True:
        try:
            worked = process_one(engine, storage, scanner)
        except (OSError, ValueError, SQLAlchemyError):
            log.warning("Resume scanner unavailable; quarantined files remain protected")
            worked = False
        if not worked:
            time.sleep(10)


if __name__ == "__main__":
    main()
