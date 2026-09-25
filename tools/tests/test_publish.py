import hashlib
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('publish', Path(__file__).resolve().parents[1] / 'publish.py')
publish = importlib.util.module_from_spec(spec)
spec.loader.exec_module(publish)


class ReleaseAssets(unittest.TestCase):
    def test_public_draft_contains_binary_only_and_checksums_are_enforced(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            output = root / 'local-artifacts/qiwo-fcitx5-system'
            output.mkdir(parents=True)
            package = output / 'qiwo-fcitx5_0.1_amd64.deb'
            source = output / 'qiwo-fcitx5_0.1-sources.tar.gz'
            package.write_bytes(b'binary fixture')
            source.write_bytes(b'private source fixture')
            (output / 'SHA256SUMS').write_text(''.join(
                hashlib.sha256(p.read_bytes()).hexdigest() + '  ' + p.name + '\n'
                for p in [package, source]))
            with patch.object(publish, '__file__', str(root / 'qiwo-fcitx5/tools/publish.py')), \
                 patch.object(publish.sys, 'argv', ['publish.py', 'fcitx5-v0.1']), \
                 patch.object(publish.subprocess, 'check_output', return_value='[[]]') as read, \
                 patch.object(publish.subprocess, 'run') as run:
                publish.main()
                command = run.call_args.args[0]
                self.assertIn('--draft', command)
                self.assertIn(str(package), command)
                self.assertNotIn(str(source), command)
                self.assertNotIn(source.name, (output / 'release-SHA256SUMS.txt').read_text())
                package.write_bytes(b'changed after build')
                read.reset_mock()
                with self.assertRaisesRegex(RuntimeError, 'checksum mismatch'):
                    publish.main()
                read.assert_not_called()


if __name__ == '__main__':
    unittest.main()
