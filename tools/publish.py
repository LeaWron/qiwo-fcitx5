#!/usr/bin/env python3
"""Create a reviewable draft release; never replace an existing public release."""
import hashlib
import argparse
import json
from pathlib import Path
import subprocess
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from companion_release import load_manifest


def existing_release(target, tag):
    # Ubuntu's packaged gh predates --slurp. Each response remains one JSON
    # array, and authenticated listing includes drafts as well as public releases.
    for page in range(1, 21):
        releases = json.loads(subprocess.check_output(['gh', 'api',
            f'repos/{target}/releases?per_page=100&page={page}'], text=True))
        if not isinstance(releases, list):
            raise RuntimeError('Invalid release-list response')
        for release in releases:
            if release['tag_name'] == tag:
                return release
        if len(releases) < 100:
            return None
    raise RuntimeError('Release listing exceeded the verification limit')


def verify_shared_companion(repo):
    entries = json.loads((repo / 'sources.lock.json').read_text())['repositories']
    companion = next(item for item in entries if item['path'] == 'qiwo-companion')
    tag = companion.get('release', '')
    if not tag.startswith('companion-v'):
        raise RuntimeError('Fcitx5 must pin a shared companion release')
    load_manifest({'version': tag.removeprefix('companion-v'), 'sourceCommit': companion['commit']})
    print('Shared companion is formally published for all desktop platforms')


def main():
    repo = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('tag')
    parser.add_argument('--artifacts', type=Path, default=repo.parent / 'local-artifacts/qiwo-fcitx5-system')
    args = parser.parse_args()
    tag = args.tag
    subprocess.run([sys.executable, str(repo / 'tools/check-version.py'), tag], check=True)
    output = args.artifacts
    files = []
    for line in (output / 'SHA256SUMS').read_text().splitlines():
        digest, name = line.split('  ', 1)
        if Path(name).name != name:
            raise RuntimeError('Invalid checksum file name')
        path = output / name
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise RuntimeError('Release asset checksum mismatch: ' + name)
        if path.suffix == '.deb':
            files.append(str(path))
    if len(files) != 1:
        raise RuntimeError('Expected exactly one verified binary package')
    if Path(files[0]).name != 'qiwo-fcitx5_' + tag.removeprefix('fcitx5-v') + '_amd64.deb':
        raise RuntimeError('Binary package name does not match the release tag')
    # Source archives include private repositories. Keep them in private build
    # artifacts; the public download repository receives only distributable binaries.
    checksums = output / 'release-SHA256SUMS.txt'
    checksums.write_text(''.join(hashlib.sha256(Path(p).read_bytes()).hexdigest() + '  ' + Path(p).name + '\n' for p in files))
    verify_shared_companion(repo)
    target = 'LeaWron/qiwo-releases'
    existing = existing_release(target, tag)
    if existing:
        raise RuntimeError('Release already exists; review it before uploading replacement assets')
    notes = output / 'release-notes.md'
    notes.write_text('齐我 Fcitx5：Ubuntu 26.04 amd64 / X11。\n\n'
        '包含原生 Rime 插件、同步及设备残留管理、齐我助手、GTK3 / Qt6 候选位置修复。'
        'Qt 私有 ABI 固定为 6.10.2；Wayland 和其他发行版尚未验收。\n\n'
        '安装：`sudo apt-get --no-remove install ./qiwo-fcitx5_*_amd64.deb`；'
        '以普通用户运行 `qiwo-fcitx5-setup enable`。\n\n'
        '源码、安装与回退说明：https://github.com/LeaWron/qiwo-fcitx5\n'
        '附件包含安装包及校验和；固定版本源码记录保存在源码仓库。\n')
    subprocess.run(['gh', 'release', 'create', tag, '--repo', target, '--draft',
        '--title', '齐我 Fcitx5 ' + tag.removeprefix('fcitx5-v'), '--notes-file', str(notes),
        *files, str(checksums)], check=True)


if __name__ == '__main__':
    main()
