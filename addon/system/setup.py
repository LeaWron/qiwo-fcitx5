#!/usr/bin/env python3
"""Activate/restore the installed Qiwo Fcitx5 in a user's X11 desktop session."""
import argparse
import ast
import ctypes
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import uuid

ENV = {'GTK_IM_MODULE': 'fcitx', 'QT_IM_MODULE': 'fcitx', 'XMODIFIERS': '@im=fcitx',
       'SDL_IM_MODULE': 'fcitx', 'CLUTTER_IM_MODULE': 'xim'}


def atomic(path, data, mode=0o600):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        pending = Path(handle.name)
        handle.write(data)
    try:
        pending.chmod(mode)
        os.replace(pending, path)
    finally:
        pending.unlink(missing_ok=True)


def run(args, **kwargs):
    return subprocess.run(args, check=True, text=True, **kwargs)


def bus_call(method):
    owner = subprocess.run(['gdbus', 'call', '--session', '--dest', 'org.freedesktop.DBus',
        '--object-path', '/org/freedesktop/DBus', '--method', 'org.freedesktop.DBus.NameHasOwner',
        'org.fcitx.Fcitx5'], text=True, capture_output=True, timeout=5)
    if owner.returncode or 'true' not in owner.stdout:
        return None
    result = subprocess.run(['gdbus', 'call', '--session', '--dest', 'org.fcitx.Fcitx5',
        '--object-path', '/rime', '--method', 'org.fcitx.Fcitx.Rime1.' + method],
        text=True, capture_output=True, timeout=5)
    if result.returncode:
        return None
    return ast.literal_eval(result.stdout)[0]


def engine_env():
    env = dict(os.environ, **ENV)
    for key in ('FCITX_CONFIG_HOME', 'FCITX_CONFIG_DIRS', 'FCITX_DATA_DIRS', 'FCITX_ADDON_DIRS',
                'LD_LIBRARY_PATH', 'LD_PRELOAD', 'GTK_IM_MODULE_FILE', 'QT_PLUGIN_PATH',
                'QT_QPA_PLATFORM_PLUGIN_PATH', 'QIWO_TRIAL_WRAPPER', 'WAYLAND_DISPLAY'):
        env.pop(key, None)
    return env


def x11_fcitx_owner():
    x11 = ctypes.CDLL('libX11.so.6')
    x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
    x11.XOpenDisplay.restype = ctypes.c_void_p
    x11.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
    x11.XInternAtom.restype = ctypes.c_ulong
    x11.XGetSelectionOwner.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
    x11.XGetSelectionOwner.restype = ctypes.c_ulong
    x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
    display = x11.XOpenDisplay(None)
    if not display: raise RuntimeError('无法连接当前 X11 桌面')
    try:
        atom = x11.XInternAtom(display, b'_FCITX_SERVER', 1)
        return x11.XGetSelectionOwner(display, atom) if atom else 0
    finally:
        x11.XCloseDisplay(display)


def import_profile(trial, config, user):
    if (trial / 'session.json').exists():
        raise RuntimeError('请先关闭整个试用窗口，再迁移其词库和配置')
    source = trial / 'data/fcitx5/rime'
    if not (source / 'installation.yaml').is_file():
        raise RuntimeError('试用目录缺少 Rime installation.yaml')
    if user.exists():
        raise RuntimeError('正式 Rime 用户目录已存在，拒绝覆盖')
    import yaml
    installation = yaml.safe_load((source / 'installation.yaml').read_text())
    sync = Path(installation.get('sync_dir', 'sync'))
    if sync.is_absolute() and sync != source / 'sync':
        raise RuntimeError('试用实例使用外部同步目录，需要先迁移外部目录')
    # Copy only after the source engine is stopped. Publish the new directory atomically.
    user.parent.mkdir(parents=True, exist_ok=True)
    pending = Path(tempfile.mkdtemp(prefix='.qiwo-import-', dir=user.parent))
    try:
        # LevelDB *.log files are database write-ahead logs, not disposable
        # diagnostics. Keep them even after a clean engine shutdown.
        shutil.copytree(source, pending, dirs_exist_ok=True,
                        ignore=lambda directory, names: ['build'] if Path(directory) == source and 'build' in names else [])
        installation['sync_dir'] = str(user / 'sync')
        (pending / 'installation.yaml').write_text(yaml.safe_dump(installation, allow_unicode=True))
        pending.chmod(0o700)
        os.rename(pending, user)
    finally:
        if pending.exists(): shutil.rmtree(pending)
    source_config = trial / 'config/fcitx5/conf/qiwo-webdav.json'
    if source_config.is_file():
        atomic(config / 'conf/qiwo-webdav.json', source_config.read_bytes())


class Setup:
    def __init__(self, home=None):
        self.home = Path(home or Path.home())
        self.config = Path(os.environ.get('XDG_CONFIG_HOME', self.home / '.config')) if home is None else self.home / '.config'
        self.data = Path(os.environ.get('XDG_DATA_HOME', self.home / '.local/share')) if home is None else self.home / '.local/share'
        self.state = (Path(os.environ.get('XDG_STATE_HOME', self.home / '.local/state')) if home is None else self.home / '.local/state') / 'qiwo-fcitx5'
        self.manifest = self.state / 'activation.json'

    def save(self, record):
        atomic(self.manifest, (json.dumps(record, ensure_ascii=False, indent=2) + '\n').encode())

    def replace(self, record, path, data, mode=0o600):
        if path.is_symlink():
            raise RuntimeError(f'配置为符号链接，未覆盖：{path}')
        entry = {'path': str(path), 'installed_sha256': hashlib.sha256(data).hexdigest()}
        if path.exists():
            backup = Path(record['backup']) / str(len(record['files']))
            backup.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, backup)
            backup.chmod(0o600)
            entry.update(backup=str(backup), mode=path.stat().st_mode & 0o777,
                         original_sha256=hashlib.sha256(backup.read_bytes()).hexdigest())
        record['files'].append(entry)
        self.save(record)  # Journal before publishing a changed file.
        atomic(path, data, mode)

    def enable(self, trial=None):
        reuse_profile = False
        if self.manifest.exists():
            record = json.loads(self.manifest.read_text())
            if record['status'] == 'enabled':
                print('齐我 Fcitx5 已配置；用户配置和词库保持现状。')
                return
            if record['status'] == 'rolled-back':
                reuse_profile = True
            else:
                raise RuntimeError('上次配置尚未完成；请先 rollback，再重新 enable')
        config = self.config / 'fcitx5'
        user = self.data / 'fcitx5/rime'
        if not reuse_profile and ((config.exists() and any(config.iterdir())) or user.exists()):
            raise RuntimeError('已有其他 Fcitx 配置或 Rime 数据，拒绝覆盖；需要先明确合并方式')
        if trial and (trial / 'session.json').exists():
            raise RuntimeError('请先关闭试用窗口，避免复制正在使用的词库')
        for path in (self.home / '.xinputrc', self.config / 'plasma-workspace/env/qiwo-fcitx5.sh'):
            if path.is_symlink(): raise RuntimeError(f'不覆盖符号链接：{path}')
        record = {'status': 'preparing', 'backup': str(self.state / ('backup-' + uuid.uuid4().hex)),
                  'previous_environment': {key: os.environ.get(key, '') for key in ENV}, 'files': []}
        self.state.mkdir(parents=True, exist_ok=True)
        self.state.chmod(0o700)
        self.save(record)
        if trial and not reuse_profile:
            import_profile(trial, config, user)
        elif not user.exists():
            user.mkdir(parents=True, mode=0o700)
        config.mkdir(parents=True, exist_ok=True)
        defaults = {'profile': b'[Groups/0]\nName=Qiwo\nDefault Layout=us\nDefaultIM=rime\n\n[Groups/0/Items/0]\nName=keyboard-us\nLayout=\n\n[Groups/0/Items/1]\nName=rime\nLayout=\n\n[GroupOrder]\n0=Qiwo\n',
                    'config': b'[Behavior]\nActiveByDefault=True\nShareInputState=Program\n\n[Hotkey]\nAltTriggerKeys=\n',
                    'conf/rime.conf': b'PreeditMode=ComposingText\nInputState=Program\n',
                    'conf/classicui.conf': b'Vertical Candidate List=False\nTheme=qiwo-my-black\nUseDarkTheme=False\nUseAccentColor=False\n'}
        for path, data in defaults.items():
            if not (config / path).exists(): atomic(config / path, data)
        # Let im-config create its normal signature in a disposable home, then install it atomically.
        with tempfile.TemporaryDirectory(prefix='qiwo-im-config-') as temporary:
            run(['im-config', '-n', 'fcitx5'], env=dict(os.environ, HOME=temporary), capture_output=True)
            self.replace(record, self.home / '.xinputrc', (Path(temporary) / '.xinputrc').read_bytes())
        self.replace(record, self.config / 'plasma-workspace/env/qiwo-fcitx5.sh',
            ('#!/bin/sh\n# Qiwo Fcitx5: X11 desktop environment.\nif [ "${XDG_SESSION_TYPE:-}" = x11 ]; then\n' +
             ''.join(f'    export {key}={value}\n' for key, value in ENV.items()) + 'fi\n').encode())
        # Replace only known trial shortcuts. The system menu entry is supplied by the package.
        oldmenu = self.data / 'applications/qiwo-fcitx5-trial.desktop'
        def trial_shortcut(path):
            try:
                entry = path.read_text()
            except FileNotFoundError:
                return False
            return 'addon/trial.py' in entry and '--with-companion' in entry

        if trial_shortcut(oldmenu):
            self.replace(record, oldmenu, b'[Desktop Entry]\nType=Application\nName=Qiwo old trial\nHidden=true\n')
        desktop = subprocess.run(['xdg-user-dir', 'DESKTOP'], text=True, capture_output=True)
        if desktop.returncode == 0 and desktop.stdout.strip():
            old = Path(desktop.stdout.strip()) / 'qiwo-fcitx5-trial.desktop'
            if trial_shortcut(old):
                try:
                    entry = Path('/usr/share/applications/qiwo-fcitx5-assistant.desktop').read_bytes()
                except FileNotFoundError:
                    pass
                else:
                    self.replace(record, old, entry, 0o755)
        record['status'] = 'enabled'
        self.save(record)
        print('已配置系统 Fcitx5、齐我方案和 X11 登录环境。')
        print(f'Rime 用户目录：{user}')
        print(f'回退记录：{self.manifest}')

    def rollback(self):
        record = json.loads(self.manifest.read_text())
        if record['status'] == 'rolled-back':
            print('已经回退。'); return
        # Refuse to overwrite subsequent user edits. Check every target first.
        for entry in record['files']:
            path = Path(entry['path'])
            if path.is_symlink(): raise RuntimeError(f'文件已改为符号链接：{path}')
            allowed = {entry['installed_sha256'], entry.get('original_sha256')}
            if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() not in allowed:
                raise RuntimeError(f'配置已被再次修改，未覆盖：{path}')
        for entry in reversed(record['files']):
            path = Path(entry['path'])
            if 'backup' in entry:
                atomic(path, Path(entry['backup']).read_bytes(), entry['mode'])
            else:
                path.unlink(missing_ok=True)
        record['status'] = 'rolled-back'
        self.save(record)
        print('已恢复原输入法启动配置；齐我词库、同步配置和设备 ID 保留。')


def start(log_path):
    existing = bus_call('GetQiwoCompanionInfo')
    if existing:
        print('系统齐我输入法已运行：' + existing[1])
        return
    if x11_fcitx_owner():
        raise RuntimeError('仍有其他 Fcitx 或试用实例占用当前显示，请先关闭')
    status = bus_call('GetWebDavSyncStatus')
    if status is not None and status not in ('idle', 'succeeded', 'failed', 'cancelled'):
        raise RuntimeError('当前齐我正在同步或维护，稍后再切换')
    # Stop IBus only after the package and user configuration are ready.
    subprocess.run(['ibus', 'exit'], text=True, capture_output=True, timeout=10)
    env = engine_env()
    subprocess.run(['dbus-update-activation-environment', '--systemd', *[f'{k}={v}' for k, v in ENV.items()]],
                   env=env, check=True)
    with log_path.open('a') as log:
        run(['/usr/bin/fcitx5', '-d'], env=env, stdout=log, stderr=subprocess.STDOUT)
    for _ in range(120):
        info = bus_call('GetQiwoCompanionInfo')
        if info:
            print('系统齐我输入法已启动：' + info[1])
            return
        time.sleep(.5)
    raise RuntimeError('系统 Fcitx 未就绪，请查看 fcitx 日志；可运行 qiwo-fcitx5-setup rollback')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('enable', 'rollback', 'status'))
    parser.add_argument('--import-trial', type=Path)
    parser.add_argument('--no-start', action='store_true')
    args = parser.parse_args()
    if os.getuid() == 0:
        raise SystemExit('请以桌面用户运行，不要使用 sudo')
    setup = Setup()
    if args.command == 'enable':
        if os.environ.get('XDG_SESSION_TYPE') != 'x11':
            raise SystemExit('本次系统接入仅用于 X11 会话')
        if not Path('/usr/lib/qiwo-fcitx5/qiwo-rime-sync').is_file():
            raise SystemExit('请先安装 qiwo-fcitx5 软件包')
        if not args.no_start and x11_fcitx_owner() and not bus_call('GetQiwoCompanionInfo'):
            raise SystemExit('请先关闭现有 Fcitx 试用实例，再启用系统输入法')
        setup.enable(args.import_trial.resolve() if args.import_trial else None)
        if not args.no_start: start(setup.state / 'fcitx5.log')
    elif args.command == 'rollback':
        status = bus_call('GetWebDavSyncStatus') if not args.no_start else None
        if status is not None and status not in ('idle', 'succeeded', 'failed', 'cancelled'):
            raise SystemExit('当前正在同步或维护，结束后再回退')
        setup.rollback()
        if not args.no_start:
            if bus_call('GetQiwoCompanionInfo'):
                run(['gdbus', 'call', '--session', '--dest', 'org.fcitx.Fcitx5', '--object-path', '/controller',
                     '--method', 'org.fcitx.Fcitx.Controller1.Exit'], capture_output=True)
            previous = json.loads(setup.manifest.read_text())['previous_environment']
            run(['dbus-update-activation-environment', '--systemd', *[f'{k}={v}' for k, v in previous.items()]])
            restored = setup.home / '.xinputrc'
            if restored.exists() and 'run_im ibus' in restored.read_text():
                run(['ibus-daemon', '-drx'], env=dict(os.environ, **previous),
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            print('请重新登录 X11，以完整恢复原输入法和应用环境。')
    else:
        if setup.manifest.exists(): print(json.loads(setup.manifest.read_text())['status'])
        else: print('not-configured')
        info = bus_call('GetQiwoCompanionInfo')
        print('engine: ' + ('running, ' + info[1] if info else 'not-running'))


if __name__ == '__main__':
    main()
