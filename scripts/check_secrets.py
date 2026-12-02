"""Check staged/tracked source for credential-shaped values without echoing the values."""

import re
import subprocess
from pathlib import Path

PATTERNS = [
    r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----",
    r"\bsk-(?:or-v1-)?[A-Za-z0-9_-]{32,}",
    r"\bnvapi-[A-Za-z0-9_-]{24,}",
    r"postgres(?:ql)?://[^\s/:{}]+:[^\s@{}]+@",
]


def main() -> None:
    result = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
        capture_output=True,
        text=True,
        check=True,
    )
    failures = []
    for name in result.stdout.splitlines():
        path = Path(name)
        if not path.is_file() or path.suffix in {".png", ".jpg", ".webp"}:
            continue
        if path.name.startswith(".env") and path.name != ".env.example":
            failures.append(name)
            continue
        try:
            content = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        if any(re.search(pattern, content) for pattern in PATTERNS):
            failures.append(name)
    if failures:
        raise SystemExit("Potential secrets found in: " + ", ".join(failures))
    print("Source secret-pattern check passed (values were not printed)")


if __name__ == "__main__":
    main()
