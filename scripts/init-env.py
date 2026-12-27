"""Initialize missing local secrets, retaining existing settings and comments."""
import os
from pathlib import Path
from secrets import token_hex

root = Path(__file__).resolve().parents[1]
target = root / ".env"
template = (root / ".env.example").read_text(encoding="utf-8")
existing = target.read_text(encoding="utf-8") if target.exists() else ""
keys = {line.partition("=")[0].strip() for line in existing.splitlines()}
additions = []
for line in template.splitlines():
    key, _, value = line.partition("=")
    if key and key not in keys:
        additions.append(f"{key}={token_hex(32) if key.endswith('_PASSWORD') else value}")

if additions:
    fd = os.open(target, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    with os.fdopen(fd, "a", encoding="utf-8") as output:
        if existing and not existing.endswith("\n"):
            output.write("\n")
        output.write("\n".join(additions) + "\n")
