"""Network-disabled parser daemon. Receives only bounded, untrusted documents."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from uuid import UUID

from .resume_exchange import MAX_RESULT, Exchange
from .resume_storage import MAX_BYTES


def process(exchange, lease):
    request = exchange.read(lease, "working", MAX_BYTES + 512)
    header, data = request.split(b"\n", 1)
    meta = json.loads(header)
    if len(data) > MAX_BYTES or hashlib.sha256(data).hexdigest() != meta["digest"]:
        return {"status": "retry", "blocks": []}
    with tempfile.TemporaryFile() as output:
        try:
            result = subprocess.run(
                [sys.executable, "-B", "-m", "services.api.resume_parse", meta["media"]],
                input=data, stdout=output, stderr=subprocess.DEVNULL, timeout=20,
                env={"PATH": os.defpath, "PYTHONPATH": "/app", "PYTHONDONTWRITEBYTECODE": "1"},
                check=False,
            )
        except subprocess.TimeoutExpired:
            return {"status": "retry", "blocks": []}
        if result.returncode:
            return {"status": "retry", "blocks": []}
        output.seek(0)
        raw = output.read(MAX_RESULT + 1)
        if len(raw) > MAX_RESULT:
            return {"status": "retry", "blocks": []}
        return json.loads(raw)


def once(exchange):
    for entry in sorted(exchange.root.iterdir()):
        if not entry.name.endswith(".request"):
            continue
        try:
            lease = UUID(hex=entry.name[:-8])
            if entry.name != lease.hex + ".request":
                continue
            os.replace(entry, exchange.path(lease, "working"))
        except (ValueError, FileNotFoundError):
            continue
        try:
            result = process(exchange, lease)
        except (OSError, ValueError, KeyError, TypeError, RecursionError):
            result = {"status": "retry", "blocks": []}
        try:
            if exchange.path(lease, "working").exists():
                raw = json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode()
                if len(raw) > MAX_RESULT:
                    raw = b'{"status":"retry","blocks":[]}'
                exchange.write(lease, "result", raw)
        except OSError:
            pass
        finally:
            exchange.path(lease, "working").unlink(missing_ok=True)
        return True
    return False


def main():
    exchange = Exchange()
    while True:
        if not once(exchange):
            time.sleep(0.2)


if __name__ == "__main__":
    main()
