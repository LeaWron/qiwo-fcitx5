#!/usr/bin/env python3
"""Run the real addon in a private profile without taking over the desktop bus."""
import os
import subprocess
import shutil
import sys
import tempfile
from contextlib import nullcontext
from prepare import ARTIFACTS


def environment():
    root = ARTIFACTS / "sysroot"
    env = dict(os.environ)
    env.update({
        "XDG_CONFIG_HOME": str(ARTIFACTS / "config"),
        "XDG_DATA_HOME": str(ARTIFACTS / "data"),
        "XDG_CACHE_HOME": str(ARTIFACTS / "cache"),
        "XDG_RUNTIME_DIR": str(ARTIFACTS / "runtime"),
        "FCITX_CONFIG_HOME": str(ARTIFACTS / "config/fcitx5"),
        "FCITX_CONFIG_DIRS": str(ARTIFACTS / "empty-config"),
        "FCITX_DATA_DIRS": f"{ARTIFACTS}/install/share/fcitx5:{root}/usr/share/fcitx5",
        "FCITX_ADDON_DIRS": f"{ARTIFACTS}/install/lib/fcitx5:{root}/usr/lib/x86_64-linux-gnu/fcitx5",
        "LD_LIBRARY_PATH": f"{root}/usr/lib/x86_64-linux-gnu",
    })
    return env


if __name__ == "__main__":
    env = environment()
    env.pop("DISPLAY", None)
    env.pop("WAYLAND_DISPLAY", None)
    env.pop("DBUS_SESSION_BUS_ADDRESS", None)
    fresh = "--fresh" in sys.argv
    command = [str(ARTIFACTS / "test-build/input-smoke"), "--disable=all", "--enable=rime"]
    log_path = ARTIFACTS / ("fresh-smoke.log" if fresh else "smoke.log")
    context = tempfile.TemporaryDirectory(prefix="fresh-", dir=ARTIFACTS) if fresh else nullcontext(None)
    with context as directory:
        if directory:
            from pathlib import Path
            user = Path(directory) / "fcitx5/rime"
            user.mkdir(parents=True)
            shutil.copyfile(ARTIFACTS / "data/fcitx5/rime/fcitx5.custom.yaml", user / "fcitx5.custom.yaml")
            env["XDG_DATA_HOME"] = directory
        with log_path.open("w") as log:
            result = subprocess.run(command, env=env, stdout=log, stderr=subprocess.STDOUT, timeout=300)
    print(log_path.read_text()[-6000:])
    raise SystemExit(result.returncode)
