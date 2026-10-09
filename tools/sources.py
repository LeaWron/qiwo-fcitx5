#!/usr/bin/env python3
"""Fetch pinned sibling repositories, or verify a release source checkout."""
import argparse
import json
from pathlib import Path
import subprocess
import tomllib


def git(path, *args):
    return subprocess.check_output(['git', '-C', str(path), *args], text=True).strip()


def entries(repo):
    return json.loads((repo / 'sources.lock.json').read_text())['repositories']


def verify(repo):
    for item in entries(repo):
        path = repo.parent / item['path']
        if git(path, 'rev-parse', 'HEAD') != item['commit']:
            raise RuntimeError(f'{path}: revision differs from sources.lock.json')
        if git(path, 'status', '--porcelain', '--untracked-files=all'):
            raise RuntimeError(f'{path}: release sources must be clean')
        if item['path'] == 'qiwo-companion':
            version = tomllib.loads((path / 'src-tauri/Cargo.toml').read_text())['package']['version']
            ui_version = json.loads((path / 'src-tauri/tauri.conf.json').read_text())['version']
            if item.get('release') != 'companion-v' + version or ui_version != version:
                raise RuntimeError('Companion source version differs from pinned shared release')
        if item.get('submodules'):
            states = git(path, 'submodule', 'status', '--recursive').splitlines()
            # check_output.strip() strips the first space, but not a + or -.
            if any(line.startswith(('-', '+', 'U')) for line in states):
                raise RuntimeError(f'{path}: submodules differ from the committed revisions')
    print('Pinned source revisions and working trees verified')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify', action='store_true')
    args = parser.parse_args()
    repo = Path(__file__).resolve().parents[1]
    if not args.verify:
        for item in entries(repo):
            path = repo.parent / item['path']
            if not path.exists():
                subprocess.run(['git', 'clone', '--no-checkout', item['url'], str(path)], check=True)
                subprocess.run(['git', '-C', str(path), 'checkout', '--detach', item['commit']], check=True)
                if item.get('submodules'):
                    subprocess.run(['git', '-C', str(path), 'submodule', 'update', '--init', '--recursive'], check=True)
            # Existing directories are never reset or switched by this helper.
    verify(repo)


if __name__ == '__main__':
    main()
