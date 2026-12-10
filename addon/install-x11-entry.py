#!/usr/bin/env python3
"""Stage/install the current X11 trial, upgrading only our known old launcher."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ADDON = Path(__file__).resolve().parent
WORKSPACE = ADDON.parents[1]
OUTPUT = WORKSPACE / "local-artifacts/qiwo-fcitx5-companion"
sys.path.insert(0, str(ADDON.parent / "prototype/scripts"))
from install_trial_entry import entry_content as baseline_content, quote_exec
from gi.repository import GLib


def content():
    return (
        "[Desktop Entry]\nType=Application\nVersion=1.0\n"
        "Name=齐我输入法 · X11 试用\nComment=包含自动空格、齐我助手和同步；独立试用，不切换系统输入法\n"
        f"Exec=/usr/bin/python3 {quote_exec(ADDON / 'trial.py')} --with-companion\n"
        f"Icon={WORKSPACE / 'qiwo-ibus/icons/qiwo.png'}\n"
        "Terminal=false\nStartupNotify=false\nCategories=Utility;\n"
    )


def install(targets, text):
    accepted = (baseline_content(), text)
    # Check every destination before changing any of them.
    for target in targets:
        if target.is_symlink() or (target.exists() and target.read_text() not in accepted):
            raise RuntimeError(f"已有不同内容的入口，未覆盖：{target}")
    for target in targets:
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w", dir=target.parent, delete=False, prefix=".qiwo-entry-") as file:
            pending = Path(file.name)
            file.write(text)
        try:
            pending.chmod(0o755)
            os.replace(pending, target)
        finally:
            pending.unlink(missing_ok=True)
        print(f"Installed: {target}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", action="store_true")
    args = parser.parse_args()
    for file in (OUTPUT / "install/lib/fcitx5/librime.so",
                 WORKSPACE / "local-artifacts/qiwo-companion-fcitx5/qiwo-companion",
                 OUTPUT / "sysroot/usr/lib/x86_64-linux-gnu/gtk-3.0/3.0.0/immodules/im-fcitx5.so"):
        if not file.is_file(): raise RuntimeError(f"缺少构建组件：{file}")
    staged = OUTPUT / "qiwo-fcitx5-trial.desktop"
    staged.write_text(content()); staged.chmod(0o755)
    subprocess.run(["desktop-file-validate", str(staged)], check=True)
    print(staged)
    if args.install:
        targets = [Path(GLib.get_user_data_dir()) / "applications/qiwo-fcitx5-trial.desktop"]
        desktop = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DESKTOP)
        if desktop: targets.append(Path(desktop) / "qiwo-fcitx5-trial.desktop")
        install(targets, content())


if __name__ == "__main__":
    main()
