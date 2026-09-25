#!/usr/bin/env python3
"""Real host Qt, Firefox and Electron windows on a private X11 display."""
import ast
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import time

ADDON = Path(__file__).resolve().parents[1]
WORKSPACE = ADDON.parents[1]
OUTPUT = Path(os.environ.get("QIWO_FCITX5_ARTIFACTS",
    WORKSPACE / "local-artifacts/qiwo-fcitx5-companion")).resolve()
os.environ["QIWO_FCITX5_ARTIFACTS"] = str(OUTPUT)
os.environ["QIWO_TRIAL_COMPANION"] = str(ADDON / "companion-launch.py")
from desktop_sync import main, wait_until
UI_APP_PIDS = []


def exercise(env, xdo, snapshot, english):
    from PIL import ImageGrab
    from trial_apps import launch
    profile = OUTPUT / "trial-autotest"
    state = json.loads((profile / "session.json").read_text())
    busenv = dict(env, DBUS_SESSION_BUS_ADDRESS=state["bus"])
    os.environ.update(busenv)
    os.environ.update(QIWO_TRIAL_WRAPPER="1", FCITX_CONFIG_HOME=str(profile / "config/fcitx5"),
        GTK_IM_MODULE_FILE=str(profile / "immodules.cache"), XDG_RUNTIME_DIR=str(profile / "runtime"))
    report = {}
    failures = []

    def x(*args):
        return subprocess.run([xdo, *args], env=env, text=True, capture_output=True, check=True, timeout=10).stdout

    def key(*args):
        x("key", "--clearmodifiers", *args)

    def type_text(value):
        x("type", "--clearmodifiers", "--delay", "85", value)

    def call(method, *args):
        data = subprocess.check_output(["gdbus", "call", "--session", "--dest", "org.fcitx.Fcitx5",
            "--object-path", "/rime", "--method", "org.fcitx.Fcitx.Rime1." + method, *args],
            env=busenv, text=True, timeout=5)
        return ast.literal_eval(data)[0] if method != "SetAsciiMode" else None

    def find_window(pattern):
        # Qt's legacy WM_NAME can truncate before the non-ASCII separator.
        # getwindowname reads _NET_WM_NAME, unlike this xdotool's search.
        result = subprocess.run([xdo, "search", "--onlyvisible", "--name", "."],
                                env=env, text=True, capture_output=True, timeout=5)
        for window in reversed(result.stdout.split()):
            title = subprocess.run([xdo, "getwindowname", window], env=env, text=True, capture_output=True, timeout=5)
            if title.returncode == 0 and re.search(pattern, title.stdout):
                return window
        return None

    def focus(window):
        if os.environ.get("QIWO_TRIAL_TEST_KWIN"):
            x("windowactivate", "--sync", window)
        else:
            x("windowraise", window, "windowfocus", "--sync", window)
        time.sleep(0.2)

    def geometry(window):
        data = x("getwindowgeometry", "--shell", str(window))
        return {k: int(v) for k, v in re.findall(r"^(X|Y|WIDTH|HEIGHT)=(-?\d+)$", data, re.M)}

    def frame(window):
        # KWin reparents clients into a wrapper inside a decorated frame.
        current = str(window)
        for _ in range(8):
            data = subprocess.check_output(["xwininfo", "-id", current, "-tree"], env=env, text=True)
            parent = re.search(r"Parent window id: (0x[0-9a-f]+)", data).group(1)
            root = re.search(r"Root window id: (0x[0-9a-f]+)", data).group(1)
            if parent == root: return current
            current = parent
        raise AssertionError("Unexpected X11 window ancestry")

    def candidate():
        found = find_window("^Fcitx5 Input Window$")
        return geometry(found) if found else None

    def drag_check(window, name):
        before_app, before_candidate = geometry(window), candidate()
        assert before_candidate, "Candidate window is not visible before dragging"
        # Private KWin uses Alt+left drag; works with client-side decorations
        # too, without clicking a browser tab or committing the preedit.
        start_x, start_y = before_app["X"] + 360, before_app["Y"] + 100
        try:
            x("mousemove", "--sync", str(start_x), str(start_y), "keydown", "Alt_L",
              "mousedown", "1", "sleep", "0.2", "mousemove", "--sync",
              str(start_x + 100), str(start_y + 80), "sleep", "0.3", "mouseup", "1")
        finally:
            x("mouseup", "1", "keyup", "Alt_L")
        time.sleep(.5)
        after_app = geometry(window)
        report[name + "_drag_attempt"] = {"before": before_app, "after": after_app}
        dx, dy = after_app["X"] - before_app["X"], after_app["Y"] - before_app["Y"]
        assert abs(dx) > 40 and abs(dy) > 40, "KWin drag did not actually move the application"
        positions = []
        def followed():
            value = candidate()
            positions[:] = [value]
            return value and abs(value["X"] - before_candidate["X"] - dx) <= 4 and abs(value["Y"] - before_candidate["Y"] - dy) <= 4
        try:
            wait_until(followed, "Candidate did not follow dragged window", 3)
        finally:
            report[name + "_drag"] = {"application_before": before_app, "application_after": after_app,
                "candidate_before": before_candidate, "candidate_after": positions[0] if positions else None}
            ImageGrab.grab(xdisplay=env["DISPLAY"]).save(OUTPUT / f"apps-{name}-drag.png")

    def expect(expected):
        # Clear the clipboard first so a stale successful copy cannot mask failure.
        subprocess.run(["xclip", "-selection", "clipboard"], input="qiwo-copy-pending", text=True, env=env, check=True)
        key("ctrl+a", "ctrl+c")
        actual = []
        def matches():
            result = subprocess.run(["xclip", "-selection", "clipboard", "-o"],
                                    env=env, text=True, capture_output=True, timeout=5)
            actual[:] = [result.stdout]
            return result.stdout == expected
        try:
            wait_until(matches, f"Expected {expected!r}", 5)
        except AssertionError:
            raise AssertionError(f"Expected {expected!r}, got {actual!r}")
        key("Right")  # Collapse selection after inspection, without changing text.

    primary = find_window("齐我输入法 · 隔离试用")
    for name in os.environ.get("QIWO_APPS_TEST", "kate,firefox,element").split(","):
        print(f"TEST: {name}", flush=True)
        child = launch(name)
        try:
            windows = []
            def opened():
                assert child.poll() is None, f"{name} exited; inspect apps/{name}/launch.log"
                found = find_window({"kate": "Kate", "firefox": "浏览器兼容测试.*Mozilla Firefox", "element": "^Element$"}[name])
                if name == "element":
                    warning = find_window("System unsupported")
                    if warning:
                        focus(warning)
                        x("mousemove", "--window", warning, "450", "200", "click", "1")
                windows[:] = [found] if found else []
                return bool(windows)
            wait_until(opened, f"No {name} window", 60)
            window = windows[0]
            focus(window)
            drag = bool(os.environ.get("QIWO_APPS_DRAG")) and name in ("kate", "firefox")
            if drag:
                assert os.environ.get("QIWO_TRIAL_TEST_KWIN"), "Drag regression requires the private KWin"
                props = subprocess.check_output(["xprop", "-id", window, "_NET_WM_STATE"], env=env, text=True)
                if "MAXIMIZED" in props:
                    decoration = geometry(frame(window))
                    x("mousemove", str(decoration["X"] + 360), str(decoration["Y"] + 12),
                      "click", "--repeat", "2", "--delay", "100", "1")
                    time.sleep(.3)
                x("windowsize", window, "720", "500", "windowmove", window, "50", "50")
                time.sleep(.5)
            if name == "kate":
                key("ctrl+n")
                time.sleep(0.8)
            elif name == "firefox":
                time.sleep(3)
                # The offline page autofocuses its first input. A fixed pixel
                # click can hit its label when fonts/wrapping change, leaving
                # Ctrl+Shift+J to open Firefox's browser console instead.
            else:
                time.sleep(15)
                ImageGrab.grab(xdisplay=env["DISPLAY"]).save(OUTPUT / "apps-element-start.png")
                # First-launch storage warning only concerns this empty test profile.
                # Use the real homeserver editor; never submit or sign in.
                ImageGrab.grab(xdisplay=env["DISPLAY"]).save(OUTPUT / "apps-element-ready.png")
                x("mousemove", "--window", window, "420", "280", "click", "1")
                time.sleep(8)
                x("mousemove", "--window", window, "790", "190", "click", "1")
                time.sleep(2)
                ImageGrab.grab(xdisplay=env["DISPLAY"]).save(OUTPUT / "apps-element-login.png")
            call("SetAsciiMode", "false")
            if name != "element":
                key("Escape")
            key("ctrl+a", "BackSpace", "ctrl+shift+j")
            type_text("nihao")
            time.sleep(0.3)
            ImageGrab.grab(xdisplay=env["DISPLAY"]).save(OUTPUT / f"apps-{name}-candidate.png")
            if drag:
                drag_check(window, name)
            elif name != "element":
                x("windowmove", window, "70", "70")
                time.sleep(0.3)
                ImageGrab.grab(xdisplay=env["DISPLAY"]).save(OUTPUT / f"apps-{name}-candidate-moved.png")
                key("BackSpace")
                type_text("o")
                time.sleep(0.3)
                ImageGrab.grab(xdisplay=env["DISPLAY"]).save(OUTPUT / f"apps-{name}-candidate-after-move-key.png")
            key("space")
            expect("你好")
            boundary = " " if name == "kate" else ""
            key("Shift_L")
            type_text("abc")
            expect("你好" + boundary + "abc")
            # Insertion before ASCII uses surrounding text at the cursor.
            key("ctrl+a", "BackSpace")
            type_text("abc")
            expect("abc")
            key("Home", "Shift_L")
            type_text("nihao")
            key("space")
            expect("你好" + boundary + "abc")
            # Replacing an ASCII selection must not retain spaces from old context.
            key("ctrl+a")
            type_text("nihao")
            key("space")
            expect("你好")
            # Focus changes must not send app commits to the previous GTK field.
            before = json.loads(snapshot.read_text())["text"]
            focus(primary)
            focus(window)
            call("SetAsciiMode", "true")
            key("End")
            type_text("xyz")
            expect("你好" + boundary + "xyz")
            assert json.loads(snapshot.read_text())["text"] == before
            # The disabled option must preserve literal Chinese/ASCII boundaries.
            key("ctrl+shift+k", "ctrl+a", "BackSpace")
            call("SetAsciiMode", "false")
            type_text("nihao")
            key("space", "Shift_L")
            type_text("abc")
            expect("你好abc")
            if name == "firefox":
                # Repeat the clear / ASCII / cursor / Chinese sequence without
                # a clipboard read between typing and moving the cursor.
                for _ in range(int(os.environ.get("QIWO_APPS_STRESS", "5"))):
                    call("SetAsciiMode", "true")
                    key("ctrl+shift+j", "ctrl+a", "BackSpace")
                    type_text("abc")
                    key("Home", "Shift_L")
                    type_text("nihao")
                    key("space")
                    expect("你好" + boundary + "abc")
                # Tab moves through the page's textarea and contenteditable.
                for field in ("textarea", "contenteditable"):
                    key("Tab")
                    call("SetAsciiMode", "false")
                    key("ctrl+shift+j")
                    type_text("nihao")
                    key("space", "Shift_L")
                    type_text("abc")
                    expect("你好" + boundary + "abc")
                    report[field] = "passed"
            ImageGrab.grab(xdisplay=env["DISPLAY"]).save(OUTPUT / f"apps-{name}-result.png")
            report[name] = "Chinese commits, Shift, spacing on/off, cursor insertion, selection replacement, focus passed"
            if name == "element":
                report[name] = "Basic input/focus/selection passed; X11 GTK has no surrounding text, boundary spacing unavailable"
            if name == "firefox":
                report[name] = "Basic input/focus/selection passed; GTK boundary spacing safely disabled, strict text checks passed"
            maps = Path(f"/proc/{child.pid}/maps").read_text()
            libraries = sorted({line.split()[-1] for line in maps.splitlines()
                                if "im-fcitx5.so" in line or "libfcitx5platforminputcontextplugin.so" in line})
            assert libraries, f"{name} did not map a trial IM module"
            if name == "kate":
                assert any("/qt-x11/plugins/" in path for path in libraries), "Kate loaded the unpatched Qt module"
            else:
                assert any("/gtk-x11/" in path for path in libraries), f"{name} loaded the unpatched GTK module"
            report[name + "_input_modules"] = libraries
            print(f"PASS: {name}: {report[name]}", flush=True)
            # Capture the actual app name and frontend capabilities for the matrix.
            debug = subprocess.check_output(["gdbus", "call", "--session", "--dest", "org.fcitx.Fcitx5",
                "--object-path", "/controller", "--method", "org.fcitx.Fcitx.Controller1.DebugInfo"], env=busenv, text=True, timeout=5)
            (OUTPUT / f"apps-{name}-debug.txt").write_text(debug)
            if name == "element":
                active = re.findall(r"program:element-desktop frontend:dbus cap:([0-9a-f]+) focus:1", debug)
                assert active and not (int(active[0], 16) & (1 << 6)), "Re-evaluate Electron spacing: surrounding text is now available"
        except Exception as error:
            failures.append(f"{name}: {error}")
            report[name] = {"failed": str(error)}
            ImageGrab.grab(xdisplay=env["DISPLAY"]).save(OUTPUT / f"apps-{name}-failure.png")
            print(f"FAIL: {name}: {error}", flush=True)
        finally:
            if child.poll() is None:
                child.terminate()
                try: child.wait(timeout=10)
                except subprocess.TimeoutExpired: child.kill(); child.wait()
            focus(primary)
            (OUTPUT / "apps-test-result.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
    if failures:
        raise AssertionError("; ".join(failures))
    if "kate" in report:
        # Exercise the shipped GTK button too, leaving this child running for
        # the harness to verify main-window shutdown cleanup.
        focus(primary)
        ImageGrab.grab(xdisplay=env["DISPLAY"]).save(OUTPUT / "apps-launcher.png")
        x("mousemove", "--window", primary, "70", "654", "click", "1")
        wait_until(lambda: find_window("Kate"), "The Kate launch button did not open a window", 20)
        window = find_window("Kate")
        pid = int(x("getwindowpid", window).strip())
        UI_APP_PIDS.append(pid)
        assert str(state["window"]) == Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[1], "UI did not own the app child"
        focus(primary)


if __name__ == "__main__":
    import yaml
    custom = OUTPUT / "trial-autotest/data/fcitx5/rime/rime_frost.custom.yaml"
    original = custom.read_bytes() if custom.exists() else None
    data = yaml.safe_load(original) if original else {}
    data.setdefault("patch", {})["key_binder/bindings/+"] = [
        {"when": "always", "accept": "Control+Shift+J", "set_option": "auto_commit_spacing"},
        {"when": "always", "accept": "Control+Shift+K", "unset_option": "auto_commit_spacing"}]
    custom.parent.mkdir(parents=True, exist_ok=True)
    custom.write_text(yaml.safe_dump(data, allow_unicode=True))
    try:
        main(after_input=exercise, modes=(False,))
        assert all(not Path(f"/proc/{pid}").exists() for pid in UI_APP_PIDS), "UI app child leaked on exit"
        if UI_APP_PIDS: print("PASS: actual launcher button and app cleanup with the main window", flush=True)
    finally:
        if original is None: custom.unlink(missing_ok=True)
        else: custom.write_bytes(original)
