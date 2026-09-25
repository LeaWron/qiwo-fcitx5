#!/usr/bin/env python3
"""Verify installed modules in the real X11 desktop, using its systemd environment."""
import ast
import json
import os
import re
from pathlib import Path
import subprocess
import time

WORKSPACE = Path(__file__).resolve().parents[3]
OUTPUT = WORKSPACE / 'local-artifacts/qiwo-fcitx5-system'
SDK = WORKSPACE / 'local-artifacts/qiwo-fcitx5-prototype/sysroot'
XDO = SDK / 'usr/bin/xdotool'
XENV = dict(os.environ, LD_LIBRARY_PATH=str(SDK / 'usr/lib/x86_64-linux-gnu'))


def x(*args, check=True):
    return subprocess.run([str(XDO), *args], env=XENV, text=True, capture_output=True, check=check).stdout.strip()


def call(method, *args):
    return subprocess.check_output(['gdbus', 'call', '--session', '--dest', 'org.fcitx.Fcitx5',
        '--object-path', '/rime', '--method', 'org.fcitx.Fcitx.Rime1.' + method, *args], text=True).strip()


def exercise(command, title, module):
    child = subprocess.Popen(['systemd-run', '--user', '--quiet', '--collect', '--wait', '--pipe',
        *command], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        window = ''
        for _ in range(150):
            if child.poll() is not None:
                raise RuntimeError(child.communicate())
            window = x('search', '--onlyvisible', '--name', title, check=False).splitlines()
            if window: break
            time.sleep(.1)
        assert window, 'The ordinary application did not open'
        window = window[-1]
        x('windowactivate', '--sync', window)
        time.sleep(.5)
        pid = int(x('getwindowpid', window))
        env = dict(part.split(b'=', 1) for part in Path(f'/proc/{pid}/environ').read_bytes().split(b'\0') if b'=' in part)
        assert env[b'GTK_IM_MODULE'] == b'fcitx' and env[b'QT_IM_MODULE'] == b'fcitx'
        assert b'FCITX_DATA_DIRS' not in env and b'GTK_IM_MODULE_FILE' not in env
        subprocess.run(['/usr/bin/fcitx5-remote', '-o'], check=True)
        for _ in range(120):
            if ast.literal_eval(call('GetCurrentSchema'))[0] == 'rime_frost':
                break
            time.sleep(.5)
        else:
            raise RuntimeError('Rime has not finished deploying the rime_frost schema')
        call('SetAsciiMode', 'false')
        print(title, 'schema', call('GetCurrentSchema'), 'ascii', call('IsAsciiMode'), flush=True)
        x('type', '--clearmodifiers', '--delay', '100', 'nihao')
        time.sleep(1)
        maps = Path(f'/proc/{pid}/maps').read_text()
        assert module in maps, 'Application did not load the installed system input module'
        from PIL import ImageGrab
        geometry = dict((k, int(v)) for k, v in re.findall(r'^(X|Y|WIDTH|HEIGHT)=(-?\d+)$', x('getwindowgeometry', '--shell', window), re.M))
        bounds = (geometry['X'], geometry['Y'], geometry['X'] + geometry['WIDTH'], geometry['Y'] + geometry['HEIGHT'])
        ImageGrab.grab(xdisplay=os.environ['DISPLAY']).crop(bounds).save(OUTPUT / ('system-' + ('qt' if 'Qt' in title else 'gtk') + '-preedit.png'))
        x('key', '--clearmodifiers', 'space')
        time.sleep(1)
        ImageGrab.grab(xdisplay=os.environ['DISPLAY']).crop(bounds).save(OUTPUT / ('system-' + ('qt' if 'Qt' in title else 'gtk') + '-commit.png'))
        x('key', '--clearmodifiers', 'Return')
        output, errors = child.communicate(timeout=10)
        assert child.returncode == 0, errors
        assert output.strip() == '你好', repr(output)
        return {'result': output.strip(), 'module': module, 'desktop_environment': 'fcitx'}
    finally:
        if child.poll() is None:
            child.terminate()
            child.wait(timeout=5)


def main():
    assert os.environ.get('XDG_SESSION_TYPE') == 'x11'
    info = ast.literal_eval(call('GetQiwoCompanionInfo'))[0]
    assert Path(info[1]) == Path.home() / '.local/share/fcitx5/rime'
    report = {'user_directory': info[1], 'device_id': info[3], 'build': info[4]}
    report['qt6'] = exercise(['/usr/bin/kdialog', '--title', '齐我 X11 系统验证 Qt', '--inputbox', '验证普通 Qt 应用的系统输入法'],
        '齐我 X11 系统验证 Qt', '/usr/lib/x86_64-linux-gnu/qt6/plugins/platforminputcontexts/libfcitx5platforminputcontextplugin.so')
    gtk = OUTPUT / 'system-gtk-input.py'
    gtk.write_text('''import gi\ngi.require_version("Gtk", "3.0")\nfrom gi.repository import Gtk\nd=Gtk.Dialog(title="齐我 X11 系统验证 GTK")\nd.add_button("确定", Gtk.ResponseType.OK)\ne=Gtk.Entry()\ne.set_activates_default(True)\nd.get_content_area().add(e)\nd.set_default_response(Gtk.ResponseType.OK)\nd.show_all()\ne.grab_focus()\nr=d.run()\nprint(e.get_text() if r==Gtk.ResponseType.OK else "cancelled", flush=True)\nd.destroy()\n''')
    report['gtk3'] = exercise(['/usr/bin/python3', str(gtk)], '齐我 X11 系统验证 GTK',
        '/usr/lib/x86_64-linux-gnu/gtk-3.0/3.0.0/immodules/im-fcitx5.so')
    (OUTPUT / 'system-input-result.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__': main()
