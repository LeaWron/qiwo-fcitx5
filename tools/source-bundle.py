#!/usr/bin/env python3
"""Archive committed build inputs, including the assistant submodule, without user data."""
import hashlib
import importlib.util
import io
from pathlib import Path
import subprocess
import tarfile
from sources import entries, verify

REPO = Path(__file__).resolve().parents[1]


def main():
    verify(REPO)
    if subprocess.check_output(['git', '-C', str(REPO), 'status', '--porcelain']):
        raise RuntimeError('Commit the frontend before archiving release sources')
    spec = importlib.util.spec_from_file_location('check_version', REPO / 'tools/check-version.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    output = REPO.parent / 'local-artifacts/qiwo-fcitx5-system'
    output.mkdir(parents=True, exist_ok=True)
    name = 'qiwo-fcitx5_' + module.version(REPO)
    paths = [('qiwo-fcitx5', 'HEAD')] + [(x['path'], x['commit']) for x in entries(REPO)]
    # git archive deliberately omits submodule contents; add the pinned tree.
    core = subprocess.check_output(['git', '-C', str(REPO.parent / 'qiwo-companion/qiwo-sync-core'), 'rev-parse', 'HEAD'], text=True).strip()
    paths.append(('qiwo-companion/qiwo-sync-core', core))
    archive = output / (name + '-sources.tar.gz')
    with tarfile.open(archive, 'w:gz') as target:
        for path, revision in paths:
            data = subprocess.check_output(['git', '-C', str(REPO.parent / path), 'archive', '--prefix=' + path + '/', revision])
            with tarfile.open(fileobj=io.BytesIO(data)) as source:
                for member in source:
                    target.addfile(member, source.extractfile(member) if member.isfile() else None)
    files = [output / (name + '_amd64.deb'), archive]
    if not files[0].is_file():
        raise RuntimeError('Build the matching binary package first')
    (output / 'SHA256SUMS').write_text(''.join(hashlib.sha256(p.read_bytes()).hexdigest() + '  ' + p.name + '\n' for p in files))
    print(archive)


if __name__ == '__main__':
    main()
