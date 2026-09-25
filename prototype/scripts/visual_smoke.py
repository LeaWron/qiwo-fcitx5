#!/usr/bin/env python3
"""Render a real Classic UI candidate window on a private Xvfb display."""
import os
import selectors
import subprocess
import time

from PIL import ImageGrab
from prepare import ARTIFACTS
from smoke import environment


def main():
    env = environment()
    env.pop("WAYLAND_DISPLAY", None)
    env.pop("DBUS_SESSION_BUS_ADDRESS", None)
    with (ARTIFACTS / "xvfb.log").open("w") as xlog:
        server = subprocess.Popen([
            str(ARTIFACTS / "sysroot/usr/bin/Xvfb"), "-displayfd", "1",
            "-screen", "0", "960x320x24", "-nolisten", "tcp", "-wr",
        ], env=env, stdout=subprocess.PIPE, stderr=xlog, text=True)
        client = None
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(server.stdout, selectors.EVENT_READ)
                if not selector.select(10):
                    raise RuntimeError("Xvfb did not start; see xvfb.log")
                number = server.stdout.readline().strip()
            if not number.isdecimal():
                raise RuntimeError("Xvfb failed; see xvfb.log")
            env["DISPLAY"] = env["QIWO_VISUAL_DISPLAY"] = ":" + number
            client = subprocess.Popen([
                str(ARTIFACTS / "test-build/input-smoke"), "--disable=all",
                "--enable=rime,xcb,classicui",
            ], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            captured = False
            with (ARTIFACTS / "visual-smoke.log").open("w") as log:
                for line in client.stdout:
                    log.write(line)
                    log.flush()
                    if line.strip() == "CANDIDATE_READY":
                        time.sleep(0.5)
                        ImageGrab.grab(xdisplay=env["DISPLAY"]).save(ARTIFACTS / "candidate.png")
                        captured = True
            code = client.wait(timeout=10)
            if code or not captured:
                raise RuntimeError(f"Visual smoke failed ({code}); see visual-smoke.log")
            print(ARTIFACTS / "candidate.png")
        finally:
            if client and client.poll() is None:
                client.terminate()
                client.wait(timeout=10)
            server.terminate()
            server.wait(timeout=10)


if __name__ == "__main__":
    main()
