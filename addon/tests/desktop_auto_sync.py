#!/usr/bin/env python3
"""Real native timer on private X11/DBus, without an assistant or real account."""
import json
from pathlib import Path
import sys
import time
import desktop_update_lease as fixture


def exercise(root, call):
    assert call('GetWebDavSyncStatus') == 'idle'
    time.sleep(8)
    assert call('GetWebDavSyncStatus') == 'idle', 'automatic sync defaults off'
    config = root / 'config/fcitx5/conf/qiwo-webdav.json'
    settings = {'enabled': True, 'remoteUrl': 'http://127.0.0.1:9/auto-sync-fixture',
                'autoSyncMinutes': 1}
    config.write_text(json.dumps(settings))
    config.chmod(0o600)
    # The due timer must not take over an active installation reservation.
    time.sleep(55)
    assert call('BeginQiwoUpdate') == 'ready'
    time.sleep(12)
    assert call('GetWebDavSyncStatus') == 'updating'
    assert call('EndQiwoUpdate') is True
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        state = call('GetWebDavSyncStatus')
        if state in ('failed', 'succeeded'): break
        time.sleep(.1)
    else: raise AssertionError('due automatic sync did not run after update reservation ended')
    print('PASS: native automatic sync runs without assistant and defers during updates', flush=True)
    settings['autoSyncMinutes'] = 0
    config.write_text(json.dumps(settings))
    time.sleep(6)
    assert call('BeginQiwoUpdate') == 'ready'
    assert call('EndQiwoUpdate') is True
    time.sleep(65)
    assert call('GetWebDavSyncStatus') == 'idle', 'disabled timer unexpectedly started a task'
    print('PASS: interval changes are applied without restarting, zero disables sync', flush=True)


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == '--child':
        fixture.child(Path(sys.argv[2]), exercise)
    else:
        fixture.run(Path(__file__).resolve())
