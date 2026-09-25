#!/usr/bin/env python3
"""Build Qt6/GTK3 X11 trial modules on Ubuntu 26.04 without system installation."""
import hashlib
from pathlib import Path
import subprocess
import sys

WORKSPACE = Path(__file__).resolve().parents[2]
OUTPUT = WORKSPACE / "local-artifacts/qiwo-fcitx5-apps"
PACKAGES = {
    "fcitx5-frontend-qt6": "ec3643154841e99c10abd88da91a7ca7f417aef3b77b433cd3710a58a18eb112",
    "libfcitx5-qt6-1": "75308fae2ea5b7878d5aac1cdeb2a14a18d76ddda4acd972b5eca0c3ba34c76a",
}


def main():
    debs = OUTPUT / "debs"
    debs.mkdir(parents=True, exist_ok=True)
    for name, checksum in PACKAGES.items():
        package = debs / f"{name}_5.1.13-1_amd64.deb"
        if not package.exists():
            subprocess.run(["apt-get", "download", f"{name}=5.1.13-1"], cwd=debs, check=True)
        if hashlib.sha256(package.read_bytes()).hexdigest() != checksum:
            raise RuntimeError(f"Package checksum mismatch: {package.name}")
        subprocess.run(["dpkg-deb", "-x", package, OUTPUT / "sysroot"], check=True)
    # Export only Fcitx libraries, not the SDK's GTK/GLib/Qt to host applications.
    lib = OUTPUT / "lib"
    lib.mkdir(exist_ok=True)
    roots = [OUTPUT / "sysroot/usr/lib/x86_64-linux-gnu",
             WORKSPACE / "local-artifacts/qiwo-fcitx5-prototype/sysroot/usr/lib/x86_64-linux-gnu"]
    for root in roots:
        for pattern in ("libFcitx5Qt6DBusAddons.so*", "libFcitx5Utils.so*", "libFcitx5GClient.so*"):
            for source in root.glob(pattern):
                target = lib / source.name
                target.unlink(missing_ok=True)
                target.symlink_to(source.resolve())
    subprocess.run([sys.executable, str(Path(__file__).with_name("qt-x11-build.py")), "--download"], check=True)
    subprocess.run([sys.executable, str(Path(__file__).with_name("gtk-x11-build.py")), "--download"], check=True)
    print(f"X11 Qt6/GTK3 trial modules ready: {OUTPUT}; no system packages installed")


if __name__ == "__main__":
    main()
