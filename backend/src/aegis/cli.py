import argparse
import json
import os
from pathlib import Path

from dotenv import dotenv_values

from aegis.database import seed_local, setup_local, size_report


def main() -> None:
    parser = argparse.ArgumentParser(
        description="AegisAI local-only administration; no remote writes"
    )
    parser.add_argument("command", choices=["setup-local", "seed", "stats"])
    parser.add_argument("--profile", choices=["small", "medium"], default="small")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    config = {**dotenv_values(".env"), **dotenv_values(".env.local"), **os.environ}
    url = config.get("DATABASE_ADMIN_URL") or ""
    if not url:
        raise SystemExit("Set DATABASE_ADMIN_URL locally; never paste credentials in chat")
    if args.command == "setup-local":
        setup_local(url, Path(".env.local"))
        print("Local schemas and restricted logins ready")
    elif args.command == "seed":
        print(json.dumps(seed_local(url, args.seed, args.profile), indent=2))
    else:
        print(json.dumps(size_report(url), indent=2))


if __name__ == "__main__":
    main()
