#!/usr/bin/env python3
"""Build the Qiwo extension separately from the unchanged desktop prototype."""
import json
import fcntl
from contextlib import ExitStack
import hashlib
import os
from pathlib import Path
import subprocess
import shutil
import sys

ADDON = Path(__file__).resolve().parent
WORKSPACE = ADDON.parents[1]
WITH_COMPANION = "--with-companion" in sys.argv
WITH_SYNC = "--with-sync" in sys.argv or WITH_COMPANION
SYSTEM_INSTALL = "--system" in sys.argv
if SYSTEM_INSTALL and not WITH_COMPANION:
    raise ValueError("The system build requires --with-companion")
OUTPUT = Path(os.environ.get("QIWO_FCITX5_ARTIFACTS", WORKSPACE / "local-artifacts" /
    ("qiwo-fcitx5-system" if SYSTEM_INSTALL else "qiwo-fcitx5-companion" if WITH_COMPANION else "qiwo-fcitx5-sync" if WITH_SYNC else "qiwo-fcitx5-addon"))).resolve()
if not OUTPUT.is_relative_to(WORKSPACE / "local-artifacts"):
    raise ValueError("Addon build output must be inside the workspace local-artifacts directory")
BASE = WORKSPACE / "local-artifacts/qiwo-fcitx5-prototype"
os.environ["QIWO_FCITX5_ARTIFACTS"] = str(OUTPUT)
sys.path.insert(0, str(ADDON.parent / "prototype/scripts"))
from prepare import archive, main as prepare


def build():
    for profile in ("trial", "trial-autotest"):
        if (OUTPUT / profile / "session.json").exists():
            raise RuntimeError("Close the addon trial before rebuilding its loaded libraries")
    prepare()
    if SYSTEM_INSTALL:
        shutil.copytree(OUTPUT / "install/share/qiwo-fcitx5/rime-data",
                        OUTPUT / "install/usr/share/qiwo-fcitx5/rime-data", dirs_exist_ok=True)
    sdk = BASE / "sysroot"
    if not sdk.is_dir():
        raise RuntimeError("Run prototype/scripts/build.py first to prepare the pinned SDK")
    # Reuse the already relocated SDK read-only, never re-extract it while a
    # desktop trial might have its libraries mapped.
    if not (OUTPUT / "sysroot").exists():
        (OUTPUT / "sysroot").symlink_to(sdk, target_is_directory=True)
    core = OUTPUT / "format-core"
    pins = json.loads((ADDON.parent / "sources.lock.json").read_text())["repositories"]
    revision = next(item["commit"] for item in pins if item["path"] == "qiwo-input-format-core")
    archive(WORKSPACE / "qiwo-input-format-core", revision, core)
    env = dict(os.environ, RUSTUP_TOOLCHAIN="stable", CARGO_TARGET_DIR=str(OUTPUT / "cargo"),
               PATH=f"{sdk}/usr/bin:" + os.environ["PATH"],
               LD_LIBRARY_PATH=f"{sdk}/usr/lib/x86_64-linux-gnu")
    for command in ("test", "build"):
        subprocess.run(["cargo", command, "--offline", "--locked", "--release", "-p", "qiwo-input-format"],
                       cwd=core, env=env, check=True)
    subprocess.run(["patch", "--batch", "--fuzz=0", "-p1", "-i", str(ADDON / "spacing.patch")],
                   cwd=OUTPUT / "upstream", check=True)
    sync_info = None
    if WITH_SYNC:
        sync_core = WORKSPACE / "qiwo-sync-core"
        if os.environ.get("QIWO_RELEASE_BUILD") == "1":
            sys.path.insert(0, str(ADDON.parent / "tools"))
            from sources import verify
            verify(ADDON.parent)
        subprocess.run(["cargo", "build", "--offline", "--locked", "--release", "-p", "qiwo-rime-sync"],
                       cwd=sync_core, env=env, check=True)
        helper = OUTPUT / ("install/usr/lib/qiwo-fcitx5/qiwo-rime-sync" if SYSTEM_INSTALL else "install/libexec/qiwo-rime-sync")
        helper.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(OUTPUT / "cargo/release/qiwo-rime-sync", helper)
        subprocess.run(["patch", "--batch", "--fuzz=0", "-p1", "-i", str(ADDON / "sync.patch")],
                       cwd=OUTPUT / "upstream", check=True)
        if WITH_COMPANION:
            subprocess.run(["patch", "--batch", "--fuzz=0", "-p1", "-i", str(ADDON / "companion.patch")],
                           cwd=OUTPUT / "upstream", check=True)
            subprocess.run(["patch", "--batch", "--fuzz=0", "-p1", "-i", str(ADDON / "managed.patch")],
                           cwd=OUTPUT / "upstream", check=True)
            subprocess.run(["patch", "--batch", "--fuzz=0", "-p1", "-i", str(ADDON / "companion-menu.patch")],
                           cwd=OUTPUT / "upstream", check=True)
            subprocess.run(["patch", "--batch", "--fuzz=0", "-p1", "-i", str(ADDON / "update.patch")],
                           cwd=OUTPUT / "upstream", check=True)
            subprocess.run(["patch", "--batch", "--fuzz=0", "-p1", "-i", str(ADDON / "cleanup-control.patch")],
                           cwd=OUTPUT / "upstream", check=True)
            subprocess.run(["patch", "--batch", "--fuzz=0", "-p1", "-i", str(ADDON / "safe-sync.patch")],
                           cwd=OUTPUT / "upstream", check=True)
        digest = hashlib.sha256()
        for file in sorted(sync_core.rglob("*")):
            if file.is_file() and "target" not in file.parts and ".git" not in file.parts and (file.suffix in (".rs", ".h") or file.name in ("Cargo.toml", "Cargo.lock")):
                digest.update(str(file.relative_to(sync_core)).encode())
                digest.update(file.read_bytes())
        sync_info = {"source_sha256": digest.hexdigest(), "base_commit": subprocess.check_output(
            ["git", "-C", str(sync_core), "rev-parse", "HEAD"], text=True).strip()}
    build_type = "Release" if SYSTEM_INSTALL or os.environ.get("QIWO_RELEASE_BUILD") == "1" else "Debug"
    options = [f"-DCMAKE_PREFIX_PATH={sdk}/usr", f"-DCMAKE_BUILD_TYPE={build_type}",
               f"-DQIWO_ADDON_SOURCE={ADDON}/src",
               f"-DQIWO_FORMAT_INCLUDE={core}/qiwo-input-format/include",
               f"-DQIWO_FORMAT_LIBRARY={OUTPUT}/cargo/release/libqiwo_input_format.a"]
    if WITH_SYNC:
        options.append("-DQIWO_SYNC_PROGRAM=" + ("/usr/lib/qiwo-fcitx5/qiwo-rime-sync" if SYSTEM_INSTALL else str(helper)))
        native_include = OUTPUT / "upstream/src/qiwo-generated"
        native_include.mkdir(exist_ok=True)
        shutil.copy2(sync_core / "native/rime_sync.h", native_include / "qiwo-rime-sync-native.h")
    if WITH_COMPANION:
        options.append("-DQIWO_COMPANION_PROGRAM=" +
                       ("/usr/bin/qiwo-fcitx5-assistant" if SYSTEM_INSTALL else str(ADDON / "companion-launch.py")))
    prefix = "/usr" if SYSTEM_INSTALL else str(OUTPUT / "install")
    libdir = "lib/x86_64-linux-gnu" if SYSTEM_INSTALL else "lib"
    if SYSTEM_INSTALL:
        options.append("-DCMAKE_SKIP_RPATH=ON")
    subprocess.run(["cmake", "-S", str(OUTPUT / "upstream"), "-B", str(OUTPUT / "build"),
                    f"-DCMAKE_INSTALL_PREFIX={prefix}", f"-DCMAKE_INSTALL_LIBDIR={libdir}",
                    f"-DRIME_DATA_DIR={prefix}/share/qiwo-fcitx5/rime-data", *options], env=env, check=True)
    subprocess.run(["cmake", "--build", str(OUTPUT / "build"), "-j4"], env=env, check=True)
    install_env = dict(env, DESTDIR=str(OUTPUT / "install")) if SYSTEM_INSTALL else env
    subprocess.run(["cmake", "--install", str(OUTPUT / "build")], env=install_env, check=True)
    subprocess.run(["cmake", "-S", str(ADDON / "tests"), "-B", str(OUTPUT / "test-build"), *options], env=env, check=True)
    subprocess.run(["cmake", "--build", str(OUTPUT / "test-build"), "-j4"], env=env, check=True)
    (OUTPUT / "build-info.json").write_text(json.dumps({
        "format_core": revision,
        "system_install": SYSTEM_INSTALL,
        "sync_core": sync_info,
        "rustc": subprocess.check_output(["rustc", "--version"], env=env, text=True).strip(),
        "upstream": json.loads((ADDON.parent / "prototype/baseline.json").read_text())["fcitx5_rime"],
    }, indent=2) + "\n")


def main():
    # A dedicated Wayland session may use this engine from a different profile.
    # Hold its lock for the entire build to prevent overwriting mapped binaries.
    session = WORKSPACE / "local-artifacts/qiwo-wayland-session"
    with ExitStack() as stack:
        manifest = session / "manifest.json"
        if manifest.exists() and Path(json.loads(manifest.read_text())["engine"]) == OUTPUT:
            lock = stack.enter_context((session / "session.lock").open("a"))
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise RuntimeError("Close the dedicated Wayland session before rebuilding its loaded engine") from None
        build()


if __name__ == "__main__":
    main()
