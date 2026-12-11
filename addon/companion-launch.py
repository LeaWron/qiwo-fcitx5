#!/usr/bin/env python3
"""Launch from the trial window, inheriting its private bus and XDG profile."""
import os
import sys
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parents[2]
executable = WORKSPACE / "local-artifacts/qiwo-companion-fcitx5/qiwo-companion"
if not executable.is_file():
    raise SystemExit("Build the companion first: python3 qiwo-fcitx5/addon/companion-build.py")
# The app links to the host runtime. Do not load the Fcitx SDK's GLib/GTK into WebKit.
env = dict(os.environ)
env["LD_LIBRARY_PATH"] = str(executable.parent / "lib")
env.pop("LD_PRELOAD", None)
os.execve(executable, [str(executable), "--frontend", "fcitx5-rime", *sys.argv[1:]], env)
