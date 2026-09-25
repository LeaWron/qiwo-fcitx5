#!/usr/bin/env python3
"""Launch the spacing build without replacing the baseline desktop entry."""
import os
from pathlib import Path
import sys

ADDON = Path(__file__).resolve().parent
with_companion = "--with-companion" in sys.argv
if with_companion:
    sys.argv.remove("--with-companion")
    os.environ["QIWO_TRIAL_COMPANION"] = str(ADDON / "companion-launch.py")
with_sync = "--with-sync" in sys.argv or with_companion
if with_sync:
    if "--with-sync" in sys.argv:
        sys.argv.remove("--with-sync")
    os.environ["QIWO_TRIAL_HAS_SYNC"] = "1"
os.environ["QIWO_FCITX5_ARTIFACTS"] = str(ADDON.parents[1] / "local-artifacts" / ("qiwo-fcitx5-companion" if with_companion else "qiwo-fcitx5-sync" if with_sync else "qiwo-fcitx5-addon"))
os.environ["QIWO_TRIAL_HAS_SPACING"] = "1"
os.execv(sys.executable, [sys.executable, str(ADDON.parent / "prototype/scripts/trial.py"), *sys.argv[1:]])
