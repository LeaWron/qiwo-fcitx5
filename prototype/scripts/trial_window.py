#!/usr/bin/env python3
"""An ordinary GTK text widget connected to the trial's private input method."""
import json
import os
from pathlib import Path
import subprocess
import sys

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk


def main():
    english = "--english" in sys.argv
    GLib.set_prgname("qiwo-trial-terminal" if english else "qiwo-trial-editor")
    GLib.set_application_name("齐我输入法试用")
    window = Gtk.Window(title="齐我输入法 · 默认英文测试" if english else "齐我输入法 · 隔离试用")
    window.set_wmclass("qiwo-trial-terminal" if english else "qiwo-trial-editor", "QiwoTrial")
    window.set_default_size(760, 700)
    window.set_position(Gtk.WindowPosition.CENTER)
    window.connect("destroy", Gtk.main_quit)
    outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    outer.set_border_width(22)
    page = Gtk.ScrolledWindow()
    page.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    page.add(outer)
    window.add(page)

    title = Gtk.Label(xalign=0)
    title.set_markup('<span size="xx-large" weight="bold">' + ("默认英文测试" if english else "试试齐我 fcitx5") + '</span>')
    outer.pack_start(title, False, False, 0)
    description = Gtk.Label(xalign=0)
    description.set_line_wrap(True)
    description.set_text(
        "这个窗口默认英文。输入 nihao 应直接显示字母，再切回主窗口检查中文状态。"
        if english else
        "本窗口及从这里启动的测试应用使用 fcitx5，其他应用继续使用原输入法。\n关闭此窗口会一并结束测试应用，请先保存需要保留的内容。")
    outer.pack_start(description, False, False, 0)
    status = Gtk.Label(label="正在准备输入方案，请稍候…", xalign=0)
    outer.pack_start(status, False, False, 0)
    readiness = {"ready": False, "pending": False}
    def block_early_keys(_, event):
        if event.state & Gdk.ModifierType.CONTROL_MASK and event.keyval == Gdk.KEY_q:
            return False
        return not readiness["ready"]
    window.connect("key-press-event", block_early_keys)

    prompt = Gtk.Label(label="单行输入", xalign=0)
    outer.pack_start(prompt, False, False, 0)
    entry = Gtk.Entry()
    entry.set_placeholder_text("输入 nihao" if english else "输入 nihao，然后按空格，应该得到「你好」")
    entry.set_property("im-module", "fcitx")
    outer.pack_start(entry, False, False, 0)

    scroller = Gtk.ScrolledWindow()
    scroller.set_shadow_type(Gtk.ShadowType.IN)
    scroller.set_min_content_height(100)
    text = Gtk.TextView()
    text.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
    text.set_left_margin(12)
    text.set_right_margin(12)
    text.set_top_margin(12)
    text.set_bottom_margin(12)
    outer.pack_start(Gtk.Label(label="多行输入 · 可以试试混合中英文、标点和换行", xalign=0), False, False, 0)
    scroller.add(text)
    outer.pack_start(scroller, True, True, 0)

    hint = Gtk.Label(xalign=0)
    hint.set_line_wrap(True)
    hint.set_text("Shift 切换中英文；Ctrl+空格启用或关闭输入法；F4 打开方案选单。\n" + (
        "自动空格默认关闭，可在方案选单中开启“中英数字自动空格”；选择会保存在本机。同步尚未接入。"
        if os.environ.get("QIWO_TRIAL_HAS_SPACING") else
        "本轮主要检查输入、候选窗、缩放与应用状态；自动空格和同步尚未接入。"))
    outer.pack_start(hint, False, False, 0)
    buttons = Gtk.Box(spacing=10)
    children = []
    if not english:
        button = Gtk.Button(label="打开默认英文测试")
        def launch_english(_):
            children[:] = [p for p in children if p.poll() is None]
            if not any(getattr(p, "qiwo_english", False) for p in children):
                child = subprocess.Popen([sys.executable, __file__, "--english"])
                child.qiwo_english = True
                children.append(child)
        button.connect("clicked", launch_english)
        buttons.pack_start(button, False, False, 0)
    clear = Gtk.Button(label="清空内容")
    def clear_text(_):
        entry.set_text("")
        text.get_buffer().set_text("")
        entry.grab_focus()
    clear.connect("clicked", clear_text)
    buttons.pack_start(clear, False, False, 0)
    close = Gtk.Button(label="关闭窗口" if english else "结束试用")
    close.connect("clicked", lambda _: window.destroy())
    accelerators = Gtk.AccelGroup()
    window.add_accel_group(accelerators)
    close.add_accelerator("clicked", accelerators, Gdk.KEY_q, Gdk.ModifierType.CONTROL_MASK, Gtk.AccelFlags.VISIBLE)
    buttons.pack_end(close, False, False, 0)
    outer.pack_start(buttons, False, False, 0)

    if os.environ.get("QIWO_TRIAL_HAS_SYNC"):
        hint.set_text("Shift 切换中英文；Ctrl+空格启停输入法；F4 打开方案选单。\n自动空格默认关闭，可在方案选单中开启。配置 WebDAV 后点击下方按钮同步。")
        sync_status = Gtk.Label(label="WebDAV 同步：未开始", xalign=0)
        sync_status.set_line_wrap(True)
        outer.pack_start(sync_status, False, False, 0)
        sync_buttons = Gtk.Box(spacing=10)
        sync_button = Gtk.Button(label="立即同步")
        cancel_sync = Gtk.Button(label="取消同步")
        sync_buttons.pack_start(sync_button, False, False, 0)
        sync_buttons.pack_start(cancel_sync, False, False, 0)
        if os.environ.get("QIWO_TRIAL_COMPANION"):
            companion_button = Gtk.Button(label="齐我助手")
            def launch_companion(_):
                if any(child.poll() is None and getattr(child, "qiwo_companion", False) for child in children):
                    return
                child = subprocess.Popen([sys.executable, os.environ["QIWO_TRIAL_COMPANION"]])
                child.qiwo_companion = True
                children.append(child)
            companion_button.connect("clicked", launch_companion)
            sync_buttons.pack_start(companion_button, False, False, 0)
        outer.pack_start(sync_buttons, False, False, 0)
        sync_poll = {"pending": False}
        labels = {"idle": "未开始", "checking": "检查配置", "exporting": "导出词典", "network": "正在与 WebDAV 同步（可以继续输入）",
                  "waiting-for-idle": "请完成当前组词，随后合并词典", "merging": "合并词典", "deploying": "重新部署", "changing-device-id": "修改设备 ID 并重新加载输入法",
                  "succeeded": "同步完成", "failed": "同步失败，请检查配置或网络后重试", "cancelling": "正在取消", "cancelled": "已取消"}
        request_labels = {"started": "开始同步", "busy": "已有同步正在进行", "composing": "请先完成当前组词",
                          "rime-busy": "输入方案正在维护，请稍后重试", "not-configured": "尚未配置 WebDAV，请先运行同步配置工具",
                          "unsupported-sync-directory": "当前自定义同步目录不受支持", "helper-unavailable": "找不到同步组件"}
        def request_sync(_, method):
            def reply(connection, result):
                try:
                    value = connection.call_finish(result).unpack()[0]
                    if method == "StartWebDavSync":
                        sync_status.set_text("WebDAV 同步：" + request_labels.get(value, str(value)))
                except GLib.Error:
                    sync_status.set_text("无法联系同步组件")
            bus.call("org.fcitx.Fcitx5", "/rime", "org.fcitx.Fcitx.Rime1", method,
                     None, None, Gio.DBusCallFlags.NONE, 2000, None, reply)
        sync_button.connect("clicked", request_sync, "StartWebDavSync")
        cancel_sync.connect("clicked", request_sync, "CancelWebDavSync")
        def poll_sync():
            if sync_poll["pending"]: return True
            sync_poll["pending"] = True
            def reply(connection, result):
                sync_poll["pending"] = False
                try:
                    value = connection.call_finish(result).unpack()[0]
                    if value not in ("idle", "failed"):
                        sync_status.set_text("WebDAV 同步：" + labels.get(value, value))
                    elif value == "failed" and not sync_status.get_text().endswith("请先运行同步配置工具"):
                        sync_status.set_text(labels[value])
                    running = value in ("checking", "exporting", "network", "waiting-for-idle", "merging", "deploying", "cancelling", "changing-device-id")
                    sync_button.set_sensitive(not running)
                    cancel_sync.set_sensitive(running and value != "changing-device-id")
                except GLib.Error:
                    pass
            bus.call("org.fcitx.Fcitx5", "/rime", "org.fcitx.Fcitx.Rime1", "GetWebDavSyncStatus",
                     None, None, Gio.DBusCallFlags.NONE, 1000, None, reply)
            return True
        GLib.timeout_add(500, poll_sync)

    if not english and os.environ.get("QIWO_TRIAL_COMPANION"):
        from trial_apps import LABELS, launch, unavailable
        app_buttons = Gtk.Box(spacing=10)
        app_status = Gtk.Label(label="实际应用测试 · 使用独立配置，关闭主窗口时一并退出", xalign=0)
        app_status.set_line_wrap(True)
        def launch_app(_, name):
            if not readiness["ready"]:
                app_status.set_text("输入方案尚未就绪，请稍候")
                return
            children[:] = [p for p in children if p.poll() is None]
            if any(getattr(p, "qiwo_app", None) == name for p in children):
                app_status.set_text(LABELS[name] + " 已启动，请切换到测试窗口")
                return
            try:
                child = launch(name)
                children.append(child)
                app_status.set_text("已启动 " + LABELS[name] + (
                    " · 当前 X11 通道暂不支持跨次输入的自动空格；仅输入测试文字，不登录账号"
                    if name == "element" else " · 当前 GTK 通道只处理本次提交内部的自动空格" if name == "firefox" else ""))
                def check_start():
                    if child.poll() is not None and child.returncode:
                        app_status.set_text(LABELS[name] + " 启动失败，请查看试用目录 apps/ 下的 launch.log")
                    return False
                GLib.timeout_add(3000, check_start)
            except (OSError, RuntimeError) as error:
                app_status.set_text(str(error))
        for name, label in LABELS.items():
            button = Gtk.Button(label=label)
            reason = unavailable(name)
            button.set_sensitive(not reason)
            button.set_tooltip_text(reason or "启动独立测试实例")
            button.connect("clicked", launch_app, name)
            app_buttons.pack_start(button, False, False, 0)
        outer.pack_start(app_status, False, False, 0)
        outer.pack_start(app_buttons, False, False, 0)

    css = Gtk.CssProvider()
    css.load_from_data(b"window { background: #f5f6f8; color: #202633; } entry, textview { font-size: 18px; } button { padding: 8px 12px; }")
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    window.show_all()
    entry.grab_focus()
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    started = GLib.get_monotonic_time()
    def ready_reply(connection, result):
        readiness["pending"] = False
        try:
            schema = connection.call_finish(result).unpack()[0]
            if schema and schema != ".default":
                readiness["ready"] = True
                status.set_text("已就绪 · 默认英文" if english else "已就绪 · 可以开始输入中文")
        except GLib.Error:
            pass
    def check_ready():
        if readiness["ready"]:
            return False
        if GLib.get_monotonic_time() - started > 90000000:
            status.set_text("输入方案准备超时，请关闭窗口后重新打开。")
            return False
        if not readiness["pending"]:
            readiness["pending"] = True
            bus.call("org.fcitx.Fcitx5", "/rime", "org.fcitx.Fcitx.Rime1", "GetCurrentSchema",
                     None, GLib.VariantType.new("(s)"), Gio.DBusCallFlags.NONE, 1000, None, ready_reply)
        return True
    GLib.timeout_add(250, check_ready)
    # Enabled only by the Xvfb integration test, never by the desktop launcher.
    if os.environ.get("QIWO_TRIAL_AUTOTEST"):
        destination = Path(os.environ["QIWO_TRIAL_AUTOTEST"])
        def record():
            destination.write_text(json.dumps({"text": entry.get_text(), "im_module": entry.get_property("im-module"), "ready": readiness["ready"]}, ensure_ascii=False))
            return True
        GLib.timeout_add(100, record)
    try:
        Gtk.main()
    finally:
        for child in children:
            if child.poll() is None:
                child.terminate()
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
