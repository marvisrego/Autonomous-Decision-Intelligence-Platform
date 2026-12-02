"""Download official checksum-verified PostgreSQL binaries for native Windows development."""

import hashlib
import pathlib
import urllib.request
import zipfile

ROOT = pathlib.Path(__file__).resolve().parents[1] / ".local"
URL = "https://get.enterprisedb.com/postgresql/postgresql-17.12-2-windows-x64-binaries.zip"
SHA256 = "520c8c6f19abb3b31fa83ec5e486e2f769eedd7593d94e60a7cda8a5bfb4df91"


def main() -> None:
    ROOT.mkdir(exist_ok=True)
    if (ROOT / "pgsql/bin/postgres.exe").exists():
        print("Existing workspace-local PostgreSQL found; preserving its files")
        return
    archive = ROOT / "postgresql-17.12.zip"
    if not archive.exists():
        with urllib.request.urlopen(URL, timeout=90) as source, archive.open("wb") as target:
            while chunk := source.read(1024 * 1024):
                target.write(chunk)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != SHA256:
        raise SystemExit("PostgreSQL checksum mismatch; no files extracted")
    with zipfile.ZipFile(archive) as source:
        for member in source.infolist():
            if not member.filename.startswith(("pgsql/bin/", "pgsql/lib/", "pgsql/share/")):
                continue
            if not (ROOT / member.filename).resolve().is_relative_to(ROOT.resolve()):
                raise SystemExit("Unsafe archive member")
            source.extract(member, ROOT)
    print("Verified PostgreSQL 17.12 binaries installed under .local/pgsql")


if __name__ == "__main__":
    main()
