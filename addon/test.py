#!/usr/bin/env python3
"""Real addon test with a disposable profile, including process restart."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ADDON = Path(__file__).resolve().parent
OUTPUT = Path(os.environ.get("QIWO_FCITX5_ARTIFACTS", ADDON.parents[1] / "local-artifacts" / ("qiwo-fcitx5-sync" if "--with-sync" in sys.argv else "qiwo-fcitx5-addon")))
os.environ["QIWO_FCITX5_ARTIFACTS"] = str(OUTPUT)
sys.path.insert(0, str(ADDON.parent / "prototype/scripts"))
from smoke import environment


def main():
    env = environment()
    for key in ("DISPLAY", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS"):
        env.pop(key, None)
    with tempfile.TemporaryDirectory(prefix="spacing-", dir=OUTPUT) as directory:
        env["XDG_DATA_HOME"] = directory
        user = Path(directory) / "fcitx5/rime"
        user.mkdir(parents=True)
        shutil.copyfile(OUTPUT / "data/fcitx5/rime/fcitx5.custom.yaml", user / "fcitx5.custom.yaml")
        for name, executable, restored in (("spacing", "spacing-smoke", False),
                                            ("spacing-restart", "spacing-smoke", True)):
            if restored:
                env["QIWO_EXPECT_SAVED_SPACING"] = "1"
            with (OUTPUT / f"{name}.log").open("w") as log:
                result = subprocess.run([str(OUTPUT / "test-build" / executable), "--disable=all", "--enable=rime"],
                                        env=env, stdout=log, stderr=subprocess.STDOUT, timeout=300)
            print((OUTPUT / f"{name}.log").read_text()[-2200:])
            if result.returncode:
                raise SystemExit(result.returncode)
        shutil.copyfile(user / "user.yaml", OUTPUT / "spacing-saved-user.yaml")


if __name__ == "__main__":
    main()
