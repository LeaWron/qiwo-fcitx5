#!/usr/bin/env bash
set -euo pipefail
repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd "$repo/.."
export QIWO_RELEASE_BUILD=1
export RUSTUP_TOOLCHAIN=stable
python3 "$repo/tools/sources.py" --verify
cargo fetch --locked --target x86_64-unknown-linux-gnu --manifest-path qiwo-sync-core/Cargo.toml
cargo fetch --locked --target x86_64-unknown-linux-gnu --manifest-path qiwo-input-format-core/Cargo.toml
cargo fetch --locked --target x86_64-unknown-linux-gnu --manifest-path qiwo-companion/src-tauri/Cargo.toml
python3 "$repo/prototype/scripts/dependencies.py"
python3 "$repo/prototype/scripts/build.py"
python3 "$repo/addon/build.py" --with-companion --system
ctest --test-dir local-artifacts/qiwo-fcitx5-system/test-build --output-on-failure
python3 "$repo/addon/companion-build.py"
python3 "$repo/addon/app-dependencies.py"
python3 "$repo/addon/system/package.py"
python3 -m unittest discover -s "$repo/addon/tests" -p 'test_system*.py' -v
