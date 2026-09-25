#!/usr/bin/env python3
"""Runtime of the dedicated Qiwo validation session (not a Plasma replacement)."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent
PROFILE = ROOT / "profile"


def manifest():
    return json.loads((ROOT / "manifest.json").read_text())


def check():
    data = manifest()
    if data["owner_uid"] != os.getuid() or Path(data["root"]) != ROOT:
        raise RuntimeError("此验证会话只供准备它的用户使用，且不能移动安装目录")
    for name, version in data["packages"].items():
        actual = subprocess.check_output(["dpkg-query", "-W", "-f=${Version}", name], text=True)
        if actual != version:
            raise RuntimeError(f"系统版本已改变：{name} {actual}；需重新构建并验证")
    for name, digest in data["files"].items():
        path = Path(name)
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise RuntimeError(f"组件缺失或已改变：{path}；需重新准备验证会话")
    return data


def private_environment(data, nested):
    env = dict(os.environ)
    for key in ("DBUS_SESSION_BUS_ADDRESS", "SESSION_MANAGER", "DISPLAY", "WAYLAND_DISPLAY", "WAYLAND_SOCKET",
                "LD_LIBRARY_PATH", "LD_PRELOAD", "QT_PLUGIN_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH",
                "GTK_IM_MODULE", "GTK_IM_MODULE_FILE", "QT_IM_MODULE", "XMODIFIERS", "QT_QPA_PLATFORM",
                "GDK_BACKEND", "FCITX_ENABLE_SYNC_MODE", "IBUS_ENABLE_SYNC_MODE", "WAYLAND_DEBUG"):
        env.pop(key, None)
    for kind in ("config", "data", "cache", "state"):
        path = PROFILE / kind
        path.mkdir(parents=True, exist_ok=True); path.chmod(0o700)
        env["XDG_" + kind.upper() + "_HOME"] = str(path)
    runtime = PROFILE / "runtime" if nested else Path(env["XDG_RUNTIME_DIR"])
    runtime.mkdir(parents=True, exist_ok=True)
    if runtime.stat().st_uid != os.getuid():
        raise RuntimeError("Wrong runtime directory owner")
    if nested:
        runtime.chmod(0o700)
    env.update(XDG_RUNTIME_DIR=str(runtime), XDG_CURRENT_DESKTOP="KDE", QIWO_WAYLAND_SESSION="1",
               QIWO_SESSION_MODE="nested" if nested else "drm",
               GTK_USE_PORTAL="0", QT_NO_XDG_DESKTOP_PORTAL="1", NO_AT_BRIDGE="1")
    config = PROFILE / "config/fcitx5"
    (config / "conf").mkdir(parents=True, exist_ok=True)
    for source, dest in (("profile", "profile"), ("rime.conf", "conf/rime.conf"), ("classicui.conf", "conf/classicui.conf")):
        shutil.copyfile(ROOT / "templates" / source, config / dest)
    (config / "config").write_text("[Behavior]\nActiveByDefault=True\nShareInputState=Program\n[Hotkey]\nAltTriggerKeys=\n")
    user = PROFILE / "data/fcitx5/rime"
    user.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ROOT / "templates/fcitx5.custom.yaml", user / "fcitx5.custom.yaml")
    (user / "rime_frost.custom.yaml").write_text("patch:\n  key_binder/bindings/+:\n"
        "    - {when: always, accept: Control+Shift+J, set_option: auto_commit_spacing}\n"
        "    - {when: always, accept: Control+Shift+K, unset_option: auto_commit_spacing}\n")
    shutil.copytree(ROOT / "templates/themes", PROFILE / "data/fcitx5/themes", dirs_exist_ok=True)
    (PROFILE / "config/kwinrc").write_text("[Plugins]\nqiwo_session_v1Enabled=true\n")
    return env


def start(args):
    data = check()
    if not args.nested:
        if os.environ.get("XDG_SESSION_TYPE") != "wayland" or os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY"):
            raise RuntimeError("请从登录界面选择 Qiwo Wayland 验证；不会替换正在运行的桌面")
    with (ROOT / "session.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        env = private_environment(data, args.nested)
        if args.nested:
            env["QIWO_NESTED_DISPLAY"] = args.nested
        if args.smoke:
            env["QIWO_SESSION_SMOKE"] = "1"
        (PROFILE / "status.json").unlink(missing_ok=True)
        runner = subprocess.Popen(["dbus-run-session", "--", "/usr/bin/python3", str(ROOT / "runtime.py"), "inside"],
                                  env=env, start_new_session=True)
        def interrupted(signum, _frame):
            raise SystemExit(128 + signum)
        previous_handler = signal.signal(signal.SIGTERM, interrupted)
        try:
            result = runner.wait(timeout=150 if args.smoke else None)
        finally:
            try:
                os.killpg(runner.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                runner.wait(timeout=10)
            except subprocess.TimeoutExpired:
                os.killpg(runner.pid, signal.SIGKILL); runner.wait()
            signal.signal(signal.SIGTERM, previous_handler)
        return result


def inside():
    if os.environ.get("QIWO_WAYLAND_SESSION") != "1":
        raise RuntimeError("Use the session entry")
    env = dict(os.environ, QT_PLUGIN_PATH=str(ROOT / "plugins"))
    command = ["kwin_wayland", "--socket", "qiwo-validation", "--no-lockscreen", "--no-global-shortcuts",
               "--no-kactivities", "--inputmethod", str(ROOT / "input-method"),
               "--exit-with-session", str(ROOT / "launcher")]
    if os.environ.get("QIWO_SESSION_MODE") == "nested":
        command += ["--x11-display", os.environ["QIWO_NESTED_DISPLAY"], "--width", "1000", "--height", "760"]
        env.update(KWIN_COMPOSE="Q", KWIN_DEVICE_SKIPS_INPUT_METHOD="qiwo-no-skipped-device")
    else:
        command += ["--drm"]
    with (PROFILE / "kwin.log").open("w") as log:
        wm = subprocess.Popen(command, env=env, stdout=log, stderr=log)
        (PROFILE / "kwin.pid").write_text(str(wm.pid))
        return wm.wait()


def im():
    if os.environ.get("QIWO_WAYLAND_SESSION") != "1" or not os.environ.get("WAYLAND_SOCKET"):
        raise RuntimeError("KWin must start the input method with its privileged socket")
    engine = Path(manifest()["engine"])
    sdk = engine / "sysroot"
    os.environ.update(LD_LIBRARY_PATH=str(sdk / "usr/lib/x86_64-linux-gnu"),
        FCITX_CONFIG_HOME=str(PROFILE / "config/fcitx5"), FCITX_CONFIG_DIRS=str(ROOT / "empty-config"),
        FCITX_DATA_DIRS=f"{engine}/install/share/fcitx5:{sdk}/usr/share/fcitx5",
        FCITX_ADDON_DIRS=f"{engine}/install/lib/fcitx5:{sdk}/usr/lib/x86_64-linux-gnu/fcitx5")
    (PROFILE / "fcitx.pid").write_text(str(os.getpid()))
    log = os.open(PROFILE / "fcitx.log", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.dup2(log, 1); os.dup2(log, 2); os.close(log)
    binary = str(sdk / "usr/bin/fcitx5")
    os.execv(binary, [binary, "-D", "--disable=all", "--enable=keyboard,dbus,wayland,waylandim,rime,classicui"])


def ui():
    # Update only this session's private bus. Portal helpers otherwise inherit
    # its pre-compositor environment and cannot connect to the new display.
    os.environ.update(GDK_BACKEND="wayland", QT_QPA_PLATFORM="wayland")
    subprocess.run(["dbus-update-activation-environment", "WAYLAND_DISPLAY", "GDK_BACKEND", "QT_QPA_PLATFORM"],
                   check=True, timeout=5)
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk, GLib
    if os.environ.get("QIWO_WAYLAND_SESSION") != "1":
        raise RuntimeError("Use the session entry")
    children = []
    window = Gtk.Window(title="Qiwo Wayland 验证")
    window.set_default_size(680, 480)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14, margin=24)
    window.add(box)
    title = Gtk.Label(label="Qiwo Wayland 输入验证")
    box.pack_start(title, False, False, 0)
    status = Gtk.Label(label="正在启动输入法…", wrap=True)
    box.pack_start(status, False, False, 0)
    help_text = Gtk.Label(label="打开 Element 后，在 Other homeserver 地址框测试，不登录账号。\n"
        "Ctrl+Shift+J 开启自动空格，Ctrl+Shift+K 关闭；Shift 切换中英文。\n"
        "验证：你好 abc、光标前插入、全选替换、切换焦点、候选位置。\n"
        "首次输入需要等待方案部署。关闭此窗口即可结束验证会话。", wrap=True)
    box.pack_start(help_text, False, False, 0)
    def launch(_button, name):
        env = dict(os.environ)
        for key in ("QT_PLUGIN_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH", "LD_LIBRARY_PATH", "LD_PRELOAD"):
            env.pop(key, None)
        app_root = PROFILE / "apps" / name
        for kind in ("config", "data", "cache", "state", "profile"):
            path = app_root / kind; path.mkdir(parents=True, exist_ok=True)
            if kind != "profile": env["XDG_" + kind.upper() + "_HOME"] = str(path)
        env.update(GDK_BACKEND="wayland", GTK_IM_MODULE="wayland", QT_QPA_PLATFORM="wayland")
        env.pop("QT_IM_MODULE", None)
        if name == "element":
            binary = next((p for p in ("/opt/Element/element-desktop", "/snap/element-desktop/current/opt/Element/element-desktop") if Path(p).is_file()), None)
            command = [binary, "--profile-dir", str(app_root / "profile"), "--no-update", "--ozone-platform=wayland",
                       "--enable-wayland-ime", "--wayland-text-input-version=1", "--password-store=basic"]
        else:
            command = [shutil.which("kate"), "--new", "--startanon", "--block"]
        if not command[0]:
            status.set_text("未找到应用"); return
        with (app_root / "launch.log").open("a") as log:
            children.append(subprocess.Popen(command, env=env, stdout=log, stderr=log))
        status.set_text("应用已启动；请使用空白配置测试。Element 未显示时可再次点击唤起。")
    buttons = []
    for name, label in (("element", "打开 Element · 空白配置"), ("kate", "打开 Kate · 空白文档")):
        button = Gtk.Button(label=label); button.set_sensitive(False)
        button.connect("clicked", launch, name); buttons.append(button)
        box.pack_start(button, False, False, 0)
    expander = Gtk.Expander(label="记录 Element 手动验收结果")
    checklist = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
    expander.add(checklist)
    checks = []
    for label in ("中文候选和提交正确", "开启空格后得到：你好 abc", "关闭空格后得到：你好abc",
                  "光标前插入和全选替换正确", "切换焦点后输入正确", "真实显示器上的候选位置和缩放正确"):
        item = Gtk.CheckButton(label=label); checks.append(item)
        checklist.pack_start(item, False, False, 0)
    save = Gtk.Button(label="保存验收结果")
    save.set_sensitive(False)
    def save_result(_button):
        evidence = json.loads((PROFILE / "status.json").read_text())
        evidence.update(verification="user-reported", checks={item.get_label(): item.get_active() for item in checks})
        evidence["manual_input_passed"] = all(evidence["checks"].values())
        evidence["real_session_verified"] = evidence["mode"] == "drm" and evidence["manual_input_passed"]
        (PROFILE / "manual-result.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n")
        status.set_text("验收结果已保存。可以结束会话，回到原来的桌面。")
    save.connect("clicked", save_result)
    checklist.pack_start(save, False, False, 0)
    box.pack_start(expander, False, False, 0)
    done = Gtk.Button(label="结束验证会话")
    done.connect("clicked", lambda _b: window.destroy())
    box.pack_end(done, False, False, 0)
    def close(*_):
        for child in children:
            if child.poll() is None: child.terminate()
        Gtk.main_quit()
    window.connect("destroy", close)
    window.show_all()
    started = time.monotonic()
    def ready():
        try:
            base = ["gdbus", "call", "--session", "--dest", "org.fcitx.Fcitx5"]
            subprocess.run(base + ["--object-path", "/controller", "--method", "org.fcitx.Fcitx.Controller1.GetConfig",
                "fcitx://config/addon/rime"], check=True, timeout=2, capture_output=True)
            raw = subprocess.check_output(base + ["--object-path", "/rime", "--method", "org.fcitx.Fcitx.Rime1.GetQiwoCompanionInfo"], timeout=2, text=True)
            info = GLib.Variant.parse(None, raw, None, None).unpack()[0]
            assert info[0] == "qiwo-fcitx5-v1" and Path(info[1]) == PROFILE / "data/fcitx5/rime"
            assert "QIWO_SESSION_V1_FORWARDER_LOADED" in (PROFILE / "kwin.log").read_text()
            engine = Path(manifest()["engine"])
            pid = int((PROFILE / "fcitx.pid").read_text())
            assert str(engine / "install/lib/fcitx5/librime.so") in Path(f"/proc/{pid}/maps").read_text()
            report = {"ready": True, "mode": os.environ["QIWO_SESSION_MODE"], "real_session_verified": False,
                      "packages": manifest()["packages"], "input_method_pid": pid,
                      "note": "Startup check only; physical display and input require manual validation."}
            support = subprocess.check_output(["gdbus", "call", "--session", "--dest", "org.kde.KWin",
                "--object-path", "/KWin", "--method", "org.kde.KWin.supportInformation"], timeout=2, text=True)
            (PROFILE / "kwin-support.txt").write_text(support)
            (PROFILE / "status.json").write_text(json.dumps(report, indent=2) + "\n")
            status.set_text("输入法与兼容组件已就绪。请打开应用进行输入测试。")
            for button in buttons: button.set_sensitive(True)
            save.set_sensitive(True)
            if os.environ.get("QIWO_SESSION_SMOKE") == "1":
                GLib.timeout_add_seconds(3, lambda: (window.destroy(), False)[1])
            return False
        except (OSError, subprocess.SubprocessError, AssertionError, GLib.Error) as error:
            if time.monotonic() - started > 90:
                status.set_text("启动检查失败，请结束会话后查看 profile 下的日志。")
                (PROFILE / "status.json").write_text(json.dumps({"ready": False, "error": str(error)}) + "\n")
                if os.environ.get("QIWO_SESSION_SMOKE") == "1": window.destroy()
                return False
            return True
    GLib.timeout_add_seconds(1, ready)
    Gtk.main()
    for child in children:
        try: child.wait(timeout=3)
        except subprocess.TimeoutExpired: child.kill(); child.wait()
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("check", "start", "inside", "im", "ui"))
    parser.add_argument("--nested", metavar="X_DISPLAY")
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    if args.action == "check":
        check(); print("PASS: owner, system ABI and payload integrity"); return 0
    return {"start": lambda: start(args), "inside": inside, "im": im, "ui": ui}[args.action]()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"Qiwo Wayland session: {error}", file=sys.stderr)
        raise SystemExit(1)
