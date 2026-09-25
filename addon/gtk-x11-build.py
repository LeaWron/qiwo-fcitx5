#!/usr/bin/env python3
"""Build the pinned GTK3 X11 position refresh fix without system installation."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import urllib.request

ADDON = Path(__file__).resolve().parent
WORKSPACE = ADDON.parents[1]
OUTPUT = WORKSPACE / "local-artifacts/qiwo-fcitx5-apps"
SOURCE_SHA = "56ecc894ba485184459906ac340bef4212d7484de78c8608d8366b48c5bb6bf6"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true")
    args = parser.parse_args()
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with (OUTPUT / "gtk-build.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        sources = OUTPUT / "gtk-source"
        sources.mkdir(exist_ok=True)
        archive = sources / "fcitx5-gtk-5.1.6.tar.gz"
        if not archive.exists() and args.download:
            archive.write_bytes(urllib.request.urlopen(
                "https://codeload.github.com/fcitx/fcitx5-gtk/tar.gz/refs/tags/5.1.6", timeout=60).read())
        if not archive.exists() or hashlib.sha256(archive.read_bytes()).hexdigest() != SOURCE_SHA:
            raise RuntimeError("Missing/mismatched source archive; use --download for missing files")
        with tarfile.open(archive) as source:
            source.extractall(sources, filter="data")
        source = sources / "fcitx5-gtk-5.1.6"
        subprocess.run(["patch", "--batch", "--fuzz=0", "-p1", "-i", str(ADDON / "gtk-x11-cursor.patch")],
                       cwd=source, check=True)
        output = OUTPUT / "gtk-x11"
        build = output / "build"
        ecm = WORKSPACE / "local-artifacts/qiwo-fcitx5-prototype/sysroot/usr/share/ECM/cmake"
        subprocess.run(["cmake", "-S", str(source), "-B", str(build), "-DECM_DIR=" + str(ecm),
                        "-DENABLE_GTK2_IM_MODULE=OFF", "-DENABLE_GTK4_IM_MODULE=OFF", "-DENABLE_GIR=OFF",
                        "-DBUILD_ONLY_PLUGIN=ON", "-DCMAKE_BUILD_TYPE=Release", "-DCMAKE_SKIP_RPATH=ON"], check=True)
        subprocess.run(["cmake", "--build", str(build), "--target", "im-fcitx5-gtk3", "-j4"], check=True)
        plugin = output / "im-fcitx5.so"
        pending = output / "im-fcitx5.pending.so"
        shutil.copy2(build / "gtk3/im-fcitx5.so", pending)
        os.replace(pending, plugin)
        (output / "build-info.json").write_text(json.dumps({
            "source_sha256": SOURCE_SHA,
            "gtk_version": subprocess.check_output(["pkg-config", "--modversion", "gtk+-3.0"], text=True).strip(),
            "patch_sha256": hashlib.sha256((ADDON / "gtk-x11-cursor.patch").read_bytes()).hexdigest(),
            "plugin_sha256": hashlib.sha256(plugin.read_bytes()).hexdigest()}, indent=2) + "\n")
        print(f"Built GTK3 module: {plugin}; no system module replaced")


if __name__ == "__main__":
    main()
