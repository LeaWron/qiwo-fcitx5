#!/usr/bin/env python3
"""Exercise real companion commands and the native window on the private trial bus."""
import http.server
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

ADDON = Path(__file__).resolve().parents[1]
WORKSPACE = ADDON.parents[1]
OUTPUT = WORKSPACE / "local-artifacts/qiwo-fcitx5-companion"
os.environ["QIWO_FCITX5_ARTIFACTS"] = str(OUTPUT)
os.environ["QIWO_TRIAL_COMPANION"] = str(ADDON / "companion-launch.py")
from desktop_sync import Dav, main, wait_until


def exercise(env, xdo, snapshot, english):
    from PIL import ImageGrab
    profile = OUTPUT / "trial-autotest"
    session = json.loads((profile / "session.json").read_text())
    app_env = dict(env, DBUS_SESSION_BUS_ADDRESS=session["bus"],
        QIWO_COMPANION_TEST_PROFILE=str(profile), QIWO_COMPANION_TEST_DAV=DAV_URL,
        XDG_CONFIG_HOME=str(profile / "config"), XDG_DATA_HOME=str(profile / "data"),
        XDG_CACHE_HOME=str(profile / "cache"), XDG_RUNTIME_DIR=str(profile / "runtime"),
        GTK_IM_MODULE_FILE=str(profile / "immodules.cache"), GTK_IM_MODULE="fcitx",
        NO_AT_BRIDGE="1", GSETTINGS_BACKEND="memory", GDK_BACKEND="x11")
    app_env.pop("LD_LIBRARY_PATH", None)
    app_env.pop("LD_PRELOAD", None)
    # A private IBus sentinel proves no migration, account write, or ibus restart occurred.
    sentinel = profile / "config/qiwo/webdav.conf"
    sentinel.parent.mkdir(parents=True, exist_ok=True)
    sentinel.write_text("[webdav]\nurl=https://untouched.invalid/\n")
    original = sentinel.read_bytes()
    # Cargo's compiler-artifact output distinguishes tests from ordinary executables.
    harness = Path((WORKSPACE / "local-artifacts/qiwo-companion-fcitx5/test-harness.txt").read_text().strip())
    assert harness.is_file(), "Build companion tests first"
    result = subprocess.run([harness, "--ignored", "--exact", "fcitx::tests::private_instance_integration", "--nocapture"],
                   env=app_env, timeout=210)
    if result.returncode:
        subprocess.run(["gdbus", "call", "--session", "--dest", "org.fcitx.Fcitx5", "--object-path", "/rime",
            "--method", "org.fcitx.Fcitx.Rime1.GetWebDavSyncError"], env=app_env, timeout=5)
        result.check_returncode()
    assert sentinel.read_bytes() == original
    assert Dav.methods and "PUT" in Dav.methods
    manifest = json.loads(Dav.files[".qiwo-sync-manifest.json"])
    assert manifest["frontend"] == "fcitx5-rime"
    print("PASS: real assistant commands, exact config, complete sync, deploy, update guards and IBus isolation", flush=True)

    with (OUTPUT / "companion-gui.log").open("w") as log:
        app = subprocess.Popen([sys.executable, ADDON / "companion-launch.py"], env=app_env,
                               stdout=log, stderr=subprocess.STDOUT)
        try:
            windows = []
            def visible():
                assert app.poll() is None, "Companion exited; inspect companion-gui.log"
                result = subprocess.run([xdo, "search", "--onlyvisible", "--pid", str(app.pid)], env=env,
                                        text=True, capture_output=True)
                windows[:] = result.stdout.split()
                return bool(windows)
            wait_until(visible, "No assistant window", 25)
            subprocess.run([xdo, "windowfocus", "--sync", windows[-1]], env=env, check=True)
            time.sleep(3)
            ImageGrab.grab(xdisplay=env["DISPLAY"]).save(OUTPUT / "companion-window.png")
            # Focus from the heading: details summary → URL → username.
            subprocess.run([xdo, "mousemove", "--window", windows[-1], "30", "30", "click", "1",
                            "key", "Tab", "Tab", "Tab"], env=env, check=True)
            subprocess.run(["gdbus", "call", "--session", "--dest", "org.fcitx.Fcitx5", "--object-path", "/rime",
                "--method", "org.fcitx.Fcitx.Rime1.SetAsciiMode", "false"], env=app_env, check=True, capture_output=True)
            subprocess.run([xdo, "type", "--clearmodifiers", "--delay", "100", "nihao"], env=env, check=True)
            subprocess.run([xdo, "key", "space", "ctrl+a", "ctrl+c"], env=env, check=True)
            time.sleep(0.2)
            copied = subprocess.check_output(["xclip", "-selection", "clipboard", "-o"], env=env, text=True, timeout=5)
            assert copied == "你好", f"Assistant IM input mismatch: {copied!r}"
            subprocess.run([xdo, "key", "BackSpace"], env=env, check=True)
            # Edit the actual device field and save through the shipped webview.
            import ast
            def call(method):
                result = subprocess.check_output(["gdbus", "call", "--session", "--dest", "org.fcitx.Fcitx5",
                    "--object-path", "/rime", "--method", "org.fcitx.Fcitx.Rime1." + method],
                    env=app_env, text=True, timeout=5)
                return ast.literal_eval(result)[0]
            label = f"UI Desktop {app.pid}"
            expected_id = label.lower().replace(" ", "-")
            subprocess.run(["gdbus", "call", "--session", "--dest", "org.fcitx.Fcitx5", "--object-path", "/rime",
                "--method", "org.fcitx.Fcitx.Rime1.SetAsciiMode", "true"], env=app_env, check=True, capture_output=True)
            subprocess.run([xdo, "key", "Tab", "Tab", "ctrl+a"], env=env, check=True)
            subprocess.run([xdo, "type", "--clearmodifiers", label], env=env, check=True)
            subprocess.run([xdo, "key", "Tab", "Return"], env=env, check=True)
            wait_until(lambda: call("GetQiwoCompanionInfo")[3] == expected_id and call("GetWebDavSyncStatus") == "succeeded",
                       "UI save did not change the native device ID", 90)
            time.sleep(0.8)  # Let the save reply refresh the visible normalized field.
            # The temporarily disabled Save button loses focus during maintenance.
            subprocess.run([xdo, "mousemove", "--window", windows[-1], "30", "30", "click", "1",
                            "key", "Tab", "Tab", "Tab", "Tab", "Tab", "ctrl+a", "ctrl+c"], env=env, check=True)
            def field_refreshed():
                return subprocess.check_output(["xclip", "-selection", "clipboard", "-o"],
                    env=env, text=True, timeout=5) == expected_id
            # WebKit transfers the selection to the clipboard asynchronously.
            wait_until(field_refreshed, "UI did not show/copy the normalized device ID", 5)
            subprocess.run([xdo, "key", "Tab", "Tab", "Tab", "Return"], env=env, check=True)
            def uploaded_new_id():
                data = Dav.files.get(".qiwo-sync-manifest.json")
                return data and json.loads(data)["deviceId"] == expected_id and call("GetWebDavSyncStatus") == "succeeded"
            wait_until(uploaded_new_id, "Sync after UI rename used the wrong ID", 90)
            time.sleep(0.8)
            ImageGrab.grab(xdisplay=env["DISPLAY"]).save(OUTPUT / "companion-identity-window.png")
            assert app.poll() is None
            print("PASS: native assistant Chinese input, editable device ID, save/normalize/reload and subsequent sync", flush=True)
        finally:
            app.terminate()
            try: app.wait(timeout=10)
            except subprocess.TimeoutExpired: app.kill(); app.wait()
    title = "齐我输入法 · 隔离试用"
    window = subprocess.check_output([xdo, "search", "--onlyvisible", "--name", title], env=env, text=True).split()[-1]
    subprocess.run([xdo, "windowfocus", "--sync", window], env=env, check=True)


if __name__ == "__main__":
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Dav)
    DAV_URL = f"http://127.0.0.1:{server.server_port}/dav"
    Dav.gate.set()
    thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
    config = OUTPUT / "trial-autotest/config/fcitx5/conf/qiwo-webdav.json"
    if config.exists(): raise RuntimeError("Refusing to overwrite existing test settings")
    try:
        main(after_input=exercise, modes=(False,))
    finally:
        server.shutdown(); server.server_close(); thread.join()
        config.unlink(missing_ok=True)
