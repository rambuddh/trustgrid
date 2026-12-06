from __future__ import annotations

"""
Databricks-friendly validation entrypoint.

Usage in Databricks notebook:
    %run ./qa_platform_validation_notebook
or
    import trustgrid.qa_platform_validation_notebook as qa
    qa.run_validation_suite(keyword="framework or planner")
"""

import subprocess
import sys
from pathlib import Path


def run_validation_suite(keyword: str = "") -> int:
    repo_root = Path(__file__).resolve().parents[1]
    cmd = [sys.executable, "scripts/run_repo_checks.py"]
    print("[trustgrid] repo checks:", " ".join(cmd))
    if subprocess.run(cmd, cwd=repo_root).returncode != 0:
        return 1

    cmd = [sys.executable, "-m", "pytest", "-q", "tests"]
    if keyword:
        cmd.extend(["-k", keyword])
    print("[trustgrid] pytest:", " ".join(cmd))
    return int(subprocess.run(cmd, cwd=repo_root).returncode)


if __name__ == "__main__":
    raise SystemExit(run_validation_suite())
