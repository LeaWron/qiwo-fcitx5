#!/usr/bin/env python3
"""Check the actual daemon, including its built-in keyboard addon, on a private bus."""
import os
import shutil
import subprocess
import sys
from prepare import ARTIFACTS, PROTOTYPE
from smoke import environment


def main():
    if "--private-bus" not in sys.argv:
        return subprocess.call(["dbus-run-session", "--", sys.executable, __file__, "--private-bus"])
    env = environment()
    env.pop("DISPLAY", None)
    env.pop("WAYLAND_DISPLAY", None)
    config = ARTIFACTS / "daemon-config"
    config.mkdir(exist_ok=True)
    shutil.copyfile(PROTOTYPE / "config/profile", config / "profile")
    env["FCITX_CONFIG_HOME"] = str(config)
    with (ARTIFACTS / "daemon-smoke.log").open("w") as log:
        daemon = subprocess.Popen([
            str(ARTIFACTS / "sysroot/usr/bin/fcitx5"), "-D",
            "--disable=all", "--enable=keyboard,dbus,rime",
        ], env=env, stdout=log, stderr=subprocess.STDOUT)
        try:
            subprocess.run(["gdbus", "wait", "--session", "--timeout", "10", "org.fcitx.Fcitx5"], env=env, check=True)
            def call(method, *args):
                return subprocess.check_output([
                    "gdbus", "call", "--session", "--dest", "org.fcitx.Fcitx5",
                    "--object-path", "/controller", "--method",
                    "org.fcitx.Fcitx.Controller1." + method, *args,
                ], env=env, text=True, timeout=30)
            methods = call("AvailableInputMethods")
            if "'rime'" not in methods or "'keyboard-us'" not in methods:
                raise RuntimeError("Rime or US keyboard missing from daemon")
            config = call("GetConfig", "fcitx://config/addon/rime")
            if "PreeditMode" not in config:
                raise RuntimeError("Rime addon config unavailable")
            if daemon.poll() is not None:
                raise RuntimeError("Daemon exited unexpectedly")
            call("Exit")
            if daemon.wait(timeout=30) != 0:
                raise RuntimeError("Daemon did not exit cleanly")
            print("PASS: real fcitx5 daemon, built-in keyboard, private D-Bus, compiled Rime addon")
        finally:
            if daemon.poll() is None:
                daemon.terminate()
                daemon.wait(timeout=30)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
