#!/usr/bin/env python3
"""Build the pinned X11 Qt6 cursor refresh fix for trial apps only."""
import argparse
import concurrent.futures
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tarfile
import urllib.request

ADDON = Path(__file__).resolve().parent
WORKSPACE = ADDON.parents[1]
OUTPUT = WORKSPACE / "local-artifacts/qiwo-fcitx5-apps"
SOURCE_SHA = "74b2c43ca865ec9ede257bcd3bdadafc20f571900cb2440a4488335e4d4e91cc"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true")
    args = parser.parse_args()
    version = subprocess.check_output(["dpkg-query", "-W", "-f=${Version}", "libqt6core6t64"], text=True)
    if version != "6.10.2+dfsg-7": raise RuntimeError("This Qt module requires host Qt 6.10.2+dfsg-7")
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with (OUTPUT / "qt-build.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        root = OUTPUT / "qt-build-sdk"
        debs = OUTPUT / "debs"; debs.mkdir(exist_ok=True)
        for entry in json.loads((ADDON / "qt-x11-dependencies.lock.json").read_text()):
            path = debs / (entry["package"] + "_" + entry["version"] + "_amd64.deb")
            if not path.exists() and args.download:
                subprocess.run(["apt-get", "download", entry["package"] + "=" + entry["version"]], cwd=debs, check=True)
            if not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest() != entry["sha256"]:
                raise RuntimeError(f"Missing/mismatched package {path}; use --download for missing files")
            subprocess.run(["dpkg-deb", "-x", str(path), str(root)], check=True)
        sources = OUTPUT / "qt-source"; sources.mkdir(exist_ok=True)
        archive = sources / "fcitx5-qt-5.1.13.tar.gz"
        if not archive.exists() and args.download:
            archive.write_bytes(urllib.request.urlopen("https://codeload.github.com/fcitx/fcitx5-qt/tar.gz/refs/tags/5.1.13", timeout=60).read())
        if not archive.exists() or hashlib.sha256(archive.read_bytes()).hexdigest() != SOURCE_SHA:
            raise RuntimeError("Missing/mismatched source archive; use --download for missing files")
        with tarfile.open(archive) as source: source.extractall(sources, filter="data")
        source = sources / "fcitx5-qt-5.1.13"
        subprocess.run(["patch", "--batch", "--fuzz=0", "-p1", "-i", str(ADDON / "qt-x11-cursor.patch")], cwd=source, check=True)
        build = OUTPUT / "qt-x11"; build.mkdir(exist_ok=True)
        qt = root / "usr/include/x86_64-linux-gnu/qt6"
        includes = [source / "common", source / "qt6/platforminputcontext", build, qt,
                    root / "usr/include/Fcitx5Qt6/Fcitx5Qt6DBusAddons"]
        for module in ("QtCore", "QtGui", "QtWidgets", "QtDBus"):
            includes += [qt / module, qt / module / "6.10.2", qt / module / "6.10.2" / module]
        flags = ["-I" + str(p) for p in includes] + ["-DENABLE_X11", '-DFCITX5_QT_VERSION="5.1.13"',
            '-DFCITX_PLUGIN_DATA_FILE_PATH=' + json.dumps(str(build / "fcitx5.json"))]
        (build / "fcitx5.json").write_text('{"Keys":["fcitx","fcitx5"]}\n')
        cpp = sorted((source / "qt6/platforminputcontext").glob("*.cpp"))
        for header in (source / "qt6/platforminputcontext").glob("*.h"):
            if "Q_OBJECT" in header.read_text():
                generated = build / ("moc_" + header.stem + ".cpp")
                subprocess.run([str(root / "usr/lib/qt6/libexec/moc"), *flags, str(header), "-o", str(generated)], check=True)
                cpp.append(generated)
        def compile_one(path):
            obj = build / (path.stem + ".o")
            subprocess.run(["g++", "-std=c++20", "-fPIC", "-O2", *flags, "-c", str(path), "-o", str(obj)], check=True)
            return str(obj)
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            objects = list(pool.map(compile_one, cpp))
        plugin = build / "plugins/platforminputcontexts/libfcitx5platforminputcontextplugin.so"
        plugin.parent.mkdir(parents=True, exist_ok=True)
        pending = plugin.with_suffix(".pending.so")
        subprocess.run(["g++", "-shared", *objects, "-o", str(pending), "-Wl,--no-undefined",
            "-L" + str(OUTPUT / "lib"), "-l:libFcitx5Qt6DBusAddons.so.1", "-l:libQt6Widgets.so.6",
            "-l:libQt6Gui.so.6", "-l:libQt6DBus.so.6", "-l:libQt6Core.so.6", "-l:libxkbcommon.so.0", "-l:libxcb.so.1"], check=True)
        os.replace(pending, plugin)  # Preserve the inode mapped by existing trial apps.
        (build / "build-info.json").write_text(json.dumps({"qt_package": version, "source_sha256": SOURCE_SHA,
            "patch_sha256": hashlib.sha256((ADDON / "qt-x11-cursor.patch").read_bytes()).hexdigest(),
            "plugin_sha256": hashlib.sha256(plugin.read_bytes()).hexdigest()}, indent=2) + "\n")
        print(f"Built X11 Qt module: {plugin}; no system module replaced")


if __name__ == "__main__":
    main()
