import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('system_update', Path(__file__).resolve().parents[1] / 'system/update.py')
up = importlib.util.module_from_spec(spec)
spec.loader.exec_module(up)


def release(target='0.1.3', data=b'fixture-deb' * 300):
    name = f'qiwo-fcitx5_{target}_amd64.deb'
    return {'tag_name': 'fcitx5-v' + target, 'draft': False, 'prerelease': False,
            'assets': [{'name': name, 'size': len(data), 'digest': 'sha256:' + hashlib.sha256(data).hexdigest(),
                        'browser_download_url': f'https://github.com/LeaWron/qiwo-releases/releases/download/fcitx5-v{target}/{name}'}]}


class FakeNetwork(up.Network):
    def __init__(self, tamper=False):
        self.data = b'fixture-deb' * 300
        self.tamper = tamper

    def json(self, url): return release(data=self.data)
    def latest(self): return '0.1.3', release(data=self.data)
    def open(self, url): return io.BytesIO(self.data + (b'tampered' if self.tamper else b''))


class FakeSystem:
    def __init__(self, root, cancelled=False, busy=False, invalid_package=False):
        self.root = root
        self.current = '0.1.2'
        self.cancelled = cancelled
        self.busy = busy
        self.invalid_package = invalid_package
        self.events = []
        self.user = root / 'rime'
        self.user.mkdir()
        (self.user / 'installation.yaml').write_text('installation_id: preserved-id\n')
        (self.user / 'rime_frost.userdb').mkdir()
        (self.user / 'rime_frost.userdb/000001.log').write_bytes(b'non-empty leveldb write-ahead fixture')
        self.config = root / 'qiwo-webdav.json'
        self.config.write_text('{"password":" fixture secret "}')
        self.config.chmod(0o600)

    def installed(self): return self.current
    def newer(self, target, current): return up.version(target) > up.version(current)
    def supported(self): return True
    def engine(self):
        if self.busy: raise up.UpdateError('正在同步')
        return {'user': self.user, 'config': self.config, 'device_id': 'preserved-id'}
    def validate_package(self, path, target):
        self.events.append('verified')
        if self.invalid_package: raise up.UpdateError('wrong package metadata')
    def reserve(self, engine): self.events.append('reserved')
    def stop(self, engine):
        self.events.append('stopped')
        # Native shutdown finishes writing before the backup is taken.
        (self.user / 'rime_frost.userdb/000001.log').write_bytes(b'finalized leveldb fixture')
    def install(self, path, log):
        self.events.append('install')
        assert path.is_file()
        if self.cancelled: raise up.UpdateError('授权已取消')
        self.current = '0.1.3'
    def release(self, engine): self.events.append('released')
    def restore(self, log):
        self.events.append('restored')
        return {'user': self.user, 'device_id': 'preserved-id'}


class ReleaseSelection(unittest.TestCase):
    def test_channel_filter_and_semantic_order(self):
        network = up.Network()
        records = [release('0.1.9'), release('0.1.10'),
                   dict(release('999.0.0'), draft=True),
                   dict(release('998.0.0'), prerelease=True),
                   dict(release('997.0.0'), tag_name='lin-v997.0.0')]
        with patch.object(network, 'json', return_value=records):
            self.assertEqual(network.latest()[0], '0.1.10')

    def test_asset_identity_and_integrity_metadata_are_required(self):
        mutations = [lambda r: r.update(draft=True), lambda r: r.update(prerelease=True),
                     lambda r: r['assets'][0].update(browser_download_url='https://example.invalid/installer.deb'),
                     lambda r: r['assets'][0].update(digest=None),
                     lambda r: r['assets'].append(r['assets'][0].copy()),
                     lambda r: r['assets'][0].update(name='qiwo-fcitx5_0.1.3_arm64.deb')]
        for mutate in mutations:
            data = release()
            mutate(data)
            with self.assertRaises(up.UpdateError): up.release_asset(data, '0.1.3')
        for value in ['0.1.3;whoami', '../1.2.3', '0.1.3-beta', '01.2.3']:
            with self.assertRaises(up.UpdateError): up.version(value)


class UpdateTransaction(unittest.TestCase):
    def test_install_preserves_data_and_private_config_then_restores(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            system = FakeSystem(root)
            updater = up.Updater(root / 'state', system, FakeNetwork())
            result = updater.install('0.1.3')
            self.assertTrue(result['ok'])
            self.assertTrue(result['restartRequired'])
            self.assertEqual(system.events, ['verified', 'reserved', 'stopped', 'install', 'released', 'restored'])
            backup = Path(result['backup'])
            self.assertEqual((backup / 'rime/rime_frost.userdb/000001.log').read_bytes(), b'finalized leveldb fixture')
            self.assertEqual(system.config.read_bytes(), (backup / 'qiwo-webdav.json').read_bytes())
            self.assertEqual(system.config.stat().st_mode & 0o777, 0o600)
            self.assertEqual((root / 'state/status.json').stat().st_mode & 0o777, 0o600)
            self.assertNotIn('fixture secret', json.dumps(updater.status()))

    def test_update_keeps_three_latest_backups(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            system = FakeSystem(root)
            updater = up.Updater(root / 'state', system, FakeNetwork())
            backups = []
            for _ in range(4):
                system.current = '0.1.2'
                result = updater.install('0.1.3')
                self.assertTrue(result['ok'])
                backups.append(Path(result['backup']))
                # Distinct timestamps also cover filesystems with coarse clocks.
                os.utime(backups[-1], (len(backups), len(backups)))
            self.assertFalse(backups[0].exists())
            self.assertTrue(all(path.is_dir() for path in backups[1:]))

    def test_cancelled_authorization_restores_the_old_engine(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            system = FakeSystem(root, cancelled=True)
            result = up.Updater(root / 'state', system, FakeNetwork()).install('0.1.3')
            self.assertFalse(result['ok'])
            self.assertEqual(system.current, '0.1.2')
            self.assertEqual(system.events[-1], 'restored')
            self.assertTrue(result['restartRequired'])
            self.assertTrue(Path(result['backup']).is_dir())

    def test_bad_download_or_package_does_not_stop_input(self):
        for tamper, invalid in [(True, False), (False, True)]:
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                system = FakeSystem(root, invalid_package=invalid)
                result = up.Updater(root / 'state', system, FakeNetwork(tamper)).install('0.1.3')
                self.assertFalse(result['ok'])
                self.assertNotIn('stopped', system.events)
                self.assertNotIn('install', system.events)
                self.assertFalse(result['restartRequired'])

    def test_busy_and_downgrade_refused_before_install(self):
        for busy, target in [(True, '0.1.3'), (False, '0.1.1')]:
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                system = FakeSystem(root, busy=busy)
                result = up.Updater(root / 'state', system, FakeNetwork()).install(target)
                self.assertFalse(result['ok'])
                self.assertEqual(system.events, [])


if __name__ == '__main__': unittest.main()
