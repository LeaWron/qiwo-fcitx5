#!/usr/bin/env python3
"""Element native text-input diagnostics in private nested KWin Wayland.

The host desktop, input method and application profiles are never selected.
Requires the same staged addon/SDK as desktop_apps.py plus host KWin 6 and
Python websockets. This is a strict diagnostic, not a supported session launcher.
See ../WAYLAND.md for unmodified and diagnostic KWin results. Failures are
intentional evidence, never treated as passes.
"""
import fcntl
from contextlib import ExitStack
import json
import os
from pathlib import Path
import re
import selectors
import shutil
import signal
import subprocess
import sys
import time
import urllib.request

WORKSPACE = Path(__file__).resolve().parents[3]
OUTPUT = Path(os.environ.get("QIWO_FCITX5_ARTIFACTS",
    WORKSPACE / "local-artifacts/qiwo-fcitx5-companion")).resolve()
PROFILE = OUTPUT / "wayland-autotest"
PROTOCOL = os.environ.get("QIWO_WAYLAND_PROTOCOL", "1")
if PROTOCOL not in ("1", "3"):
    raise ValueError("QIWO_WAYLAND_PROTOCOL must be 1 or 3")
os.environ["QIWO_FCITX5_ARTIFACTS"] = str(OUTPUT)
sys.path.insert(0, str(WORKSPACE / "qiwo-fcitx5/prototype/scripts"))
from smoke import environment
from trial_apps import executable


def wait_until(predicate, message, timeout=30):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(0.2)
    raise AssertionError(message)


def stop(process):
    if process and process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=15)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)


def inside():
    from PIL import ImageGrab
    from gi.repository import GLib
    from websockets.sync.client import connect
    env = dict(os.environ)
    sdk_env = environment()
    env.update({k: v for k, v in sdk_env.items() if k.startswith("FCITX_")})
    config = PROFILE / "config/fcitx5"
    (config / "conf").mkdir(parents=True, exist_ok=True)
    for source, target in (("profile", "profile"), ("rime.conf", "conf/rime.conf"), ("classicui.conf", "conf/classicui.conf")):
        shutil.copyfile(WORKSPACE / "qiwo-fcitx5/prototype/config" / source, config / target)
    (config / "config").write_text("[Behavior]\nActiveByDefault=True\nShareInputState=Program\n[Hotkey]\nAltTriggerKeys=\n")
    user = PROFILE / "data/fcitx5/rime"
    user.mkdir(parents=True, exist_ok=True)
    (user / "rime_frost.custom.yaml").write_text(
        "patch:\n  key_binder/bindings/+:\n"
        "    - {when: always, accept: Control+Shift+J, set_option: auto_commit_spacing}\n"
        "    - {when: always, accept: Control+Shift+K, unset_option: auto_commit_spacing}\n")
    shutil.copytree(WORKSPACE / "qiwo-fcitx5/prototype/themes", PROFILE / "data/fcitx5/themes", dirs_exist_ok=True)
    env["FCITX_CONFIG_HOME"] = str(config)
    # KWin grants its input-method child a privileged Wayland socket. Keep
    # that inherited FD, but load the staged SDK only in that child.
    wrapper = PROFILE / "im.py"
    daemon_command = [str(OUTPUT / "sysroot/usr/bin/fcitx5"), "-D", "--disable=all",
                      "--enable=keyboard,dbus,wayland,waylandim,rime,classicui"]
    trace = bool(os.environ.get("QIWO_WAYLAND_TRACE"))
    if trace:
        daemon_command += ["--verbose", "rime=5"]
    wrapper.write_text("#!/usr/bin/python3\nimport os\n"
        f"os.environ['LD_LIBRARY_PATH'] = {sdk_env['LD_LIBRARY_PATH']!r}\n"
        + ("os.environ['WAYLAND_DEBUG'] = '1'\n" if trace else "") +
        f"open({str(PROFILE / 'fcitx.pid')!r}, 'w').write(str(os.getpid()))\n"
        f"f = open({str(PROFILE / 'fcitx.log')!r}, 'w')\n"
        "os.dup2(f.fileno(), 1); os.dup2(f.fileno(), 2)\n"
        f"os.execv({daemon_command[0]!r}, {daemon_command!r})\n")
    wrapper.chmod(0o700)
    server = wm = app = None
    wakeups = []
    report = {"protocol": "text-input-v" + PROTOCOL, "application": "Element", "passed": False, "checks": []}
    report["system_packages"] = subprocess.check_output([
        "dpkg-query", "-W", "kwin-wayland", "libkwin6", "libqt6core6t64"], text=True).splitlines()
    fix_v1 = os.environ.get("QIWO_WAYLAND_KWIN_V1_FIX") == "1"
    report["kwin_v1_diagnostic_fix"] = fix_v1
    observed_pids = []
    try:
        server = subprocess.Popen([str(OUTPUT / "sysroot/usr/bin/Xvfb"), "-displayfd", "1",
            "-screen", "0", "1000x760x24", "-nolisten", "tcp"],
            env=dict(env, LD_LIBRARY_PATH=sdk_env["LD_LIBRARY_PATH"]), stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, text=True)
        with selectors.DefaultSelector() as selector:
            selector.register(server.stdout, selectors.EVENT_READ)
            assert selector.select(10), "Xvfb startup timed out"
            number = server.stdout.readline().strip()
        assert number.isdecimal(), "Xvfb did not provide a display"
        env["DISPLAY"] = ":" + number
        env.update(KWIN_COMPOSE="Q", QT_IM_MODULE="compose", GTK_USE_PORTAL="0",
                   QT_NO_XDG_DESKTOP_PORTAL="1", NO_AT_BRIDGE="1",
                   # Nested X11 devices have an empty name. The default empty
                   # skip list in KWin 6.6.x accidentally matches that name.
                   KWIN_DEVICE_SKIPS_INPUT_METHOD="qiwo-no-skipped-device")
        subprocess.run(["dbus-update-activation-environment", "DISPLAY", "XDG_CONFIG_HOME",
            "XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_STATE_HOME", "XDG_RUNTIME_DIR"],
            env=env, check=True, timeout=10)
        wm_env = dict(env)
        if fix_v1:
            if PROTOCOL != "1":
                raise ValueError("The diagnostic KWin fix applies only to text-input-v1")
            plugin_root = WORKSPACE / "local-artifacts/qiwo-wayland-diagnostics/plugins"
            assert (plugin_root / "kwin/plugins/qiwo_v1_context.so").is_file(), "Build the diagnostic plugin first"
            wm_env["QT_PLUGIN_PATH"] = str(plugin_root)
        # Rewrite the private flag on every run, so an unmodified run never
        # silently retains the diagnostic plugin from an earlier comparison.
        (PROFILE / "config/kwinrc").write_text(
            "[Plugins]\nqiwo_v1_contextEnabled=" + ("true" if fix_v1 else "false") + "\n")
        with (PROFILE / "kwin.log").open("w") as log:
            wm = subprocess.Popen(["kwin_wayland", "--x11-display", env["DISPLAY"],
                "--socket", "qiwo-native", "--width", "1000", "--height", "760",
                "--no-lockscreen", "--no-global-shortcuts", "--no-kactivities",
                "--inputmethod", str(wrapper)], env=wm_env, stdout=log, stderr=log)

        def call(dest, path, method, *args):
            value = subprocess.check_output(["gdbus", "call", "--session",
                "--dest", dest, "--object-path", path, "--method", method, *args],
                env=env, text=True, timeout=5)
            return GLib.Variant.parse(None, value, None, None).unpack()[0:1]

        def rime(method, *args):
            result = call("org.fcitx.Fcitx5", "/rime", "org.fcitx.Fcitx.Rime1." + method, *args)
            return result[0] if result else None

        def connected():
            assert wm.poll() is None, "KWin exited; see kwin.log"
            return (PROFILE / "runtime/qiwo-native").exists()
        wait_until(connected, "KWin Wayland socket missing")
        if fix_v1:
            wait_until(lambda: "QIWO_TEST_V1_CONTEXT_FORWARDER_LOADED" in
                       (PROFILE / "kwin.log").read_text(), "Diagnostic KWin plugin did not load")
        subprocess.run(["gdbus", "wait", "--session", "--timeout", "20", "org.fcitx.Fcitx5"], env=env, check=True)
        # Fcitx owns its bus name before lazily loading the Rime addon.
        subprocess.run(["gdbus", "call", "--session", "--dest", "org.fcitx.Fcitx5",
            "--object-path", "/controller", "--method", "org.fcitx.Fcitx.Controller1.GetConfig",
            "fcitx://config/addon/rime"], env=env, check=True, stdout=subprocess.DEVNULL, timeout=15)
        info = rime("GetQiwoCompanionInfo")
        assert info[0] == "qiwo-fcitx5-v1" and Path(info[1]) == user, "Wrong addon or profile"
        daemon_pid = int((PROFILE / "fcitx.pid").read_text())
        observed_pids.append(daemon_pid)
        assert str(OUTPUT / "install/lib/fcitx5/librime.so") in Path(f"/proc/{daemon_pid}/maps").read_text()
        xenv = dict(env, LD_LIBRARY_PATH=sdk_env["LD_LIBRARY_PATH"])
        xdo = str(OUTPUT / "sysroot/usr/bin/xdotool")

        def x(*args):
            return subprocess.check_output([xdo, *args], env=xenv, text=True, timeout=10)

        tree = subprocess.check_output(["xwininfo", "-root", "-tree"], env=env, text=True, timeout=5)
        outer = re.search(r'(0x[0-9a-f]+) "KDE Wayland Compositor', tree).group(1)
        x("windowfocus", outer, "mousemove", "500", "400")
        appenv = dict(env, WAYLAND_DISPLAY="qiwo-native", GDK_BACKEND="wayland",
                      GTK_IM_MODULE="wayland", QT_QPA_PLATFORM="wayland")
        if trace:
            appenv["WAYLAND_DEBUG"] = "1"
        command = [str(executable("element")), "--profile-dir", str(PROFILE / "element-profile"),
            "--no-update", "--disable-gpu", "--ozone-platform=wayland", "--enable-wayland-ime",
            "--wayland-text-input-version=" + PROTOCOL, "--password-store=basic",
            "--remote-debugging-address=127.0.0.1", "--remote-debugging-port=0"]
        with (PROFILE / "element.log").open("w") as log:
            app = subprocess.Popen(command, env=appenv, stdout=log, stderr=log)
        observed_pids.append(app.pid)
        sequence = 0

        def windows():
            nonlocal sequence
            sequence += 1
            tag = f"QIWO_WINDOWS_{sequence} "
            script = PROFILE / "windows.js"
            script.write_text("console.warn(" + json.dumps(tag) + "+JSON.stringify(workspace.windowList().map("
                "w => ({caption:w.caption, frame:w.frameGeometry, client:w.clientGeometry}))));")
            script_id = call("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.loadScript",
                             str(script), "qiwo-test-windows")[0]
            try:
                call("org.kde.KWin", f"/Scripting/Script{script_id}", "org.kde.kwin.Script.run")
                line = wait_until(lambda: next((l for l in (PROFILE / "kwin.log").read_text().splitlines()
                    if tag in l), None), "KWin window query failed", 5)
                return json.loads(line.split(tag, 1)[1])
            finally:
                call("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.unloadScript", "qiwo-test-windows")

        last_wake = time.monotonic()
        def opened():
            nonlocal last_wake
            assert app.poll() is None, "Element exited; see element.log"
            for window in windows():
                if window["caption"] == "System unsupported":
                    g = window["frame"]
                    x("mousemove", str(round(g["x"] + .75 * g["width"])),
                      str(round(g["y"] + g["height"] - 22)), "click", "1")
                    return None
                if window["caption"] == "Element":
                    return window
            if (time.monotonic() - last_wake > 5 and
                    (not wakeups or wakeups[-1].poll() is not None) and
                    "Opening main window" in (PROFILE / "element.log").read_text()):
                # Element creates a hidden BrowserWindow and waits for
                # ready-to-show. In this nested setup it can stay hidden.
                # Its own second-instance handler shows the existing window.
                wakeups.append(subprocess.Popen(command, env=appenv, stdout=subprocess.DEVNULL,
                                                stderr=subprocess.DEVNULL))
                last_wake = time.monotonic()
            return None
        window = wait_until(opened, "Element main window did not appear", 60)
        # Reading the actual DOM avoids wl-clipboard's temporary focus changes.
        # Keys still travel through Xvfb -> KWin -> Fcitx -> native Wayland.
        port = re.search(r"DevTools listening on ws://127\.0\.0\.1:(\d+)/",
                         (PROFILE / "element.log").read_text()).group(1)
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=5) as response:
            version = json.load(response)
            report["browser_version"] = {key: version[key] for key in ("Browser", "User-Agent", "Protocol-Version")}
        def evaluate(expression):
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=5) as response:
                pages = json.load(response)
            page = next(p for p in pages if p["type"] == "page" and p["url"].startswith("vector://vector/"))
            url = page["webSocketDebuggerUrl"]
            assert url.startswith(f"ws://127.0.0.1:{port}/"), "Unexpected debug endpoint"
            with connect(url, open_timeout=5) as socket:
                socket.send(json.dumps({"id": 1, "method": "Runtime.evaluate", "params": {
                    "expression": expression, "returnByValue": True}}))
                while True:
                    reply = json.loads(socket.recv(timeout=5))
                    if reply.get("id") == 1:
                        assert "error" not in reply and "exceptionDetails" not in reply["result"], reply
                        return reply["result"]["result"].get("value")
        g = window["client"]
        def click(px, py):
            x("mousemove", str(round(g["x"] + px)), str(round(g["y"] + py)), "click", "1")
        # The native window can map before Element's offline welcome page has
        # rendered. Wait for the blue Sign in button rather than clicking an
        # empty surface. This test targets the installed Element 1.12.15 UI.
        def welcome_ready():
            r, green, blue = ImageGrab.grab(xdisplay=env["DISPLAY"]).getpixel(
                (round(g["x"] + 350), round(g["y"] + 280)))[:3]
            return blue > 150 and green > r + 30 and blue > r + 60
        wait_until(welcome_ready, "Element welcome page did not render", 45)
        x("windowfocus", outer)
        click(420, 280)  # Sign in; do not submit any account information.
        time.sleep(8)
        click(790, 190)  # Other homeserver editor; never click Continue.
        time.sleep(2)
        call("org.fcitx.Fcitx5", "/controller", "org.fcitx.Fcitx.Controller1.SetCurrentIM", "rime")
        def schema_ready():
            if rime("GetCurrentSchema") == "rime_frost":
                return True
            # Native contexts create the Rime session on the first key.
            # Any fallback text during deployment is cleared below.
            x("key", "n", "Escape")
            return False
        wait_until(schema_ready, "Rime schema not ready", 120)

        def key(*args):
            x("key", "--clearmodifiers", "--delay", "80", *args)
        def type_text(text):
            x("type", "--clearmodifiers", "--delay", "85", text)
        def expect(expected):
            actual = []
            def matches():
                value = evaluate("document.activeElement instanceof HTMLInputElement ? document.activeElement.value : null")
                actual[:] = [value]
                return value == expected
            try:
                wait_until(matches, f"Expected {expected!r}", 5)
            except AssertionError:
                report["checks"].append({"expected": expected, "actual": actual, "passed": False})
                raise AssertionError(f"Expected {expected!r}, got {actual!r}")
            report["checks"].append({"expected": expected, "actual": actual[0], "passed": True})
            key("End")

        rime("SetAsciiMode", "false")
        key("ctrl+a", "BackSpace", "ctrl+shift+j")
        type_text("nihao")
        time.sleep(.3)
        ImageGrab.grab(xdisplay=env["DISPLAY"]).save(PROFILE / "candidate.png")
        key("space")
        expect("你好")
        key("Shift_L")
        type_text("abc")
        expect("你好 abc")
        for _ in range(int(os.environ.get("QIWO_WAYLAND_STRESS", "10"))):
            rime("SetAsciiMode", "true")
            key("ctrl+a", "BackSpace")
            type_text("abc")
            key("Home", "Shift_L")
            type_text("nihao")
            key("space")
            expect("你好 abc")
            key("ctrl+a")
            type_text("nihao")
            key("space")
            expect("你好")
        click(350, 180)
        click(400, 385)
        key("End", "Shift_L")
        type_text("xyz")
        expect("你好 xyz")
        key("ctrl+shift+k", "ctrl+a", "BackSpace")
        rime("SetAsciiMode", "false")
        type_text("nihao")
        key("space", "Shift_L")
        type_text("abc")
        expect("你好abc")
        debug = call("org.fcitx.Fcitx5", "/controller", "org.fcitx.Fcitx.Controller1.DebugInfo")[0]
        (PROFILE / "element-debug.txt").write_text(debug)
        active = re.findall(r"program:element[^ ]* frontend:wayland cap:([0-9a-f]+) focus:1", debug)
        assert active and int(active[0], 16) & (1 << 6), "No native surrounding-text capability"
        assert "im-fcitx5.so" not in Path(f"/proc/{app.pid}/maps").read_text(), "GTK module bypassed native test"
        ImageGrab.grab(xdisplay=env["DISPLAY"]).save(PROFILE / "result.png")
        report.update(passed=True, stress_rounds=int(os.environ.get("QIWO_WAYLAND_STRESS", "10")),
            cases=["Chinese candidate/commit", "Shift mixed input", "boundary spacing on/off",
                   "cursor insertion", "selection replacement", "focus change"],
            capability=active[0], addon=info)
        print(f"PASS: Element native Wayland text-input-v{PROTOCOL} input, context, spacing and editing", flush=True)
    except Exception as error:
        report["error"] = str(error)
        try:
            debug = call("org.fcitx.Fcitx5", "/controller", "org.fcitx.Fcitx.Controller1.DebugInfo")[0]
            (PROFILE / "element-debug.txt").write_text(debug)
        except (UnboundLocalError, subprocess.SubprocessError, OSError):
            pass
        if server and server.poll() is None:
            ImageGrab.grab(xdisplay=env["DISPLAY"]).save(PROFILE / "failure.png")
        raise
    finally:
        for wakeup in wakeups:
            stop(wakeup)
        stop(app)
        stop(wm)  # KWin owns Fcitx's privileged connection and lifetime.
        stop(server)
        report["process_cleanup"] = all(not Path(f"/proc/{pid}").exists() for pid in observed_pids)
        (PROFILE / "result.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    assert report["process_cleanup"], "Native test child leaked"


def main():
    if "--inside-private-bus" in sys.argv:
        if not os.environ.get("QIWO_NATIVE_TEST_CHILD") or not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
            raise RuntimeError("Use the test wrapper to create a private bus")
        inside()
        return 0
    for command in ("kwin_wayland", "gdbus", "xwininfo"):
        if not shutil.which(command):
            raise RuntimeError(f"Missing test dependency: {command}")
    if not executable("element"):
        raise RuntimeError("Element is not installed")
    PROFILE.mkdir(parents=True, exist_ok=True)
    PROFILE.chmod(0o700)
    with (PROFILE / "test.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        (PROFILE / "result.json").unlink(missing_ok=True)
        env = dict(os.environ)
        env["QIWO_NATIVE_TEST_CHILD"] = "1"
        for key in ("DBUS_SESSION_BUS_ADDRESS", "DISPLAY", "WAYLAND_DISPLAY", "WAYLAND_SOCKET",
                    "SESSION_MANAGER", "QT_QPA_PLATFORM", "QT_PLUGIN_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH",
                    "LD_LIBRARY_PATH", "LD_PRELOAD", "FCITX_ENABLE_SYNC_MODE", "IBUS_ENABLE_SYNC_MODE"):
            env.pop(key, None)
        for kind in ("config", "data", "cache", "state", "runtime"):
            path = PROFILE / kind
            path.mkdir(exist_ok=True); path.chmod(0o700)
            env["XDG_" + ("RUNTIME_DIR" if kind == "runtime" else kind.upper() + "_HOME")] = str(path)
        # A shared lock covers every artifact directory using the same native
        # probe; its builder must never overwrite an already loaded library.
        with ExitStack() as probe_stack:
            if env.get("QIWO_WAYLAND_KWIN_V1_FIX") == "1":
                probe_root = WORKSPACE / "local-artifacts/qiwo-wayland-diagnostics"
                probe_root.mkdir(parents=True, exist_ok=True)
                probe_lock = probe_stack.enter_context((probe_root / "build.lock").open("a"))
                fcntl.flock(probe_lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
            return run_private(env)


def run_private(env):
    runner = subprocess.Popen(["dbus-run-session", "--", sys.executable, __file__, "--inside-private-bus"],
                              env=env, start_new_session=True)
    try:
        return runner.wait(timeout=360)
    finally:
        # Also close private bus activation services if a test fails.
        try:
            os.killpg(runner.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        stop(runner)


if __name__ == "__main__":
    raise SystemExit(main())
