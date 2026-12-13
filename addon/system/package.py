#!/usr/bin/env python3
"""Assemble the Ubuntu 26.04 amd64 system package from verified builds."""
import hashlib
import os
import argparse
import json
from pathlib import Path
import shutil
import subprocess

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parents[2]
ARTIFACTS = WORKSPACE / 'local-artifacts'
SYSTEM = ARTIFACTS / 'qiwo-fcitx5-system'
APPS = ARTIFACTS / 'qiwo-fcitx5-apps'
VERSION = '0.1.14'


def put(root, path, text, mode=0o644):
    target = root / path.lstrip('/')
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text)
    target.chmod(mode)


def copy(root, source, target):
    dest = root / target.lstrip('/')
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, dest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--companion', type=Path,
                        default=ARTIFACTS / 'qiwo-companion-fcitx5/qiwo-companion')
    args = parser.parse_args()
    info = json.loads((SYSTEM / 'build-info.json').read_text())
    if not info.get('system_install'):
        raise RuntimeError('Build with addon/build.py --with-companion --system first')
    for kind in ('qt', 'gtk'):
        base = APPS / (kind + '-x11')
        record = json.loads((base / 'build-info.json').read_text())
        plugin = base / ('plugins/platforminputcontexts/libfcitx5platforminputcontextplugin.so' if kind == 'qt' else 'im-fcitx5.so')
        if hashlib.sha256(plugin.read_bytes()).hexdigest() != record['plugin_sha256']:
            raise RuntimeError(f'{kind} module differs from its build record')
    root = SYSTEM / 'deb-root'
    if root.exists():
        shutil.rmtree(root)
    shutil.copytree(SYSTEM / 'install/usr', root / 'usr')
    copy(root, APPS / 'qt-x11/plugins/platforminputcontexts/libfcitx5platforminputcontextplugin.so',
         '/usr/lib/x86_64-linux-gnu/qt6/plugins/platforminputcontexts/libfcitx5platforminputcontextplugin.so')
    copy(root, APPS / 'gtk-x11/im-fcitx5.so',
         '/usr/lib/x86_64-linux-gnu/gtk-3.0/3.0.0/immodules/im-fcitx5.so')
    companion_metadata = None
    if os.environ.get('QIWO_RELEASE_BUILD') == '1':
        companion_metadata = json.loads((args.companion.parent / 'shared-assistant.json').read_text())
        sources = json.loads((WORKSPACE / 'qiwo-fcitx5/sources.lock.json').read_text())['repositories']
        expected = next(item for item in sources if item['path'] == 'qiwo-companion')
        if (companion_metadata['sourceCommit'] != expected['commit'] or
            'companion-v' + companion_metadata['version'] != expected['release'] or
            hashlib.sha256(args.companion.read_bytes()).hexdigest() != companion_metadata['binarySha256']):
            raise RuntimeError('Package assistant does not match the published common release')
    copy(root, args.companion, '/usr/lib/qiwo-fcitx5/qiwo-companion')
    copy(root, HERE / 'setup.py', '/usr/bin/qiwo-fcitx5-setup')
    (root / 'usr/bin/qiwo-fcitx5-setup').chmod(0o755)
    copy(root, HERE / 'update.py', '/usr/bin/qiwo-fcitx5-update')
    (root / 'usr/bin/qiwo-fcitx5-update').chmod(0o755)
    put(root, '/usr/share/qiwo-fcitx5/VERSION', VERSION + '\n')
    put(root, '/usr/bin/qiwo-fcitx5-assistant',
        '#!/bin/sh\nexec /usr/lib/qiwo-fcitx5/qiwo-companion --frontend fcitx5-rime "$@"\n', 0o755)
    copy(root, HERE / 'qiwo.png', '/usr/share/icons/hicolor/128x128/apps/qiwo-fcitx5.png')
    shutil.copytree(HERE.parents[1] / 'prototype/themes/qiwo-my-black', root / 'usr/share/fcitx5/themes/qiwo-my-black')
    # Keep the upstream addon ID for the tested ABI, but make its user-facing identity explicit.
    for kind in ('addon', 'inputmethod'):
        path = root / f'usr/share/fcitx5/{kind}/rime.conf'
        lines = [line for line in path.read_text().splitlines() if not line.startswith(('Name=', 'Name[', 'Comment=', 'Comment['))]
        lines[1:1] = ['Name=Qiwo', 'Name[zh_CN]=齐我输入法', 'Name[zh_TW]=齊我輸入法']
        if kind == 'inputmethod':
            lines = ['Icon=qiwo-fcitx5' if line.startswith('Icon=') else 'Label=齐' if line.startswith('Label=') else line for line in lines]
        path.write_text('\n'.join(lines) + '\n')
    put(root, '/usr/share/applications/qiwo-fcitx5-assistant.desktop',
        '[Desktop Entry]\nType=Application\nName=Qiwo Input Method Settings\nName[zh_CN]=齐我输入法设置\n'
        'Comment=Configure Qiwo Fcitx5, device identity and synchronization\n'
        'Exec=/usr/bin/qiwo-fcitx5-assistant\nIcon=qiwo-fcitx5\nTerminal=false\nCategories=Settings;Utility;\n')
    put(root, '/usr/share/doc/qiwo-fcitx5/README',
        'Qiwo Fcitx5 X11 integration for Ubuntu 26.04 amd64.\n'
        'Enable as the desktop user: qiwo-fcitx5-setup enable\n'
        'Rollback before uninstall: qiwo-fcitx5-setup rollback\n'
        'User dictionaries are retained on rollback and package removal.\n'
        'Qt 6 input module requires qt6-base-private-abi 6.10.2.\n')
    # Distribute the upstream notices alongside the modifications.
    for source, name in ((SYSTEM / 'upstream/LICENSES', 'fcitx5-rime-LICENSES'),
                         (APPS / 'qt-source/fcitx5-qt-5.1.13/LICENSES', 'fcitx5-qt-LICENSES'),
                         (APPS / 'gtk-source/fcitx5-gtk-5.1.6/LICENSES', 'fcitx5-gtk-LICENSES')):
        if source.is_dir(): shutil.copytree(source, root / 'usr/share/doc/qiwo-fcitx5' / name)
        elif source.is_file(): copy(root, source, '/usr/share/doc/qiwo-fcitx5/' + name)
    for name in ('qt-x11-cursor.patch', 'gtk-x11-cursor.patch'):
        copy(root, HERE.parent / name, '/usr/share/doc/qiwo-fcitx5/' + name)
    copy(root, SYSTEM / 'build-info.json', '/usr/share/qiwo-fcitx5/build-info.json')
    if companion_metadata:
        info = root / 'usr/share/qiwo-fcitx5/build-info.json'
        metadata = json.loads(info.read_text());metadata['companion'] = companion_metadata
        info.write_text(json.dumps(metadata, indent=2) + '\n')
    for plugin in (root / 'usr/lib/x86_64-linux-gnu/fcitx5/librime.so',
                   root / 'usr/lib/x86_64-linux-gnu/qt6/plugins/platforminputcontexts/libfcitx5platforminputcontextplugin.so',
                   root / 'usr/lib/x86_64-linux-gnu/gtk-3.0/3.0.0/immodules/im-fcitx5.so'):
        dynamic = subprocess.check_output(['readelf', '-d', str(plugin)], text=True)
        if 'RPATH' in dynamic or 'RUNPATH' in dynamic:
            raise RuntimeError(f'Remove build-time library search paths before packaging: {plugin}')
    size = sum(p.stat().st_size for p in root.rglob('*') if p.is_file()) // 1024
    put(root, 'DEBIAN/control', f'''Package: qiwo-fcitx5
Version: {VERSION}
Architecture: amd64
Maintainer: Qiwo local build <noreply@localhost>
Section: utils
Priority: optional
Installed-Size: {size}
Depends: fcitx5 (= 5.1.19-1), fcitx5-config-qt, fcitx5-frontend-gtk2, fcitx5-frontend-gtk4, fcitx5-frontend-qt5, im-config, python3, python3-yaml, librime1 (>= 1.16.1), librime-plugin-octagram, libfcitx5-qt6-1 (= 5.1.13-1), libqt6widgets6, qt6-base-private-abi (= 6.10.2), libgtk-3-0t64, libwebkit2gtk-4.1-0, libayatana-appindicator3-1, libxkbcommon0, libxcb1
Provides: fcitx5-rime (= 5.1.14), fcitx5-frontend-gtk3 (= 5.1.6-1), fcitx5-frontend-qt6 (= 5.1.13-1)
Conflicts: fcitx5-rime, fcitx5-frontend-gtk3, fcitx5-frontend-qt6
Replaces: fcitx5-rime, fcitx5-frontend-gtk3, fcitx5-frontend-qt6
Description: Qiwo input method for the X11 desktop
 Rime engine, shared formatting and synchronization, settings assistant,
 and X11 cursor-position fixes for the GTK3 and Qt6 input modules.
''')
    # Standard GTK package trigger regenerates the global input-module cache.
    for script in ('postinst', 'postrm'):
        put(root, 'DEBIAN/' + script,
            '#!/bin/sh\nset -e\nif command -v dpkg-trigger >/dev/null; then\n'
            '  dpkg-trigger --no-await /usr/lib/x86_64-linux-gnu/gtk-3.0/3.0.0/immodules\nfi\n', 0o755)
    deb = SYSTEM / f'qiwo-fcitx5_{VERSION}_amd64.deb'
    subprocess.run(['desktop-file-validate', str(root / 'usr/share/applications/qiwo-fcitx5-assistant.desktop')], check=True)
    subprocess.run(['dpkg-deb', '--root-owner-group', '--build', str(root), str(deb)], check=True)
    print(deb)


if __name__ == '__main__':
    main()
