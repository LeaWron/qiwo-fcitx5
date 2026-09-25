import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
from sources import verify


class PinnedSources(unittest.TestCase):
    def test_lock_rejects_wrong_commit_and_dirty_checkout(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / 'qiwo-fcitx5'
            dependency = root / 'core'
            repo.mkdir()
            dependency.mkdir()

            def git(*args):
                return subprocess.check_output(['git', '-C', str(dependency), *args], text=True).strip()

            git('init', '-q')
            git('-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
                'commit', '--allow-empty', '-qm', 'fixture')
            item = {'path': 'core', 'commit': git('rev-parse', 'HEAD')}
            lock = repo / 'sources.lock.json'
            lock.write_text(json.dumps({'repositories': [item]}))
            verify(repo)
            (dependency / 'unexpected.rs').write_text('dirty')
            with self.assertRaisesRegex(RuntimeError, 'must be clean'):
                verify(repo)
            (dependency / 'unexpected.rs').unlink()
            item['commit'] = '0' * 40
            lock.write_text(json.dumps({'repositories': [item]}))
            with self.assertRaisesRegex(RuntimeError, 'revision differs'):
                verify(repo)

    def test_published_lock_is_pinned_and_version_matches(self):
        repo = TOOLS.parent
        lock = json.loads((repo / 'sources.lock.json').read_text())
        items = lock['repositories']
        self.assertEqual(len({x['path'] for x in items}), len(items))
        for item in items:
            self.assertRegex(item['commit'], r'^[0-9a-f]{40}$')
            self.assertRegex(item['path'], r'^[a-z0-9-]+$')
            self.assertTrue(item['url'].startswith('https://github.com/'))
        script = TOOLS / 'check-version.py'
        version = subprocess.check_output([sys.executable, str(script)], text=True).strip()
        subprocess.run([sys.executable, str(script), 'fcitx5-v' + version], check=True)
        wrong = subprocess.run([sys.executable, str(script), 'fcitx5-v0.0.0'], capture_output=True)
        self.assertNotEqual(wrong.returncode, 0)


if __name__ == '__main__':
    unittest.main()
