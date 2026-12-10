#!/usr/bin/env python3
"""Generate a reviewable desktop launcher; --install adds only this user's entries."""
import os
from pathlib import Path
import subprocess
import sys

from gi.repository import GLib
from prepare import ARTIFACTS, PROTOTYPE, WORKSPACE


def quote_exec(path):
    return '"' + str(path).replace('\\', '\\\\').replace('"', '\\"').replace('`', '\\`').replace('$', '\\$').replace('%', '%%') + '"'


def entry_content():
    launcher = PROTOTYPE / "scripts/trial.py"
    icon = WORKSPACE / "qiwo-ibus/icons/qiwo.png"
    return (
        "[Desktop Entry]\nType=Application\nVersion=1.0\n"
        "Name=齐我 fcitx5 试用\nComment=独立输入测试窗口，关闭即结束，不切换系统输入法\n"
        f"Exec=/usr/bin/python3 {quote_exec(launcher)}\nIcon={icon}\n"
        "Terminal=false\nStartupNotify=false\nCategories=Utility;\n"
    )
def main():
    content = entry_content()
    staged = ARTIFACTS / "qiwo-fcitx5-trial.desktop"
    staged.write_text(content)
    staged.chmod(0o755)
    subprocess.run(["desktop-file-validate", str(staged)], check=True)
    print(staged)
    if "--install" not in sys.argv:
        return
    targets = [Path(GLib.get_user_data_dir()) / "applications/qiwo-fcitx5-trial.desktop"]
    desktop = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DESKTOP)
    if desktop:
        targets.append(Path(desktop) / "qiwo-fcitx5-trial.desktop")
    # Refuse to overwrite an unrelated existing launcher, including a symlink.
    for target in targets:
        if target.is_symlink() or (target.exists() and target.read_text() != content):
            raise RuntimeError(f"已有不同内容的入口，未覆盖：{target}")
    for target in targets:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)
        target.chmod(0o755)
        print(f"Installed: {target}")


if __name__ == "__main__":
    main()
