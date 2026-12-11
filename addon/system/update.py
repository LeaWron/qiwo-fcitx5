#!/usr/bin/python3
"""Public Fcitx5 release updates; installation and restart run as the desktop user."""
import argparse
import ast
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
import uuid

REPOSITORY = 'LeaWron/qiwo-releases'
API = 'https://api.github.com/repos/' + REPOSITORY + '/releases'
VERSION = re.compile(r'(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\Z')
SHA256 = re.compile(r'sha256:([0-9a-f]{64})\Z')
MAX_PACKAGE = 256 * 1024 * 1024


class UpdateError(Exception):
    pass


def version(value):
    if not isinstance(value, str) or not VERSION.fullmatch(value):
        raise UpdateError('更新版本号无效')
    return tuple(map(int, value.split('.')))


def release_asset(release, target):
    version(target)
    tag = 'fcitx5-v' + target
    if not isinstance(release, dict) or release.get('tag_name') != tag or release.get('draft') is not False or release.get('prerelease') is not False:
        raise UpdateError('该版本不是 Fcitx5 正式发布')
    name = 'qiwo-fcitx5_' + target + '_amd64.deb'
    entries = release.get('assets', [])
    if not isinstance(entries, list):
        raise UpdateError('发布附件格式无效')
    assets = [a for a in entries if isinstance(a, dict) and a.get('name') == name]
    if len(assets) != 1:
        raise UpdateError('发布中缺少唯一的 amd64 安装包')
    asset = assets[0]
    expected_url = 'https://github.com/' + REPOSITORY + '/releases/download/' + tag + '/' + name
    digest = SHA256.fullmatch(asset.get('digest') or '')
    size = asset.get('size')
    if asset.get('browser_download_url') != expected_url or not digest:
        raise UpdateError('发布包地址或 SHA-256 校验信息无效')
    if not isinstance(size, int) or not 1024 <= size <= MAX_PACKAGE:
        raise UpdateError('发布包大小无效')
    return {'name': name, 'url': expected_url, 'digest': digest[1], 'size': size}


class Network:
    def open(self, url):
        return urllib.request.urlopen(urllib.request.Request(url, headers={
            'User-Agent': 'Qiwo-Fcitx5-Updater', 'Accept': 'application/vnd.github+json'}), timeout=30)

    def json(self, url):
        with self.open(url) as response:
            body = response.read(8 * 1024 * 1024 + 1)
        if len(body) > 8 * 1024 * 1024:
            raise UpdateError('发布信息过大')
        try:
            return json.loads(body)
        except (ValueError, UnicodeDecodeError) as error:
            raise UpdateError('发布信息无法解析') from error

    def latest(self):
        releases = []
        for page in range(1, 11):
            records = self.json(API + '?per_page=100&page=' + str(page))
            if not isinstance(records, list):
                raise UpdateError('发布列表格式无效')
            for release in records:
                if not isinstance(release, dict):
                    raise UpdateError('发布列表格式无效')
                tag = release.get('tag_name', '')
                if not isinstance(tag, str):
                    continue
                candidate = tag.removeprefix('fcitx5-v') if tag.startswith('fcitx5-v') else ''
                if VERSION.fullmatch(candidate) and release.get('draft') is False and release.get('prerelease') is False:
                    releases.append((version(candidate), candidate, release))
            if len(records) < 100:
                return max(releases, key=lambda r: r[0])[1:] if releases else None
        raise UpdateError('发布记录超过检查范围，请打开下载页确认')

    def download(self, asset, path, progress):
        digest = hashlib.sha256()
        count = 0
        deadline = time.monotonic() + 600
        with self.open(asset['url']) as response, path.open('xb') as handle:
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                count += len(chunk)
                if count > asset['size'] or time.monotonic() > deadline:
                    raise UpdateError('下载大小异常或下载超时')
                handle.write(chunk)
                digest.update(chunk)
                progress(count, asset['size'])
            handle.flush()
            os.fsync(handle.fileno())
        if count != asset['size'] or digest.hexdigest() != asset['digest']:
            raise UpdateError('安装包校验失败，未执行安装')


class System:
    def command(self, args):
        env = dict(os.environ, LC_ALL='C')
        result = subprocess.run(args, env=env, text=True, capture_output=True,
                                timeout=5 if Path(args[0]).name == 'gdbus' else 90)
        if result.returncode:
            raise UpdateError('系统命令未完成：' + Path(args[0]).name)
        return result.stdout.strip()

    def installed(self):
        value = self.command(['/usr/bin/dpkg-query', '-W', '-f=${db:Status-Abbrev}\n${Version}', 'qiwo-fcitx5']).splitlines()
        if len(value) != 2 or value[0].strip() != 'ii':
            raise UpdateError('未检测到正式安装的齐我 Fcitx5')
        return value[1]

    def newer(self, target, current):
        return subprocess.run(['/usr/bin/dpkg', '--compare-versions', target, 'gt', current],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0

    def supported(self):
        data = {}
        for line in Path('/etc/os-release').read_text().splitlines():
            if '=' in line:
                key, value = line.split('=', 1)
                data[key] = value.strip('"')
        session_bus = 'unix:path=/run/user/' + str(os.getuid()) + '/bus'
        return (os.environ.get('DBUS_SESSION_BUS_ADDRESS', session_bus).split(',')[0] == session_bus
                and data.get('ID') == 'ubuntu' and data.get('VERSION_ID') == '26.04'
                and self.command(['/usr/bin/dpkg', '--print-architecture']) == 'amd64'
                and os.environ.get('XDG_SESSION_TYPE') == 'x11')

    def call(self, destination, path, interface, method, *args):
        text = self.command(['/usr/bin/gdbus', 'call', '--session', '--dest', destination,
                             '--object-path', path, '--method', interface + '.' + method, *args])
        if text in ('(true,)', '(false,)'):
            return text == '(true,)'
        if text.startswith('(uint32 '):
            return int(re.fullmatch(r'\(uint32 (\d+),\)', text)[1])
        reply = ast.literal_eval(text)
        return reply[0] if reply else None

    def engine(self):
        owner = self.call('org.freedesktop.DBus', '/org/freedesktop/DBus', 'org.freedesktop.DBus',
                          'GetNameOwner', 'org.fcitx.Fcitx5')
        pid = self.call('org.freedesktop.DBus', '/org/freedesktop/DBus', 'org.freedesktop.DBus',
                        'GetConnectionUnixProcessID', owner)
        if Path(f'/proc/{pid}/exe').resolve() != Path('/usr/bin/fcitx5') or Path(f'/proc/{pid}').stat().st_uid != os.getuid():
            raise UpdateError('当前实例不是本用户的系统 Fcitx5')
        if '/usr/lib/x86_64-linux-gnu/fcitx5/librime.so' not in Path(f'/proc/{pid}/maps').read_text():
            raise UpdateError('当前实例未加载系统齐我输入模块')
        info = self.call(owner, '/rime', 'org.fcitx.Fcitx.Rime1', 'GetQiwoCompanionInfo')
        user = Path(os.environ.get('XDG_DATA_HOME', Path.home() / '.local/share')) / 'fcitx5/rime'
        config = Path(os.environ.get('XDG_CONFIG_HOME', Path.home() / '.config')) / 'fcitx5/conf/qiwo-webdav.json'
        if len(info) != 5 or info[0] != 'qiwo-fcitx5-v1' or Path(info[1]).resolve() != user.resolve() or Path(info[2]).resolve() != config.resolve():
            raise UpdateError('此实例使用隔离目录，不能安装系统更新')
        status = self.call(owner, '/rime', 'org.fcitx.Fcitx.Rime1', 'GetWebDavSyncStatus')
        if status not in ('idle', 'succeeded', 'failed', 'cancelled'):
            raise UpdateError('请等待同步、部署或内容管理完成后再更新')
        return {'owner': owner, 'pid': pid, 'user': user, 'config': config, 'device_id': info[3]}

    def validate_package(self, path, target):
        expected = ('qiwo-fcitx5', target, 'amd64')
        for field, value in zip(('Package', 'Version', 'Architecture'), expected):
            if self.command(['/usr/bin/dpkg-deb', '-f', str(path), field]) != value:
                raise UpdateError('安装包的名称、版本或架构不匹配')
        self.command(['/usr/bin/apt-get', '--simulate', '--no-remove', '--no-install-recommends', 'install', str(path)])

    def reserve(self, engine):
        result = self.call(engine['owner'], '/rime', 'org.fcitx.Fcitx.Rime1', 'BeginQiwoUpdate')
        if result != 'ready':
            raise UpdateError('请完成当前输入，并等待同步或部署结束后再更新')

    def stop(self, engine):
        self.call(engine['owner'], '/controller', 'org.fcitx.Fcitx.Controller1', 'Exit')
        deadline = time.monotonic() + 60
        while Path(f"/proc/{engine['pid']}").exists():
            if time.monotonic() > deadline:
                raise UpdateError('输入法尚未完全退出，未执行安装')
            time.sleep(.1)

    def release(self, engine):
        try:
            self.call(engine['owner'], '/rime', 'org.fcitx.Fcitx.Rime1', 'EndQiwoUpdate')
        except (UpdateError, ValueError, OSError, subprocess.SubprocessError):
            pass

    def install(self, path, log):
        with log.open('ab') as output:
            result = subprocess.run(['/usr/bin/pkexec', '/usr/bin/apt-get', '--no-remove',
                '--no-install-recommends', '-y', 'install', str(path)], stdout=output, stderr=output)
        if result.returncode:
            raise UpdateError('安装被取消或未完成')

    def restore(self, log):
        with log.open('ab') as output:
            result = subprocess.run(['/usr/bin/qiwo-fcitx5-setup', 'enable'], stdout=output, stderr=output)
        if result.returncode:
            raise UpdateError('输入法恢复失败，请运行 qiwo-fcitx5-setup enable；词库备份已保留')
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            try:
                owner = self.call('org.freedesktop.DBus', '/org/freedesktop/DBus', 'org.freedesktop.DBus',
                                  'GetNameOwner', 'org.fcitx.Fcitx5')
                if self.call(owner, '/rime', 'org.fcitx.Fcitx.Rime1', 'QiwoUpdateReady'):
                    info = self.call(owner, '/rime', 'org.fcitx.Fcitx.Rime1', 'GetQiwoCompanionInfo')
                    return {'user': Path(info[1]), 'device_id': info[3]}
            except (UpdateError, ValueError):
                pass
            time.sleep(.5)
        raise UpdateError('输入法仍在部署，请稍后重新打开助手；词库备份已保留')


def fingerprints(root):
    result = {}
    for directory, dirs, files in os.walk(root, followlinks=False):
        for name in dirs + files:
            path = Path(directory) / name
            relative = str(path.relative_to(root))
            if path.is_symlink():
                result[relative] = ['link', os.readlink(path)]
            elif path.is_file():
                result[relative] = ['file', hashlib.sha256(path.read_bytes()).hexdigest()]
    return result


class Updater:
    def __init__(self, state=None, system=None, network=None):
        self.state = Path(state or Path(os.environ.get('XDG_STATE_HOME', Path.home() / '.local/state')) / 'qiwo-fcitx5/updater')
        self.system = system or System()
        self.network = network or Network()
        self.record = {}

    def status(self):
        path = self.state / 'status.json'
        if not path.exists():
            return {'ok': True, 'state': 'idle', 'text': '', 'restartRequired': False}
        if path.is_symlink() or path.stat().st_size > 65536 or path.stat().st_uid != os.getuid() or path.stat().st_mode & 0o077:
            raise UpdateError('更新状态文件权限或格式无效')
        return json.loads(path.read_text())

    def local(self):
        return {'ok': True, 'packageVersion': self.system.installed(), 'supported': self.system.supported()}

    def check(self):
        current = self.system.installed()
        latest = self.network.latest()
        if latest is None:
            return {'ok': True, 'text': '齐我 Fcitx5：' + current + '；暂无正式发布', 'canInstall': False}
        target, release = latest
        newer = self.system.newer(target, current)
        text = '齐我 Fcitx5：发现新版本 ' + target + '（当前 ' + current + '）' if newer else '齐我 Fcitx5：已是最新（' + current + '）'
        available = False
        if newer:
            if self.system.supported():
                try:
                    release_asset(release, target)
                    available = True
                except UpdateError as error:
                    text += '\n' + str(error)
            else:
                text += '\n应用内安装目前支持 Ubuntu 26.04 amd64 / X11'
        return {'ok': True, 'text': text, 'canInstall': available,
                'imeVersion': target if available else None,
                'url': 'https://github.com/' + REPOSITORY + '/releases/tag/fcitx5-v' + target if newer else None}

    def write(self, state, text, **extra):
        self.record.update(state=state, text=text, **extra)
        with tempfile.NamedTemporaryFile(mode='w', dir=self.state, delete=False) as handle:
            json.dump(self.record, handle, ensure_ascii=False)
            pending = Path(handle.name)
        pending.chmod(0o600)
        os.replace(pending, self.state / 'status.json')

    def install(self, target):
        version(target)
        if not self.system.supported():
            raise UpdateError('应用内安装目前支持 Ubuntu 26.04 amd64 / X11')
        if self.state.is_symlink():
            raise UpdateError('更新状态目录不能是符号链接')
        self.state.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.state.chmod(0o700)
        fd = os.open(self.state / 'update.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as error:
                raise UpdateError('已有更新任务正在进行') from error
            return self._install(target)
        finally:
            os.close(fd)

    def _install(self, target):
        self.record = {'ok': False, 'version': target, 'startedAt': int(time.time() * 1000), 'restartRequired': False}
        engine = None
        reserved = False
        stop_attempted = False
        restored = False
        error = None
        log = self.state / ('update-' + uuid.uuid4().hex + '.log')
        log.touch(mode=0o600)
        try:
            self.write('checking', '正在核对更新版本…')
            if not self.system.newer(target, self.system.installed()):
                raise UpdateError('本机已安装该版本或更高版本，未执行安装')
            engine = self.system.engine()
            release = self.network.json(API + '/tags/fcitx5-v' + target)
            asset = release_asset(release, target)
            with tempfile.TemporaryDirectory(prefix='download-', dir=self.state) as directory:
                package = Path(directory) / asset['name']
                self.write('downloading', '正在下载安装包…')
                self.network.download(asset, package, lambda done, total:
                    self.write('downloading', '正在下载安装包：' + str(done * 100 // total) + '%', downloaded=done, total=total))
                self.write('verifying', '校验通过，正在检查安装条件…')
                self.system.validate_package(package, target)
                if not self.system.newer(target, self.system.installed()):
                    raise UpdateError('本机版本已变化，请重新检查更新')
                engine = self.system.engine()
                self.system.reserve(engine)
                reserved = True
                self.write('preparing', '正在等待输入法完全退出…')
                stop_attempted = True
                self.system.stop(engine)
                self.record['restartRequired'] = True
                self.write('backing-up', '正在备份词库与配置…')
                backup = Path(directory) / 'backup'
                backup.mkdir(mode=0o700)
                shutil.copytree(engine['user'], backup / 'rime', symlinks=True)
                before = fingerprints(engine['user'])
                if before != fingerprints(backup / 'rime'):
                    raise UpdateError('词库备份校验失败，未执行安装')
                config = engine['config']
                config_bytes = None
                config_mode = None
                if config.exists():
                    if config.is_symlink():
                        raise UpdateError('同步配置是符号链接，未执行安装')
                    config_bytes = config.read_bytes()
                    config_mode = config.stat().st_mode & 0o777
                    shutil.copy2(config, backup / 'qiwo-webdav.json')
                    (backup / 'qiwo-webdav.json').chmod(0o600)
                backup = backup.rename(self.state / ('backup-' + uuid.uuid4().hex))
                self.record['backup'] = str(backup)
                history = []
                for path in self.state.glob('backup-*'):
                    if (path != backup and re.fullmatch(r'backup-[0-9a-f]{32}', path.name)
                            and not path.is_symlink() and path.is_dir()):
                        history.append((path.stat().st_mtime_ns, path))
                for _, expired in sorted(history, reverse=True)[2:]:
                    shutil.rmtree(expired)
                self.write('installing', '正在安装更新，请完成系统授权…')
                self.system.install(package, log)
                if self.system.installed() != target:
                    raise UpdateError('安装后的版本不匹配，词库备份已保留')
                if fingerprints(engine['user']) != before or (config_bytes is not None and
                    (config.read_bytes() != config_bytes or config.stat().st_mode & 0o777 != config_mode)):
                    raise UpdateError('安装期间用户数据发生变化，词库备份已保留')
        except FileNotFoundError as failure:
            error = '更新所需的文件或程序不存在：' + str(failure.filename or failure)
        except (UpdateError, OSError, ValueError, urllib.error.URLError, subprocess.SubprocessError) as failure:
            error = str(failure) if isinstance(failure, UpdateError) else '网络或系统操作失败，请重新检查更新'
        finally:
            if reserved:
                self.system.release(engine)
            if stop_attempted:
                self.record['restartRequired'] = True
                self.write('restoring', '正在恢复输入法…')
                try:
                    identity = self.system.restore(log)
                    if identity['user'].resolve() != engine['user'].resolve() or identity['device_id'] != engine['device_id']:
                        raise UpdateError('恢复后的数据目录或设备 ID 不匹配')
                    restored = True
                except (UpdateError, OSError, subprocess.SubprocessError):
                    error = '输入法恢复失败，请运行 qiwo-fcitx5-setup enable；词库备份已保留'
        if error:
            if restored:
                error += '；输入法已恢复'
            self.write('failed', error, ok=False)
        else:
            self.write('succeeded', '已更新到 ' + target + '，输入法已恢复，正在重新打开助手…', ok=True)
        return self.record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('local', 'check', 'install', 'status'))
    parser.add_argument('--version')
    args = parser.parse_args()
    if os.getuid() == 0:
        raise SystemExit('请以桌面用户运行更新程序')
    try:
        updater = Updater()
        if args.command == 'install':
            result = updater.install(args.version)
        else:
            result = getattr(updater, args.command)()
    except (UpdateError, OSError, ValueError, urllib.error.URLError, subprocess.SubprocessError) as error:
        result = {'ok': False, 'text': str(error) if isinstance(error, UpdateError) else '更新检查失败，请检查网络或系统安装状态', 'restartRequired': False}
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result.get('ok') else 1


if __name__ == '__main__':
    raise SystemExit(main())
