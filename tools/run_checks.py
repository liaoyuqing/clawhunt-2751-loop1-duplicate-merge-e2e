"""Regenerate the evidence files: pytest log + assertions + screenshots.

Usage:  python tools/run_checks.py

The run drops the previous screenshots and assertions first, so a stale number can
never survive into docs/checks. Exit code is pytest's own.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHECKS = ROOT / "docs" / "checks"
SHOTS = ROOT / "docs" / "screenshots"


def main() -> int:
    CHECKS.mkdir(parents=True, exist_ok=True)
    if SHOTS.exists():
        shutil.rmtree(SHOTS)
    SHOTS.mkdir(parents=True, exist_ok=True)
    stale = CHECKS / "assertions.json"
    if stale.exists():
        stale.unlink()

    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}
    completed = subprocess.run(
        [sys.executable, "-m", "pytest", "-v", "-p", "no:cacheprovider"],
        cwd=ROOT,
        capture_output=True,
        env=env,
    )
    combined = (completed.stdout or b"").decode("utf-8", "replace")
    combined += (completed.stderr or b"").decode("utf-8", "replace")
    (CHECKS / "pytest.log").write_text(combined, encoding="utf-8", newline="\n")

    summary = [line for line in combined.splitlines() if " passed" in line or " failed" in line]
    wanted = ["EXIT_CODE", "PYTEST_SUMMARY", "ASSERTIONS_BYTES", "SCREENSHOTS"]
    report = {
        "EXIT_CODE": completed.returncode,
        "PYTEST_SUMMARY": summary[-1].strip("= ") if summary else "",
        "ASSERTIONS_BYTES": (CHECKS / "assertions.json").stat().st_size
        if (CHECKS / "assertions.json").exists()
        else 0,
        "SCREENSHOTS": sorted(path.name for path in SHOTS.glob("*.png")),
    }
    print(json.dumps({key: report[key] for key in wanted}, ensure_ascii=False, indent=2))
    return completed.returncode


if __name__ == "__main__":
    raise SystemExit(main())
