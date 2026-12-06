from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description="Run TrustGrid pytest suite from Databricks or local Python.")
    parser.add_argument("paths", nargs="*", default=["tests"], help="pytest paths to execute")
    parser.add_argument("-k", dest="keyword", default="", help="Optional pytest -k filter")
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parents[1]
    cmd = [sys.executable, "-m", "pytest", "-q", *args.paths]
    if args.keyword:
        cmd.extend(["-k", args.keyword])
    print("[trustgrid] executing:", " ".join(cmd))
    proc = subprocess.run(cmd, cwd=repo_root)
    return int(proc.returncode)


if __name__ == "__main__":
    raise SystemExit(main())
