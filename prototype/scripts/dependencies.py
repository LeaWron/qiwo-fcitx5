#!/usr/bin/env python3
"""Fetch and verify the pinned amd64 Ubuntu packages without installing them."""
import hashlib
import json
import subprocess
from prepare import ARTIFACTS, PROTOTYPE


def packages(download=False):
    directory = ARTIFACTS / "debs"
    directory.mkdir(parents=True, exist_ok=True)
    entries = json.loads((PROTOTYPE / "dependencies.lock.json").read_text())
    paths = []
    for entry in entries:
        path = directory / entry["file"]
        if not path.exists() and download:
            subprocess.run(["apt-get", "download", entry["package"] + "=" + entry["version"]],
                           cwd=directory, check=True)
        if not path.exists():
            raise RuntimeError(f"Missing {path.name}; run scripts/dependencies.py first")
        if hashlib.sha256(path.read_bytes()).hexdigest() != entry["sha256"]:
            raise RuntimeError(f"Package checksum mismatch: {path.name}")
        paths.append(path)
    return paths


if __name__ == "__main__":
    print(f"Verified {len(packages(download=True))} local dependency packages; none installed")
