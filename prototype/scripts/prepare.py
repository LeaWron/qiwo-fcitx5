#!/usr/bin/env python3
"""Stage pinned upstream/data in the workspace, never in the user's IM directories."""
import json
import os
from pathlib import Path
import shutil
import subprocess

PROTOTYPE = Path(__file__).resolve().parents[1]
WORKSPACE = PROTOTYPE.parents[1]
ARTIFACTS = Path(os.environ.get("QIWO_FCITX5_ARTIFACTS",
                              WORKSPACE / "local-artifacts/qiwo-fcitx5-prototype")).resolve()


def archive(repo, revision, target):
    target.mkdir(parents=True, exist_ok=True)
    process = subprocess.Popen(["git", "-C", str(repo), "archive", revision], stdout=subprocess.PIPE)
    try:
        subprocess.run(["tar", "-x", "-C", str(target)], stdin=process.stdout, check=True)
    finally:
        process.stdout.close()
    if process.wait():
        raise RuntimeError(f"git archive failed: {repo}@{revision}")


def main():
    lock = json.loads((PROTOTYPE / "baseline.json").read_text())
    upstream = WORKSPACE / "fcitx5-rime"
    if not upstream.exists():
        upstream = WORKSPACE / "qiwo-android/plugin/rime/src/main/cpp/fcitx5-rime"
    archive(upstream,
            lock["fcitx5_rime"]["commit"], ARTIFACTS / "upstream")
    shared = ARTIFACTS / "install/share/qiwo-fcitx5/rime-data"
    # Export the pinned revision separately so build-only tools never enter the package.
    source = ARTIFACTS / "rime-data-source"
    if source.exists():
        shutil.rmtree(source)
    archive(WORKSPACE / "qiwo-rime-data", lock["rime_data_commit"], source)
    subprocess.run([os.sys.executable, str(source / "tools/stage_distribution.py"),
                    str(source), str(shared)], check=True)
    shutil.copyfile(ARTIFACTS / "upstream/data/fcitx5.yaml", shared / "fcitx5.yaml")
    for dirname in ("config/fcitx5/conf", "data/fcitx5/rime", "cache", "runtime"):
        (ARTIFACTS / dirname).mkdir(parents=True, exist_ok=True)
    (ARTIFACTS / "runtime").chmod(0o700)
    # This helper is only for a disposable prototype profile; refuse to overwrite
    # changes made after its first preparation.
    for name in ("profile", "conf/rime.conf", "conf/classicui.conf"):
        target = ARTIFACTS / "config/fcitx5" / name
        if not target.exists():
            shutil.copyfile(PROTOTYPE / "config" / Path(name).name, target)
    target = ARTIFACTS / "data/fcitx5/rime/fcitx5.custom.yaml"
    if not target.exists():
        shutil.copyfile(PROTOTYPE / "config/fcitx5.custom.yaml", target)
    for theme in (PROTOTYPE / "themes").iterdir():
        if theme.is_dir():
            shutil.copytree(theme, ARTIFACTS / "data/fcitx5/themes" / theme.name, dirs_exist_ok=True)
    print(ARTIFACTS)


if __name__ == "__main__":
    main()
