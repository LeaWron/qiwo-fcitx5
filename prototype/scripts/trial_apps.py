#!/usr/bin/env python3
"""Known applications launched only inside the private trial session."""
import os
import json
from pathlib import Path
import shutil
import subprocess

WORKSPACE = Path(__file__).resolve().parents[3]
SUPPORT = WORKSPACE / "local-artifacts/qiwo-fcitx5-apps"
PAGE = Path(__file__).resolve().parents[1] / "compatibility.html"
LABELS = {"kate": "Kate · Qt 6", "firefox": "Firefox · 浏览器", "element": "Element · Electron"}


def executable(name):
    # Snap launchers replace environment and profiles. Use the mounted binary
    # for this development trial; this does not verify Snap confinement.
    candidates = {
        "kate": [shutil.which("kate")],
        "firefox": ["/usr/lib/firefox/firefox", "/snap/firefox/current/usr/lib/firefox/firefox"],
        "element": ["/opt/Element/element-desktop", "/snap/element-desktop/current/opt/Element/element-desktop"],
    }
    return next((Path(p) for p in candidates[name] if p and Path(p).is_file()), None)


def unavailable(name):
    if not executable(name):
        return "未找到应用"
    if not (SUPPORT / "lib/libFcitx5GClient.so.2").is_file():
        return "请先运行 addon/app-dependencies.py"
    if name in ("firefox", "element") and not (SUPPORT / "gtk-x11/im-fcitx5.so").is_file():
        return "请先运行 addon/app-dependencies.py 准备 X11 GTK 输入模块"
    if name == "kate":
        try:
            info = json.loads((SUPPORT / "qt-x11/build-info.json").read_text())
            version = subprocess.check_output(
                ["dpkg-query", "-W", "-f=${Version}", "libqt6core6t64"], text=True)
            if version != info["qt_package"]:
                return "系统 Qt 已更新，请重新准备匹配的 X11 输入模块"
            if not (SUPPORT / "qt-x11/plugins/platforminputcontexts/libfcitx5platforminputcontextplugin.so").is_file():
                raise FileNotFoundError()
        except (OSError, ValueError, KeyError, subprocess.CalledProcessError):
            return "请先运行 addon/app-dependencies.py 准备 X11 Qt 输入模块"
    return ""


def launch(name):
    if name not in LABELS:
        raise ValueError("Unknown trial application")
    env = dict(os.environ)
    if not env.get("QIWO_TRIAL_WRAPPER") or not env.get("DBUS_SESSION_BUS_ADDRESS"):
        raise RuntimeError("请从隔离试用窗口启动应用")
    reason = unavailable(name)
    if reason:
        raise RuntimeError(reason)
    # Each app has its own settings and profile, even relative to other trial
    # apps. The bus and IM module cache still point to the private Fcitx.
    trial = Path(env["FCITX_CONFIG_HOME"]).parent.parent
    profile = trial / "apps" / name
    profile.mkdir(parents=True, exist_ok=True)
    profile.chmod(0o700)
    for kind in ("config", "data", "cache", "state", "profile"):
        (profile / kind).mkdir(parents=True, exist_ok=True)
    env.update({"XDG_CONFIG_HOME": str(profile / "config"), "XDG_DATA_HOME": str(profile / "data"),
                "XDG_CACHE_HOME": str(profile / "cache"), "XDG_STATE_HOME": str(profile / "state"),
                "LD_LIBRARY_PATH": str(SUPPORT / "lib"),
                "GTK_IM_MODULE": "fcitx", "QT_IM_MODULE": "fcitx", "QT_QPA_PLATFORM": "xcb",
                "GDK_BACKEND": "x11", "MOZ_ENABLE_WAYLAND": "0", "GTK_USE_PORTAL": "0",
                "QT_NO_XDG_DESKTOP_PORTAL": "1"})
    for key in ("LD_PRELOAD", "WAYLAND_DISPLAY", "QT_PLUGIN_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH", "SESSION_MANAGER"):
        env.pop(key, None)
    binary = executable(name)
    if name in ("firefox", "element"):
        cache = profile / "immodules.cache"
        cache.write_bytes(subprocess.check_output([
            "/usr/lib/x86_64-linux-gnu/libgtk-3-0t64/gtk-query-immodules-3.0",
            str(SUPPORT / "gtk-x11/im-fcitx5.so")], env=env))
        env["GTK_IM_MODULE_FILE"] = str(cache)
    if name == "kate":
        env["QT_PLUGIN_PATH"] = str(SUPPORT / "qt-x11/plugins")
        command = [str(binary), "--new", "--startanon", "--block"]
    elif name == "firefox":
        # Explicit profile and no-remote guarantee no handoff to an existing browser.
        command = [str(binary), "--no-remote", "--new-instance", "--profile", str(profile / "profile"), PAGE.as_uri()]
        prefs = profile / "profile/user.js"
        prefs.write_text('user_pref("browser.shell.checkDefaultBrowser", false);\n'
                         'user_pref("browser.aboutwelcome.enabled", false);\n'
                         'user_pref("browser.startup.firstrunSkipsHomepage", true);\n'
                         'user_pref("datareporting.policy.dataSubmissionEnabled", false);\n')
    else:
        command = [str(binary), "--profile-dir", str(profile / "profile"), "--no-update", "--ozone-platform=x11", "--password-store=basic"]
    with (profile / "launch.log").open("w") as log:
        child = subprocess.Popen(command, env=env, stdout=log, stderr=subprocess.STDOUT)
    child.qiwo_app = name
    return child
