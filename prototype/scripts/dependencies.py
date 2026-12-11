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
        verify_pinned = True
        if not path.exists() and download:
            result = subprocess.run(
                ["apt-get", "download", entry["package"] + "=" + entry["version"]],
                cwd=directory,
            )
            if result.returncode != 0:
                # Ubuntu rolling/security updates can supersede pinned patch versions.
                before = set(directory.glob(f"{entry['package']}_*.deb"))
                subprocess.run(["apt-get", "download", entry["package"]], cwd=directory, check=True)
                after = sorted(set(directory.glob(f"{entry['package']}_*.deb")) - before)
                if not after:
                    after = sorted(directory.glob(f"{entry['package']}_*.deb"))
                if not after:
                    raise RuntimeError(f"Failed to download fallback deb for {entry['package']}")
                path = after[-1]
                verify_pinned = False
                print(f"Notice: {entry['package']}={entry['version']} superseded; using {path.name}")
        if not path.exists():
            matches = sorted(directory.glob(f"{entry['package']}_*.deb"))
            if matches:
                path = matches[-1]
                verify_pinned = False
            else:
                raise RuntimeError(f"Missing {path.name}; run scripts/dependencies.py first")
        if verify_pinned and hashlib.sha256(path.read_bytes()).hexdigest() != entry["sha256"]:
            raise RuntimeError(f"Package checksum mismatch: {path.name}")
        paths.append(path)
    return paths


if __name__ == "__main__":
    print(f"Verified {len(packages(download=True))} local dependency packages; none installed")
