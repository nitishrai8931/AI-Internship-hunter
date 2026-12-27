"""Explicit maintenance for old unreferenced objects. Defaults to dry-run."""
import argparse
import os
import time
from pathlib import Path
from uuid import UUID

from sqlalchemy import create_engine, text

from .resume_storage import LocalStorage
from .resume_worker import ScanSettings

MIN_AGE = 24 * 60 * 60


def reconcile(root, referenced, apply=False, now=None):
    now = time.time() if now is None else now
    count = 0
    with os.scandir(root) as entries:
        for entry in entries:
            try:
                key = UUID(hex=entry.name)
            except ValueError:
                continue
            if key.hex != entry.name or not entry.is_file(follow_symlinks=False):
                continue
            info = entry.stat(follow_symlinks=False)
            if now - info.st_mtime < MIN_AGE or referenced(key):
                continue
            if apply:
                # The root is private and object keys are never reused.
                Path(entry.path).unlink(missing_ok=True)
            count += 1
    return count


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    engine = create_engine(ScanSettings().url(), hide_parameters=True, pool_pre_ping=True)
    storage = LocalStorage()

    def referenced(key):
        with engine.begin() as conn:
            return bool(conn.scalar(text("SELECT app.resume_object_referenced(:key)"), {"key": key}))

    try:
        count = reconcile(storage.root, referenced, args.apply)
        print(f"Unreferenced old objects: {count}; mode={'apply' if args.apply else 'dry-run'}")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
