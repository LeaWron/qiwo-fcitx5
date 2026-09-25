#!/usr/bin/env python3
"""Start a real GTK trial on a private bus; never register XIM or IBus services."""
import ctypes
import fcntl
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time

from prepare import ARTIFACTS, PROTOTYPE
from smoke import environment

TRIAL = ARTIFACTS / ("trial-autotest" if os.environ.get("QIWO_TRIAL_AUTOTEST") else "trial")


def fcitx_selection_owner():
    x11 = ctypes.CDLL("libX11.so.6")
    x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
    x11.XOpenDisplay.restype = ctypes.c_void_p
    x11.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
    x11.XInternAtom.restype = ctypes.c_ulong
    x11.XGetSelectionOwner.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
    x11.XGetSelectionOwner.restype = ctypes.c_ulong
    x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
    display = x11.XOpenDisplay(None)
    if not display:
        raise RuntimeError("无法连接当前 X11 桌面。请从桌面打开试用入口。")
    try:
        atom = x11.XInternAtom(display, b"_FCITX_SERVER", True)
        return x11.XGetSelectionOwner(display, atom) if atom else 0
    finally:
        x11.XCloseDisplay(display)


def prepare_trial():
    root = ARTIFACTS / "sysroot"
    module = root / "usr/lib/x86_64-linux-gnu/gtk-3.0/3.0.0/immodules/im-fcitx5.so"
    for required in (module, ARTIFACTS / "install/lib/fcitx5/librime.so", root / "usr/bin/fcitx5"):
        if not required.is_file():
            raise RuntimeError(f"缺少试用依赖：{required}。请按 README 构建原型。")
    for directory in ("config/fcitx5/conf", "data/fcitx5", "cache", "state", "runtime"):
        (TRIAL / directory).mkdir(parents=True, exist_ok=True)
    (TRIAL / "runtime").chmod(0o700)
    config = TRIAL / "config/fcitx5"
    for source, target in (("profile", "profile"), ("rime.conf", "conf/rime.conf"), ("classicui.conf", "conf/classicui.conf")):
        if not (config / target).exists():
            shutil.copyfile(PROTOTYPE / "config" / source, config / target)
    global_config = "[Behavior]\nActiveByDefault=True\nShareInputState=Program\n"
    if os.environ.get("QIWO_TRIAL_HAS_SPACING"):
        # Keep the engine active in Rime's ASCII mode so direct commits can be
        # formatted; Fcitx's default Shift temporary-deactivation bypasses it.
        global_config += "\n[Hotkey]\nAltTriggerKeys=\n"
    (config / "config").write_text(global_config)
    user = TRIAL / "data/fcitx5/rime"
    if not user.exists():
        # Only copy the prototype's disposable profile, never the user's IBus data.
        shutil.copytree(ARTIFACTS / "data/fcitx5/rime", user)
    custom = user / "fcitx5.custom.yaml"
    custom.write_text("patch:\n  app_options:\n    qiwo-trial-editor:\n      ascii_mode: false\n    qiwo-trial-terminal:\n      ascii_mode: true\n")
    shutil.copytree(PROTOTYPE / "themes", TRIAL / "data/fcitx5/themes", dirs_exist_ok=True)
    env = environment()
    env.update({
        "XDG_CONFIG_HOME": str(TRIAL / "config"), "XDG_DATA_HOME": str(TRIAL / "data"),
        "XDG_CACHE_HOME": str(TRIAL / "cache"), "XDG_RUNTIME_DIR": str(TRIAL / "runtime"),
        "XDG_STATE_HOME": str(TRIAL / "state"),
        "FCITX_CONFIG_HOME": str(config), "GTK_IM_MODULE": "fcitx",
        "GDK_BACKEND": "x11", "GSETTINGS_BACKEND": "memory", "NO_AT_BRIDGE": "1",
    })
    env.pop("WAYLAND_DISPLAY", None)
    query = "/usr/lib/x86_64-linux-gnu/libgtk-3-0t64/gtk-query-immodules-3.0"
    cache = TRIAL / "immodules.cache"
    cache.write_bytes(subprocess.check_output([query, str(module)], env=env))
    env["GTK_IM_MODULE_FILE"] = str(cache)
    return env


def bus_call(env, method, *args):
    return subprocess.check_output([
        "gdbus", "call", "--session", "--dest", "org.fcitx.Fcitx5", "--object-path", "/controller",
        "--method", "org.fcitx.Fcitx.Controller1." + method, *args,
    ], env=env, text=True, timeout=10)


def session():
    address = os.environ.get("DBUS_SESSION_BUS_ADDRESS")
    if not os.environ.get("QIWO_TRIAL_WRAPPER") or not address or address == os.environ.get("QIWO_TRIAL_PARENT_BUS"):
        raise RuntimeError("试用必须由入口创建独立会话。")
    env = prepare_trial()
    # Services activated by this private bus (e.g. portals) must also use the
    # trial directories, not the environment captured from the desktop wrapper.
    activation = dict(env, LD_LIBRARY_PATH="", LD_PRELOAD="", SESSION_MANAGER="")
    subprocess.run(["dbus-update-activation-environment", "DISPLAY", "XDG_CONFIG_HOME", "XDG_DATA_HOME",
                    "XDG_CACHE_HOME", "XDG_STATE_HOME", "XDG_RUNTIME_DIR", "LD_LIBRARY_PATH", "LD_PRELOAD",
                    "SESSION_MANAGER"], env=activation, check=True, timeout=10)
    processes = []
    def interrupted(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, interrupted)
    signal.signal(signal.SIGINT, interrupted)
    state_file = TRIAL / "session.json"
    with (TRIAL / "session.log").open("w") as log:
        try:
            daemon = subprocess.Popen([
                str(ARTIFACTS / "sysroot/usr/bin/fcitx5"), "-D", "--disable=all",
                "--enable=keyboard,dbus,dbusfrontend,rime,xcb,classicui",
                *(["--verbose", "rime=5"] if os.environ.get("QIWO_TRIAL_AUTOTEST") else []),
            ], env=env, stdout=log, stderr=subprocess.STDOUT)
            processes.append(daemon)
            subprocess.run(["gdbus", "wait", "--session", "--timeout", "15", "org.fcitx.Fcitx5"], env=env, check=True)
            bus_call(env, "GetConfig", "fcitx://config/addon/rime")
            client_args = [sys.executable, str(PROTOTYPE / "scripts/trial_window.py")]
            if "--english" in sys.argv:
                client_args.append("--english")
            # A new group allows reliable cleanup of child test windows as well.
            client = subprocess.Popen(client_args, env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
            processes.append(client)
            state_file.write_text(json.dumps({"supervisor": os.getpid(), "fcitx5": daemon.pid, "window": client.pid,
                                             **({"bus": address} if env.get("QIWO_TRIAL_AUTOTEST") else {})}))
            while client.poll() is None:
                if daemon.poll() is not None:
                    raise RuntimeError("测试输入法已退出，请查看试用日志。")
                time.sleep(0.2)
            if client.returncode:
                raise RuntimeError("试用窗口启动失败，请查看试用日志。")
        finally:
            # Stop all windows belonging to this trial, even if the main window crashed.
            if len(processes) > 1:
                try:
                    os.killpg(processes[1].pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
                processes[1].wait(timeout=5)
            if processes and processes[0].poll() is None:
                try:
                    bus_call(env, "Exit")
                    processes[0].wait(timeout=15)
                except (subprocess.SubprocessError, OSError):
                    processes[0].terminate()
                    try:
                        processes[0].wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        processes[0].kill()
                        processes[0].wait()
            state_file.unlink(missing_ok=True)


def show_error(message):
    print(message, file=sys.stderr)
    if os.environ.get("QIWO_TRIAL_AUTOTEST"):
        return
    try:
        import gi
        gi.require_version("Gtk", "3.0")
        from gi.repository import Gtk
        dialog = Gtk.MessageDialog(message_type=Gtk.MessageType.ERROR, buttons=Gtk.ButtonsType.CLOSE,
                                   text="齐我试用未启动")
        dialog.format_secondary_text(message + f"\n\n日志：{TRIAL / 'session.log'}")
        dialog.run()
        dialog.destroy()
    except Exception:
        pass


def main():
    if "--inside-private-bus" in sys.argv:
        session()
        return 0
    TRIAL.mkdir(parents=True, exist_ok=True)
    def interrupted(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, interrupted)
    signal.signal(signal.SIGINT, interrupted)
    with (TRIAL / "trial.lock").open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("试用窗口已经打开，请切回现有窗口。")
        if not os.environ.get("DISPLAY"):
            raise RuntimeError("此入口用于 X11 试用，需要从图形桌面打开。")
        if fcitx_selection_owner():
            raise RuntimeError("当前桌面已经运行 fcitx，试用不会替换它。请先结束其他 fcitx 试用。")
        env = dict(os.environ, QIWO_TRIAL_WRAPPER="1",
                   QIWO_TRIAL_PARENT_BUS=os.environ.get("DBUS_SESSION_BUS_ADDRESS", ""))
        command = ["dbus-run-session", "--", sys.executable, __file__, "--inside-private-bus"]
        if "--english" in sys.argv:
            command.append("--english")
        runner = subprocess.Popen(command, env=env, start_new_session=True)
        try:
            return runner.wait()
        finally:
            if runner.poll() is None:
                os.killpg(runner.pid, signal.SIGTERM)
                runner.wait(timeout=20)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        raise SystemExit(130)
    except Exception as error:
        show_error(str(error))
        raise SystemExit(1)
