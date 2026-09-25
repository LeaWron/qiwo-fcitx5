#!/usr/bin/env python3
"""Build the unchanged upstream addon using locally extracted Ubuntu packages."""
import hashlib
import json
import os
from pathlib import Path
import subprocess

from prepare import ARTIFACTS, PROTOTYPE, main as prepare
from dependencies import packages as dependency_packages


def main():
    prepare()
    root = ARTIFACTS / "sysroot"
    packages = []
    for package in dependency_packages():
        subprocess.run(["dpkg-deb", "-x", str(package), str(root)], check=True)
        packages.append({"file": package.name, "sha256": hashlib.sha256(package.read_bytes()).hexdigest()})
    (ARTIFACTS / "packages.json").write_text(json.dumps(packages, indent=2) + "\n")
    libdir = root / "usr/lib/x86_64-linux-gnu"
    config = libdir / "cmake/Fcitx5Utils/Fcitx5UtilsConfig.cmake"
    # Debian exports one absolute CMake include path. Relocate only the extracted
    # SDK; upstream source and system /usr stay unchanged.
    text = config.read_text().replace(
        'set(FCITX_INSTALL_CMAKECONFIG_DIR "/usr/lib/x86_64-linux-gnu/cmake")',
        f'set(FCITX_INSTALL_CMAKECONFIG_DIR "{libdir}/cmake")')
    config.write_text(text)
    for config in (libdir / "cmake").glob("Fcitx5*/*.cmake"):
        config.write_text(config.read_text().replace(
            "/usr/include/Fcitx5", f"{root}/usr/include/Fcitx5"))
    env = dict(os.environ, PATH=f"{root}/usr/bin:" + os.environ["PATH"],
               LD_LIBRARY_PATH=str(libdir))
    prefix = ARTIFACTS / "install"
    subprocess.run([
        "cmake", "-S", str(ARTIFACTS / "upstream"), "-B", str(ARTIFACTS / "build"),
        "-DCMAKE_BUILD_TYPE=Debug", f"-DCMAKE_PREFIX_PATH={root}/usr",
        f"-DCMAKE_INSTALL_PREFIX={prefix}", "-DCMAKE_INSTALL_LIBDIR=lib",
        f"-DRIME_DATA_DIR={prefix}/share/qiwo-fcitx5/rime-data",
    ], env=env, check=True)
    subprocess.run(["cmake", "--build", str(ARTIFACTS / "build"), "-j", "4"], env=env, check=True)
    subprocess.run(["cmake", "--install", str(ARTIFACTS / "build")], env=env, check=True)
    subprocess.run([
        "cmake", "-S", str(PROTOTYPE / "tests"), "-B", str(ARTIFACTS / "test-build"),
        f"-DCMAKE_PREFIX_PATH={root}/usr", "-DCMAKE_BUILD_TYPE=Debug",
    ], env=env, check=True)
    subprocess.run(["cmake", "--build", str(ARTIFACTS / "test-build"), "-j", "4"], env=env, check=True)


if __name__ == "__main__":
    main()
