#!/usr/bin/env python3
"""Exercise GTK's actual IM module, X11 events, private bus, and lifecycle."""
import json
import os
from pathlib import Path
import selectors
import signal
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from prepare import ARTIFACTS, PROTOTYPE
from smoke import environment


def wait_until(predicate, message, timeout=30):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.1)
    raise AssertionError(message)


def main(after_input=None, modes=(False, True)):
    from PIL import ImageGrab
    env = environment()
    env.pop("WAYLAND_DISPLAY", None)
    env.pop("DBUS_SESSION_BUS_ADDRESS", None)
    snapshot = ARTIFACTS / "trial-test-state.json"
    env["QIWO_TRIAL_AUTOTEST"] = str(snapshot)
    server = subprocess.Popen([
        str(ARTIFACTS / "sysroot/usr/bin/Xvfb"), "-displayfd", "1", "-screen", "0", "1000x760x24", "-nolisten", "tcp", "-wr",
    ], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env=env)
    runner = None
    wm = None
    wm_pid = None
    xdo = str(ARTIFACTS / "sysroot/usr/bin/xdotool")
    try:
        with selectors.DefaultSelector() as selector:
            selector.register(server.stdout, selectors.EVENT_READ)
            assert selector.select(10), "Xvfb startup timeout"
            number = server.stdout.readline().strip()
        assert number.isdecimal(), "Xvfb failed"
        env["DISPLAY"] = ":" + number
        if os.environ.get("QIWO_TRIAL_TEST_KWIN"):
            # Test real KDE window movement without touching the user's session.
            wm_profile = ARTIFACTS / "kwin-autotest"
            wm_env = dict(env, QT_QPA_PLATFORM="xcb", QT_IM_MODULE="compose")
            for kind in ("config", "data", "cache", "state", "runtime"):
                path = wm_profile / kind
                path.mkdir(parents=True, exist_ok=True)
                path.chmod(0o700)
                wm_env["XDG_" + ("RUNTIME_DIR" if kind == "runtime" else kind.upper() + "_HOME")] = str(path)
            (wm_profile / "config/kwinrc").write_text(
                "[Compositing]\nEnabled=false\n[MouseBindings]\nCommandAllKey=Alt\nCommandAll1=Move\n")
            for key in ("LD_LIBRARY_PATH", "LD_PRELOAD", "SESSION_MANAGER"):
                wm_env.pop(key, None)
            with (wm_profile / "session.log").open("w") as log:
                wm = subprocess.Popen(["dbus-run-session", "--", "kwin_x11", "--replace"],
                    env=wm_env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
            def wm_ready():
                assert wm.poll() is None, "Private KWin exited; inspect kwin-autotest/session.log"
                result = subprocess.run(["xprop", "-root", "_NET_SUPPORTING_WM_CHECK"],
                    env=env, text=True, capture_output=True, timeout=5)
                return "window id # 0x" in result.stdout and "window id # 0x0" not in result.stdout
            wait_until(wm_ready, "Private KWin startup timeout", 20)
            for pid in Path(f"/proc/{wm.pid}/task/{wm.pid}/children").read_text().split():
                if Path(f"/proc/{pid}/comm").read_text().strip() == "kwin_x11":
                    wm_pid = int(pid)
        layout_before = subprocess.check_output(["setxkbmap", "-query"], env=env)
        for english in modes:
            snapshot.unlink(missing_ok=True)
            command = [sys.executable, str(PROTOTYPE / "scripts/trial.py")]
            if english:
                command.append("--english")
            with (ARTIFACTS / ("trial-english-test.log" if english else "trial-desktop-test.log")).open("w") as log:
                runner = subprocess.Popen(command, env=env, stdout=log, stderr=subprocess.STDOUT)
                wait_until(lambda: snapshot.exists() or runner.poll() is not None, "Window did not open", 60)
                assert runner.poll() is None, "Trial exited before GTK window opened; see log"
                state = json.loads((ARTIFACTS / "trial-autotest/session.json").read_text())
                title = "齐我输入法 · 默认英文测试" if english else "齐我输入法 · 隔离试用"
                windows = []
                def mapped():
                    result = subprocess.run([xdo, "search", "--onlyvisible", "--name", title],
                        env=env, text=True, capture_output=True, timeout=5)
                    windows[:] = result.stdout.split()
                    return bool(windows)
                wait_until(mapped, "No mapped GTK window", 20)
                subprocess.run([xdo, "windowactivate" if wm else "windowfocus", "--sync", windows[-1]], env=env, check=True)
                def ready():
                    try:
                        return json.loads(snapshot.read_text()).get("ready")
                    except (OSError, json.JSONDecodeError):
                        return False
                wait_until(ready, "Rime session was not ready", 90)
                debug_env = dict(env, DBUS_SESSION_BUS_ADDRESS=state["bus"])
                debug = subprocess.check_output(["gdbus", "call", "--session", "--dest", "org.fcitx.Fcitx5", "--object-path", "/controller", "--method", "org.fcitx.Fcitx.Controller1.DebugInfo"], env=debug_env, text=True)
                (ARTIFACTS / "trial-debug.txt").write_text(debug)
                subprocess.run([xdo, "type", "--clearmodifiers", "--delay", "100", "nihao"], env=env, check=True)
                time.sleep(0.5)
                if not english:
                    ImageGrab.grab(xdisplay=env["DISPLAY"]).save(ARTIFACTS / "desktop-trial.png")
                    subprocess.run([xdo, "key", "space"], env=env, check=True)
                expected = "nihao" if english else "你好"
                def received():
                    try:
                        return json.loads(snapshot.read_text()).get("text") == expected
                    except (OSError, json.JSONDecodeError):
                        return False
                wait_until(received, f"Expected {expected}, got {snapshot.read_text()}")
                if after_input:
                    after_input(env, xdo, snapshot, english)
                duplicate = subprocess.run(command, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10)
                assert duplicate.returncode != 0, "Duplicate trial was not rejected"
                subprocess.run([xdo, "key", "ctrl+q"], env=env, check=True)
                assert runner.wait(timeout=25) == 0, "Trial did not close cleanly"
                assert not (ARTIFACTS / "trial-autotest/session.json").exists(), "Session state not removed"
                for key in ("supervisor", "fcitx5", "window"):
                    assert not Path(f"/proc/{state[key]}").exists(), f"Leaked {key} process"
                assert subprocess.check_output(["setxkbmap", "-query"], env=env) == layout_before, "Keyboard layout changed"
                print(f"PASS: actual GTK {'English' if english else 'Chinese'} input, duplicate guard, close cleanup, keyboard layout")
    finally:
        if runner and runner.poll() is None:
            runner.terminate()
            runner.wait(timeout=25)
        if wm and wm.poll() is None:
            try:
                if wm_pid: os.kill(wm_pid, signal.SIGTERM)
                else: os.killpg(wm.pid, signal.SIGTERM)
            except ProcessLookupError: pass
            try: wm.wait(timeout=10)
            except subprocess.TimeoutExpired:
                os.killpg(wm.pid, signal.SIGKILL)
                wm.wait()
        server.terminate()
        server.wait(timeout=10)


if __name__ == "__main__":
    main()
