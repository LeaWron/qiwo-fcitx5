#!/usr/bin/env python3
"""Exercise the deployable session on a private display, then check cleanup."""
import json
import os
from pathlib import Path
import selectors
import subprocess
import time

WORKSPACE = Path(__file__).resolve().parents[3]
ROOT = WORKSPACE / "local-artifacts/qiwo-wayland-session"
SDK = WORKSPACE / "local-artifacts/qiwo-fcitx5-prototype/sysroot"


def main():
    env = dict(os.environ, LD_LIBRARY_PATH=str(SDK / "usr/lib/x86_64-linux-gnu"))
    display = subprocess.Popen([str(SDK / "usr/bin/Xvfb"), "-displayfd", "1", "-screen", "0", "1000x760x24",
                                "-nolisten", "tcp"], env=env, stdout=subprocess.PIPE, text=True)
    runner = None
    try:
        with selectors.DefaultSelector() as selector:
            selector.register(display.stdout, selectors.EVENT_READ)
            assert selector.select(10), "Xvfb startup timeout"
            number = display.stdout.readline().strip()
        assert number.isdecimal()
        started = time.time()
        runner = subprocess.Popen(["/usr/bin/python3", str(ROOT / "runtime.py"), "start", "--nested", ":" + number, "--smoke"])
        deadline = time.monotonic() + 140
        captured = False
        status = ROOT / "profile/status.json"
        while runner.poll() is None and time.monotonic() < deadline:
            if status.exists() and status.stat().st_mtime >= started and not captured:
                time.sleep(.5)
                from PIL import ImageGrab
                ImageGrab.grab(xdisplay=":" + number).save(ROOT / "launcher.png")
                captured = True
            time.sleep(.2)
        assert runner.wait(timeout=5) == 0
        result = json.loads(status.read_text())
        assert result["ready"] and result["mode"] == "nested" and not result["real_session_verified"]
        for name in ("kwin.pid", "fcitx.pid"):
            pid = int((ROOT / "profile" / name).read_text())
            for _ in range(50):
                if not Path(f"/proc/{pid}").exists(): break
                time.sleep(.1)
            assert not Path(f"/proc/{pid}").exists(), f"Leaked {name}: {pid}"
        result["process_cleanup"] = True
        (ROOT / "smoke-result.json").write_text(json.dumps(result, indent=2) + "\n")
        print("PASS: deployed launcher, native IM identity, v1 bridge and session shutdown; nested only")
    finally:
        if runner and runner.poll() is None:
            runner.terminate(); runner.wait(timeout=15)
        display.terminate(); display.wait(timeout=10)


if __name__ == "__main__":
    main()
