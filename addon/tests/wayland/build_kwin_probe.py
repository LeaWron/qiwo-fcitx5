#!/usr/bin/env python3
"""Build a version-pinned diagnostic plugin; never installs system packages."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess

SOURCE = Path(__file__).resolve().parent
WORKSPACE = SOURCE.parents[3]
OUTPUT = WORKSPACE / "local-artifacts/qiwo-wayland-diagnostics"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true", help="Download missing pinned .deb files")
    args = parser.parse_args()
    # These headers contain private inline methods; require an exact ABI match.
    for package, version in (("libkwin6", "4:6.6.6-0ubuntu0.1"),
                             ("libqt6core6t64", "6.10.2+dfsg-7")):
        installed = subprocess.check_output(["dpkg-query", "-W", "-f=${Version}", package], text=True)
        if installed != version:
            raise RuntimeError(f"{package}: expected {version}, found {installed}; rebuild this probe for your KWin")
    profile = Path(os.environ.get("QIWO_FCITX5_ARTIFACTS",
        WORKSPACE / "local-artifacts/qiwo-fcitx5-companion")) / "wayland-autotest"
    profile.mkdir(parents=True, exist_ok=True)
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with (profile / "test.lock").open("a") as lock, (OUTPUT / "build.lock").open("a") as build_lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.flock(build_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        packages = OUTPUT / "packages"
        packages.mkdir(parents=True, exist_ok=True)
        root = OUTPUT / "sysroot"
        for entry in json.loads((SOURCE / "dependencies.lock.json").read_text()):
            path = packages / entry["file"]
            if not path.exists() and args.download:
                subprocess.run(["apt-get", "download", entry["package"] + "=" + entry["version"]],
                               cwd=packages, check=True)
            if not path.exists():
                raise RuntimeError(f"Missing {path}; use --download")
            if hashlib.sha256(path.read_bytes()).hexdigest() != entry["sha256"]:
                raise RuntimeError(f"Checksum mismatch: {path}")
            subprocess.run(["dpkg-deb", "-x", str(path), str(root)], check=True)
        qt = root / "usr/include/x86_64-linux-gnu/qt6"
        includes = [root / "usr/include/kwin", qt, qt / "QtCore", qt / "QtGui", SOURCE, OUTPUT]
        flags = ["-I" + str(path) for path in includes]
        plugin = OUTPUT / "plugins/kwin/plugins/qiwo_v1_context.so"
        plugin.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([str(root / "usr/lib/qt6/libexec/moc"), *flags,
                        str(SOURCE / "kwin_v1_context.cpp"), "-o", str(OUTPUT / "kwin_v1_context.moc")], check=True)
        subprocess.run(["g++", "-std=c++20", "-shared", "-fPIC", *flags,
                        str(SOURCE / "kwin_v1_context.cpp"), "-o", str(plugin),
                        "-l:libkwin.so.6", "-l:libQt6Core.so.6", "-l:libQt6Gui.so.6"], check=True)
        print(f"Built isolated diagnostic plugin: {plugin}")


if __name__ == "__main__":
    main()
