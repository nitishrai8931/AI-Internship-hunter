"""Check tracked files for common credential signatures and forbidden artifacts."""
import re
import subprocess
import sys
from pathlib import Path

SIGNATURES = (
    rb"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----",
    rb"gh[pousr]_[A-Za-z0-9_]{30,}",
    rb"AKIA[0-9A-Z]{16}",
    rb"sk-[A-Za-z0-9_-]{32,}",
)


def main():
    raw = subprocess.check_output(["git", "ls-files", "-z"])
    findings = []
    for name in filter(None, raw.decode("utf-8").split("\0")):
        path = Path(name)
        lower = name.lower()
        if (path.name.startswith(".env") and path.name != ".env.example"
                or lower.endswith((".dump", ".backup", ".pem", ".key", ".log"))
                or "/backups/" in "/" + lower):
            findings.append(name)
            continue
        if path.is_file():
            content = path.read_bytes()
            if any(re.search(pattern, content) for pattern in SIGNATURES):
                findings.append(name)
    if findings:
        print("Potential secret or artifact paths:", *findings, sep="\n")
        return 1
    print("Tracked-file secret signature and artifact scan passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
