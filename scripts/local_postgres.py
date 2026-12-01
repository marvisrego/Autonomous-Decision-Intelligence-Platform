"""Start/stop an isolated native PostgreSQL server; never connect to a remote database."""

import argparse
import os
import secrets
import subprocess
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / ".local"
BIN = LOCAL / "pgsql" / "bin"
DATA = LOCAL / "pgdata"
PORT = "55432"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["start", "stop", "status"])
    args = parser.parse_args()
    suffix = ".exe" if os.name == "nt" else ""
    ctl = BIN / f"pg_ctl{suffix}"
    if not ctl.exists():
        raise SystemExit(
            "Install official PostgreSQL binaries under .local/pgsql or use Docker Compose"
        )
    if args.action != "start":
        subprocess.run([str(ctl), "-D", str(DATA), args.action], check=True)
        return
    LOCAL.mkdir(exist_ok=True)
    env_path = ROOT / ".env.local"
    if not DATA.exists():
        if env_path.exists():
            raise SystemExit("Existing .env.local found. Refusing to replace local credentials")
        password = secrets.token_urlsafe(32)
        pwfile = LOCAL / "init-password"
        pwfile.write_text(password, encoding="utf-8")
        try:
            subprocess.run(
                [
                    str(BIN / f"initdb{suffix}"),
                    "-D",
                    str(DATA),
                    "-U",
                    "aegis_owner",
                    "--encoding=UTF8",
                    "--locale=C",
                    "--auth=scram-sha-256",
                    f"--pwfile={pwfile}",
                ],
                check=True,
            )
        finally:
            pwfile.unlink(missing_ok=True)
        url = f"postgresql://aegis_owner:{quote(password)}@127.0.0.1:{PORT}/postgres"
        env_path.write_text(f"DATABASE_ADMIN_URL={url}\n", encoding="utf-8")
    status = subprocess.run([str(ctl), "-D", str(DATA), "status"], capture_output=True)
    if status.returncode != 0:
        subprocess.run(
            [
                str(ctl),
                "-D",
                str(DATA),
                "-l",
                str(LOCAL / "postgres.log"),
                "-o",
                f"-p {PORT} -h 127.0.0.1 -c max_connections=25 -c shared_buffers=64MB",
                "start",
                "-w",
            ],
            check=True,
        )
    print("Local PostgreSQL ready on loopback port 55432; credentials are in ignored .env.local")


if __name__ == "__main__":
    main()
