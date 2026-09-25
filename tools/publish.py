#!/usr/bin/env python3
"""Create a reviewable draft release; never replace an existing public release."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys


def main():
    repo = Path(__file__).resolve().parents[1]
    tag = sys.argv[1]
    subprocess.run([sys.executable, str(repo / 'tools/check-version.py'), tag], check=True)
    output = repo.parent / 'local-artifacts/qiwo-fcitx5-system'
    files = []
    for line in (output / 'SHA256SUMS').read_text().splitlines():
        digest, name = line.split('  ', 1)
        if Path(name).name != name:
            raise RuntimeError('Invalid checksum file name')
        path = output / name
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise RuntimeError('Release asset checksum mismatch: ' + name)
        files.append(str(path))
    target = 'LeaWron/qiwo-releases'
    pages = json.loads(subprocess.check_output(['gh', 'api', '--paginate', '--slurp', f'repos/{target}/releases'], text=True))
    releases = [release for page in pages for release in page]
    existing = next((r for r in releases if r['tag_name'] == tag), None)
    if existing:
        raise RuntimeError('Release already exists; review it before uploading replacement assets')
    notes = output / 'release-notes.md'
    notes.write_text('齐我 Fcitx5：Ubuntu 26.04 amd64 / X11。\n\n'
        '包含原生 Rime 插件、同步及设备残留管理、齐我助手、GTK3 / Qt6 候选位置修复。'
        'Qt 私有 ABI 固定为 6.10.2；Wayland 和其他发行版尚未验收。\n\n'
        '安装：`sudo apt-get --no-remove install ./qiwo-fcitx5_*_amd64.deb`；'
        '以普通用户运行 `qiwo-fcitx5-setup enable`。\n\n'
        '源码、安装与回退说明：https://github.com/LeaWron/qiwo-fcitx5\n'
        '附件包含本次构建的全部固定版本源码及校验和。\n')
    subprocess.run(['gh', 'release', 'create', tag, '--repo', target, '--draft',
        '--title', '齐我 Fcitx5 ' + tag.removeprefix('fcitx5-v'), '--notes-file', str(notes),
        *files, str(output / 'SHA256SUMS')], check=True)


if __name__ == '__main__':
    main()
