#!/usr/bin/env python3
"""Prepare a local, pinned SDDM validation session; never switches the desktop."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

SOURCE = Path(__file__).resolve().parent
WORKSPACE = SOURCE.parents[2]
ROOT = WORKSPACE / "local-artifacts/qiwo-wayland-session"
ENGINE = WORKSPACE / "local-artifacts/qiwo-fcitx5-wayland"


def main():
    ROOT.mkdir(parents=True, exist_ok=True)
    with (ROOT / "session.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        packages = {name: subprocess.check_output(["dpkg-query", "-W", "-f=${Version}", name], text=True)
                    for name in ("kwin-wayland", "libkwin6", "libqt6core6t64")}
        expected = {"kwin-wayland": "4:6.6.6-0ubuntu0.1", "libkwin6": "4:6.6.6-0ubuntu0.1",
                    "libqt6core6t64": "6.10.2+dfsg-7"}
        if packages != expected:
            raise RuntimeError(f"Unsupported system versions: {packages}")
        for mode in ("trace", "normal"):
            evidence = ENGINE / f"wayland-autotest/v1-fixed-{mode}-result.json"
            result = json.loads(evidence.read_text())
            if not (result["passed"] and result["process_cleanup"] and result["stress_rounds"] >= 30):
                raise RuntimeError(f"Missing successful regression evidence: {evidence}")
        sdk = WORKSPACE / "local-artifacts/qiwo-wayland-diagnostics/sysroot"
        # The existing builder checks package checksums and the private KWin ABI.
        subprocess.run(["/usr/bin/python3", str(SOURCE.parent / "tests/wayland/build_kwin_probe.py")], check=True)
        qt = sdk / "usr/include/x86_64-linux-gnu/qt6"
        flags = ["-I" + str(p) for p in (sdk / "usr/include/kwin", qt, qt / "QtCore", qt / "QtGui", SOURCE, ROOT)]
        flags += ['-DQIWO_SESSION_CONFIG=' + json.dumps(str(ROOT / "profile/config"))]
        plugin = ROOT / "plugins/kwin/plugins/qiwo_session_v1.so"
        plugin.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([str(sdk / "usr/lib/qt6/libexec/moc"), *flags, str(SOURCE / "context.cpp"),
                        "-o", str(ROOT / "context.moc")], check=True)
        subprocess.run(["g++", "-std=c++20", "-shared", "-fPIC", *flags, str(SOURCE / "context.cpp"),
                        "-o", str(plugin), "-l:libkwin.so.6", "-l:libQt6Core.so.6", "-l:libQt6Gui.so.6"], check=True)
        shutil.copy2(SOURCE / "runtime.py", ROOT / "runtime.py")
        templates = ROOT / "templates"
        templates.mkdir(exist_ok=True)
        prototype = SOURCE.parents[1] / "prototype"
        for name in ("profile", "rime.conf", "classicui.conf", "fcitx5.custom.yaml"):
            shutil.copyfile(prototype / "config" / name, templates / name)
        shutil.copytree(prototype / "themes", templates / "themes", dirs_exist_ok=True)
        for name, command in (("session", "start"), ("input-method", "im"), ("launcher", "ui")):
            path = ROOT / name
            path.write_text("#!/usr/bin/python3\nimport os\nos.execv('/usr/bin/python3', " +
                repr(["/usr/bin/python3", str(ROOT / "runtime.py"), command]) + ")\n")
            path.chmod(0o755)
        desktop = ROOT / "qiwo-wayland-validation.desktop"
        desktop.write_text('[Desktop Entry]\nType=Application\nName=Qiwo Wayland validation\n'
            'Name[zh_CN]=Qiwo Wayland 验证\nComment=Dedicated input validation; exit to return to login\n'
            f'Exec="{ROOT / "session"}"\nTryExec={ROOT / "session"}\n')
        subprocess.run(["desktop-file-validate", str(desktop)], check=True)
        tracked = [plugin, ROOT / "runtime.py", ROOT / "session", ROOT / "input-method", ROOT / "launcher"]
        tracked.extend(p for p in templates.rglob("*") if p.is_file())
        # This is a workspace installation, not a relocatable binary release.
        # Pin the complete engine/SDK payload, including compiled absolute paths.
        for directory in (ENGINE / "install", ENGINE / "sysroot"):
            tracked.extend(p for p in directory.rglob("*") if p.is_file())
        manifest = {"owner_uid": os.getuid(), "packages": packages, "root": str(ROOT), "engine": str(ENGINE),
                    "files": {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in tracked}}
        (ROOT / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
        print(f"Prepared {ROOT}; no login entry installed and no session switched")


if __name__ == "__main__":
    main()
