"""Generate local-only Compose credentials without replacing existing settings."""
from pathlib import Path
from secrets import token_hex

root = Path(__file__).resolve().parents[1]
template = (root / ".env.example").read_text(encoding="utf-8")
with (root / ".env").open("x", encoding="utf-8") as output:
    for line in template.splitlines():
        print(line + (token_hex(32) if line.endswith("_PASSWORD=") else ""), file=output)
