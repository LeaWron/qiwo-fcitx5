#!/usr/bin/env python3
"""Migration and rollback contracts; no real desktop settings or services touched."""
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import yaml

spec = importlib.util.spec_from_file_location('qiwo_setup', Path(__file__).resolve().parents[1] / 'system/setup.py')
setup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(setup)


class SystemSetup(unittest.TestCase):
    def fake_run(self, command, **kwargs):
        if command[:2] == ['im-config', '-n']:
            (Path(kwargs['env']['HOME']) / '.xinputrc').write_text('run_im fcitx5\n')
        return subprocess.CompletedProcess(command, 0, '', '')

    def test_migrate_enable_rollback_reenable(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp) / 'home'; home.mkdir()
            original = b'# previous\nrun_im ibus\n'
            (home / '.xinputrc').write_bytes(original)
            trial = Path(temp) / 'trial'
            user = trial / 'data/fcitx5/rime'; user.mkdir(parents=True)
            (user / 'installation.yaml').write_text(yaml.safe_dump({'installation_id': 'my-desktop', 'sync_dir': str(user / 'sync')}))
            (user / 'sync/my-desktop').mkdir(parents=True)
            (user / 'sync/my-desktop/learned.txt').write_text('learned')
            (user / 'user.yaml').write_text('var:\n  option:\n    auto_commit_spacing: true\n')
            (user / 'rime_frost.userdb').mkdir()
            journal = b'essential write-ahead log\x00\xff'
            (user / 'rime_frost.userdb/000001.log').write_bytes(journal)
            (user / 'build').mkdir()
            (user / 'build/stale.bin').write_bytes(b'rebuild this')
            config = trial / 'config/fcitx5/conf'; config.mkdir(parents=True)
            (config / 'qiwo-webdav.json').write_text('{"password":" secret "}')
            manager = setup.Setup(home)
            with patch.object(setup, 'run', self.fake_run), patch.object(setup.subprocess, 'run', return_value=subprocess.CompletedProcess([], 1, '', '')):
                manager.enable(trial)
                target = home / '.local/share/fcitx5/rime'
                native = yaml.safe_load((target / 'installation.yaml').read_text())
                self.assertEqual(native['installation_id'], 'my-desktop')
                self.assertEqual(native['sync_dir'], str(target / 'sync'))
                self.assertEqual((target / 'sync/my-desktop/learned.txt').read_text(), 'learned')
                self.assertEqual((target / 'rime_frost.userdb/000001.log').read_bytes(), journal)
                self.assertFalse((target / 'build').exists())
                password = home / '.config/fcitx5/conf/qiwo-webdav.json'
                self.assertEqual(json.loads(password.read_text())['password'], ' secret ')
                self.assertEqual(password.stat().st_mode & 0o777, 0o600)
                custom = home / '.config/fcitx5/conf/rime.conf'
                custom.write_text('user customization')
                manager.enable()
                self.assertEqual(custom.read_text(), 'user customization')
                manager.rollback()
                self.assertEqual((home / '.xinputrc').read_bytes(), original)
                self.assertTrue(target.exists())
                manager.enable()
                self.assertEqual(custom.read_text(), 'user customization')

    def test_refuse_live_source_existing_data_and_later_edits(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp) / 'home'; home.mkdir()
            manager = setup.Setup(home)
            trial = Path(temp) / 'trial'; trial.mkdir()
            (trial / 'session.json').write_text('{}')
            with self.assertRaisesRegex(RuntimeError, '关闭试用'):
                manager.enable(trial)
            self.assertFalse(manager.manifest.exists())
            target = home / '.local/share/fcitx5/rime'; target.mkdir(parents=True)
            (target / 'keep').write_text('untouched')
            with self.assertRaisesRegex(RuntimeError, '拒绝覆盖'):
                manager.enable()
            self.assertEqual((target / 'keep').read_text(), 'untouched')
            (target / 'keep').unlink(); target.rmdir()
            with patch.object(setup, 'run', self.fake_run), patch.object(setup.subprocess, 'run', return_value=subprocess.CompletedProcess([], 1, '', '')):
                manager.enable()
            env = home / '.config/plasma-workspace/env/qiwo-fcitx5.sh'
            env.write_text('later user edit')
            selected = (home / '.xinputrc').read_bytes()
            with self.assertRaisesRegex(RuntimeError, '再次修改'):
                manager.rollback()
            self.assertEqual((home / '.xinputrc').read_bytes(), selected)


if __name__ == '__main__': unittest.main()
