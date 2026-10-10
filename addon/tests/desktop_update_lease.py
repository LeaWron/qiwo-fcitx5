#!/usr/bin/env python3
"""Exercise native update exclusion on a disposable X11 display and session bus."""
import ast
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

WORKSPACE = Path(__file__).resolve().parents[3]
OUTPUT = WORKSPACE / 'local-artifacts/qiwo-fcitx5-system'


def child(root, exercise=None):
    assert os.environ['DBUS_SESSION_BUS_ADDRESS'] != os.environ.get('QIWO_ORIGINAL_BUS')
    assert root.is_relative_to(WORKSPACE / 'local-artifacts') and root.name.startswith('update-lease-')
    env = dict(os.environ)
    with (root / 'display').open('w+') as display:
        xvfb_path = Path('/usr/bin/Xvfb')
        if not xvfb_path.exists():
            xvfb_path = WORKSPACE / 'local-artifacts/qiwo-fcitx5-prototype/sysroot/usr/bin/Xvfb'
        xvfb = subprocess.Popen([str(xvfb_path), '-displayfd', str(display.fileno()), '-screen', '0', '800x600x24', '-nolisten', 'tcp'], env=env, pass_fds=(display.fileno(),), stderr=subprocess.DEVNULL)
        engine = None
        try:
            for _ in range(100):
                display.seek(0)
                number = display.read().strip()
                if number: break
                time.sleep(.05)
            else: raise RuntimeError('Xvfb did not start')
            env['DISPLAY'] = ':' + number
            env.pop('WAYLAND_DISPLAY', None)
            with (root / 'engine.log').open('w') as log:
                subprocess.run(['/usr/bin/dbus-update-activation-environment', 'DISPLAY'], env=env, check=True)
                engine = subprocess.Popen(['/usr/bin/fcitx5', '--disable=wayland,waylandim,ibusfrontend'], env=env, stdout=log, stderr=subprocess.STDOUT)
            def call(method, *args):
                owner_reply = subprocess.check_output(['/usr/bin/gdbus', 'call', '--session', '--dest', 'org.freedesktop.DBus', '--object-path', '/org/freedesktop/DBus', '--method', 'org.freedesktop.DBus.GetNameOwner', 'org.fcitx.Fcitx5'], env=env, text=True, stderr=subprocess.DEVNULL, timeout=5)
                owner = ast.literal_eval(owner_reply)[0]
                text = subprocess.check_output(['/usr/bin/gdbus', 'call', '--session', '--dest', owner, '--object-path', '/rime',
                    '--method', 'org.fcitx.Fcitx.Rime1.' + method, *args], env=env, text=True, stderr=subprocess.DEVNULL, timeout=5).strip()
                if text in ('(true,)', '(false,)'): return text == '(true,)'
                return ast.literal_eval(text)[0]
            for _ in range(180):
                try:
                    if engine.poll() is not None:
                        raise RuntimeError((root / 'engine.log').read_text()[-4000:])
                    if call('QiwoUpdateReady'): break
                except (subprocess.CalledProcessError, ValueError): pass
                time.sleep(.5)
            else: raise RuntimeError('Rime did not become ready')
            info = call('GetQiwoCompanionInfo')
            assert Path(info[1]).resolve() == (root / 'data/fcitx5/rime').resolve()
            assert str(OUTPUT / 'install/usr/lib/x86_64-linux-gnu/fcitx5/librime.so') in Path(f'/proc/{engine.pid}/maps').read_text()
            if exercise:
                exercise(root, call)
            else:
                assert call('CleanupTaskCapability') == 'qiwo-cleanup-v2'
                assert call('CancelManagedSyncTask', 'f' * 64) is False
                identity = info[3]
                assert call('BeginQiwoUpdate') == 'ready'
                assert call('GetWebDavSyncStatus') == 'updating'
                assert call('CancelManagedSyncTask', 'f' * 64) is False
                assert call('GetWebDavSyncStatus') == 'updating'
                assert call('StartWebDavSync') == call('QiwoDeploy') == call('ChangeQiwoDeviceId', 'blocked-update-id') == 'busy'
                assert call('CancelWebDavSync') is False
                assert call('EndQiwoUpdate') is True
                assert call('EndQiwoUpdate') is False
                assert call('GetWebDavSyncStatus') == 'idle'
                print('PASS: native update reservation blocks sync, deployment and identity changes', flush=True)
                assert call('BeginQiwoUpdate') == 'ready'
                deadline = time.monotonic() + 40
                while call('GetWebDavSyncStatus') == 'updating' and time.monotonic() < deadline:
                    time.sleep(.2)
                assert call('GetWebDavSyncStatus') == 'idle'
                assert call('GetQiwoCompanionInfo')[3] == identity
                print('PASS: abandoned update reservation expires without changing device identity', flush=True)
        finally:
            if engine:
                engine.terminate()
                engine.wait(timeout=30)
            xvfb.terminate()
            xvfb.wait(timeout=5)


def run(script=Path(__file__).resolve()):
    with tempfile.TemporaryDirectory(prefix='update-lease-', dir=WORKSPACE / 'local-artifacts') as directory:
        root = Path(directory)
        env = dict(os.environ, QIWO_ORIGINAL_BUS=os.environ.get('DBUS_SESSION_BUS_ADDRESS', ''))
        for name in ('config', 'data', 'cache', 'runtime'):
            (root / name).mkdir(mode=0o700)
            env['XDG_' + name.upper() + '_HOME' if name != 'runtime' else 'XDG_RUNTIME_DIR'] = str(root / name)
        (root / 'config/fcitx5/conf').mkdir(parents=True)
        shutil.copy2(WORKSPACE / 'qiwo-fcitx5/prototype/config/profile', root / 'config/fcitx5/profile')
        (root / 'data/fcitx5/rime').mkdir(parents=True)
        shutil.copy2(WORKSPACE / 'qiwo-fcitx5/prototype/config/fcitx5.custom.yaml', root / 'data/fcitx5/rime/fcitx5.custom.yaml')
        env.update(FCITX_CONFIG_HOME=str(root / 'config/fcitx5'),
            FCITX_DATA_DIRS=str(OUTPUT / 'install/usr/share/fcitx5') + ':/usr/share/fcitx5',
            FCITX_ADDON_DIRS=str(OUTPUT / 'install/usr/lib/x86_64-linux-gnu/fcitx5') + ':/usr/lib/x86_64-linux-gnu/fcitx5',
            LD_LIBRARY_PATH=str(WORKSPACE / 'local-artifacts/qiwo-fcitx5-prototype/sysroot/usr/lib/x86_64-linux-gnu'))
        addon = root / 'fixture-addon/addon'
        addon.mkdir(parents=True)
        conf = (OUTPUT / 'install/usr/share/fcitx5/addon/rime.conf').read_text().replace('OnDemand=True', 'OnDemand=False')
        (addon / 'rime.conf').write_text(conf)
        env['FCITX_DATA_DIRS'] = str(root / 'fixture-addon') + ':' + env['FCITX_DATA_DIRS']
        subprocess.run(['/usr/bin/dbus-run-session', '--', sys.executable, str(script), '--child', directory], env=env, check=True)


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == '--child':
        child(Path(sys.argv[2]))
    else:
        run()
