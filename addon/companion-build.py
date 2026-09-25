#!/usr/bin/env python3
"""Build only the assistant executable, without installing or packaging it."""
import os
import json
from pathlib import Path
import shutil
import subprocess
import sys

WORKSPACE = Path(__file__).resolve().parents[2]
repo = WORKSPACE / "qiwo-companion/src-tauri"
sdk = WORKSPACE / "local-artifacts/qiwo-companion-0.1.8-build/sysroot"
output = WORKSPACE / "local-artifacts/qiwo-companion-fcitx5"
env = dict(os.environ, CARGO_BUILD_JOBS="4")
if os.environ.get("QIWO_RELEASE_BUILD") == "1":
    sys.path.insert(0, str(WORKSPACE / "qiwo-fcitx5/tools"))
    from sources import verify
    verify(WORKSPACE / "qiwo-fcitx5")
elif sdk.is_dir():
    env.setdefault("PKG_CONFIG_PATH", str(sdk / "usr/lib/x86_64-linux-gnu/pkgconfig"))
    env.setdefault("LIBRARY_PATH", str(sdk / "usr/lib/x86_64-linux-gnu"))
for command in ("test", "build"):
    subprocess.run(["cargo", command, "--offline", "--locked", "--release"], cwd=repo, env=env, check=True)
output.mkdir(parents=True, exist_ok=True)
# Only the IM client is needed by the app; keep the rest of the SDK off its loader path.
runtime = output / "lib"
runtime.mkdir(exist_ok=True)
client = WORKSPACE / "local-artifacts/qiwo-fcitx5-prototype/sysroot/usr/lib/x86_64-linux-gnu/libFcitx5GClient.so.2"
link = runtime / client.name
if not link.exists():
    link.symlink_to(client.resolve())
messages = subprocess.check_output(["cargo", "test", "--offline", "--locked", "--release", "--no-run", "--message-format=json"],
                                   cwd=repo, env=env, text=True)
for line in messages.splitlines():
    artifact = json.loads(line)
    if artifact.get("reason") == "compiler-artifact" and artifact.get("profile", {}).get("test") and artifact.get("executable"):
        (output / "test-harness.txt").write_text(artifact["executable"] + "\n")
# Rename a fresh inode so an already open trial assistant keeps its mapped executable.
temp = output / "qiwo-companion.new"
target = Path(env.get("CARGO_TARGET_DIR", repo / "target"))
shutil.copy2(target / "release/qiwo-companion", temp)
temp.replace(output / "qiwo-companion")
print(output / "qiwo-companion")
