#!/usr/bin/env python3
"""Verify the CI publishing credential with one owned, disposable draft."""
import json
import os
import sys
import urllib.error
import urllib.request
import uuid

REPOSITORY = 'LeaWron/qiwo-releases'


def verify(token):
    if not token:
        raise RuntimeError('Configure QIWO_RELEASES_TOKEN')
    fixture = b'Qiwo CI release-permission fixture.\n'
    tag = 'fcitx5-ci-probe-' + uuid.uuid4().hex

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None

    opener = urllib.request.build_opener(NoRedirect)

    def request(url, method='GET', body=None, binary=False):
        data = body if binary else json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, method=method, data=data,
            headers={'Authorization': 'Bearer ' + token,
                     'Accept': 'application/vnd.github+json',
                     'Content-Type': 'application/octet-stream' if binary else 'application/json',
                     'User-Agent': 'Qiwo-CI-publishing-probe'})
        with opener.open(req, timeout=30) as response:
            value = response.read()
            return json.loads(value) if value else None

    endpoint = 'https://api.github.com/repos/' + REPOSITORY + '/releases'
    release = request(endpoint, 'POST', {'tag_name': tag, 'name': tag,
                                         'draft': True, 'prerelease': False})
    if not (release['draft'] and release['tag_name'] == tag
            and isinstance(release['id'], int)):
        raise RuntimeError('Draft response did not match the owned probe')
    try:
        upload = 'https://uploads.github.com/repos/' + REPOSITORY + '/releases/' + str(release['id']) + '/assets?name=ci-permission-fixture.txt'
        asset = request(upload, 'POST', fixture, binary=True)
        if asset['name'] != 'ci-permission-fixture.txt' or asset['size'] != len(fixture):
            raise RuntimeError('Probe attachment did not match the fixture')
        print('Release draft creation and attachment upload permissions verified')
    finally:
        request(endpoint + '/' + str(release['id']), 'DELETE')
        print('Owned probe draft removed')


if __name__ == '__main__':
    try:
        verify(os.environ.pop('GH_TOKEN', ''))
    except urllib.error.HTTPError as error:
        sys.exit('Publishing permission probe failed: HTTP ' + str(error.code))
    except urllib.error.URLError:
        sys.exit('Publishing permission probe could not connect to GitHub')
    except RuntimeError as error:
        sys.exit(str(error))
