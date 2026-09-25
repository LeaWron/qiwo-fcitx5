#!/usr/bin/env python3
"""Install/remove one optional SDDM entry. Does not change defaults or log out."""
import argparse
import os
from pathlib import Path
import subprocess

WORKSPACE = Path(__file__).resolve().parents[3]
ROOT = WORKSPACE / "local-artifacts/qiwo-wayland-session"
DEST = Path("/usr/local/share/wayland-sessions/qiwo-wayland-validation.desktop")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("show", "install", "remove"))
    args = parser.parse_args()
    source = ROOT / "qiwo-wayland-validation.desktop"
    expected = source.read_bytes()
    if args.action == "show":
        print(expected.decode())
        print(f"Destination: {DEST}; installed: {DEST.exists()}")
        return
    if os.geteuid() != 0:
        raise RuntimeError("Adding/removing a login entry requires administrator permission")
    if DEST.is_symlink() or (DEST.exists() and DEST.read_bytes() != expected):
        raise RuntimeError(f"Refusing to change a different entry: {DEST}")
    if args.action == "install":
        subprocess.run(["desktop-file-validate", str(source)], check=True)
        if not DEST.exists():
            DEST.parent.mkdir(parents=True, exist_ok=True)
            with DEST.open("xb") as file:
                file.write(expected)
            DEST.chmod(0o644)
        print(f"Installed optional entry: {DEST}; the default session is unchanged")
    else:
        DEST.unlink(missing_ok=True)
        print(f"Removed optional entry: {DEST}; workspace profiles are retained")


if __name__ == "__main__":
    main()
