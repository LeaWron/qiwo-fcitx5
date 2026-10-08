import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch
import json
import urllib.error

spec = importlib.util.spec_from_file_location('release_access', Path(__file__).resolve().parents[1] / 'check-release-access.py')
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


class PublishingProbe(unittest.TestCase):
    def test_failed_upload_still_removes_only_the_owned_draft(self):
        calls = []

        class Response:
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def read(self):
                return json.dumps({'id': 123, 'draft': True,
                    'tag_name': calls[0][2]['tag_name']}).encode()

        class Opener:
            def open(self, request, **kwargs):
                body = json.loads(request.data) if request.data and 'api.github.com' in request.full_url else None
                calls.append((request.full_url, request.method, body))
                if request.full_url.startswith('https://uploads.github.com/'):
                    raise urllib.error.HTTPError(request.full_url, 403, 'fixture denial', {}, None)
                return Response()

        with patch.object(probe.urllib.request, 'build_opener', return_value=Opener()):
            with self.assertRaises(urllib.error.HTTPError):
                probe.verify('fixture-token')
        self.assertTrue(calls[0][2]['draft'])
        self.assertEqual(calls[-1][1], 'DELETE')
        self.assertEqual(calls[-1][0], 'https://api.github.com/repos/LeaWron/qiwo-releases/releases/123')


if __name__ == '__main__':
    unittest.main()
