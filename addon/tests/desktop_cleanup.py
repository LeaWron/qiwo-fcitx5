#!/usr/bin/env python3
"""Original-directory cleanup through the real assistant commands and native gate."""
import ast
import fcntl
import hashlib
import http.server
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
from urllib.parse import unquote, quote
from xml.sax.saxutils import escape

ADDON=Path(__file__).resolve().parents[1]
OUTPUT=ADDON.parents[1]/'local-artifacts/qiwo-fcitx5-companion'
os.environ['QIWO_FCITX5_ARTIFACTS']=str(OUTPUT)
from desktop_sync import main, wait_until, manifest

class Dav(http.server.BaseHTTPRequestHandler):
    files={};directories=set();requests=[];lock=threading.Lock()
    pause=False;entered=threading.Event();gate=threading.Event()
    def log_message(self,*_):pass
    def handle_request(self):
        path=unquote(self.path).removeprefix('/dav').lstrip('/')
        if self.command=='GET' and path=='.qiwo-sync-manifest.json' and type(self).pause:
            type(self).entered.set();type(self).gate.wait(30)
        body=self.rfile.read(int(self.headers.get('Content-Length',0))) if self.command=='PUT' else b''
        with self.lock:
            self.requests.append((self.command,path))
            for name in self.files:
                self.directories.update('/'.join(name.split('/')[:i]) for i in range(1,len(name.split('/'))))
            current=self.files.get(path)
            if self.command=='PUT':self.files[path]=body;code,data=204,b''
            elif self.command=='DELETE':
                if path.endswith('/'):
                    assert not any(p.startswith(path) for p in self.files), 'directory is not empty'
                    assert not any(p.startswith(path) for p in self.directories), 'nested directory is not empty'
                    self.directories.discard(path.rstrip('/'))
                else:self.files.pop(path,None)
                code,data=204,b'' 
            elif self.command=='MKCOL':self.directories.add(path.rstrip('/'));code,data=201,b''
            elif self.command=='PROPFIND' and path.rstrip('/') and path.rstrip('/') not in self.directories:code,data=404,b''
            elif self.command=='PROPFIND':
                folder=path.rstrip('/');prefix=folder+'/' if folder else '';children={folder:None}
                for name,content in self.files.items():
                    if not name.startswith(prefix):continue
                    rest=name[len(prefix):];part=rest.split('/')[0]
                    children[prefix+part]=None if '/' in rest else len(content)
                for directory in self.directories:
                    if directory.startswith(prefix) and directory != folder:
                        rest=directory[len(prefix):]
                        if '/' not in rest:children[directory]=None
                parts=[]
                for name,size in children.items():
                    href='/dav/'+quote(name)+('/' if size is None and name else '')
                    kind='<d:collection/>' if size is None else ''
                    length='' if size is None else f'<d:getcontentlength>{size}</d:getcontentlength>'
                    parts.append(f'<d:response><d:href>{escape(href)}</d:href><d:propstat><d:prop><d:resourcetype>{kind}</d:resourcetype>{length}</d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response>')
                code,data=207,('<d:multistatus xmlns:d="DAV:">'+''.join(parts)+'</d:multistatus>').encode()
            else:code,data=(404,b'') if current is None else (200,current)
        self.send_response(code);self.send_header('Content-Length',str(len(data)))
        if current is not None:self.send_header('ETag',hashlib.sha256(current).hexdigest())
        self.end_headers();self.wfile.write(data)
    do_GET=do_PUT=do_MKCOL=do_PROPFIND=do_DELETE=handle_request

def exercise(env,xdo,snapshot,english):
    profile=OUTPUT/'trial-autotest';session=json.loads((profile/'session.json').read_text());busenv=dict(env,DBUS_SESSION_BUS_ADDRESS=session['bus'])
    user=profile/'data/fcitx5/rime';config=profile/'config/fcitx5/conf/qiwo-webdav.json'
    def call(method,*args):
        result=subprocess.check_output(['gdbus','call','--session','--dest','org.fcitx.Fcitx5','--object-path','/rime','--method','org.fcitx.Fcitx.Rime1.'+method,*args],env=busenv,text=True,timeout=5)
        return ast.literal_eval(result)[0]
    def wait():
        wait_until(lambda:call('GetWebDavSyncStatus') in ('succeeded','failed','cancelled'),'native task did not finish',120)
        return call('GetWebDavSyncStatus')
    config.write_text(json.dumps({'enabled':True,'remoteUrl':DAV_URL}));config.chmod(0o600)
    old='sync/old-device/rime_frost.userdb.txt'
    data=b'# Rime user dictionary\n#@/db_name\trime_frost\n#@/db_type\tuserdb\n#@/user_id\told-device\n'
    Dav.files[old]=data;Dav.files['default.custom.yaml']=b'patch: {}\n';Dav.files['.qiwo-sync-manifest.json']=manifest(dict(Dav.files))
    assert call('StartWebDavSync')=='started';assert wait()=='succeeded',call('GetWebDavSyncError')
    assert (user/old).exists()
    appenv=dict(busenv,QIWO_CLEANUP_TEST_PROFILE=str(profile));appenv.pop('LD_LIBRARY_PATH',None);appenv.pop('LD_PRELOAD',None)
    subprocess.run([os.environ['QIWO_CLEANUP_HELPER_HARNESS'],'--ignored','--exact','cleanup::tests::private_instance_cleanup','--nocapture'],env=appenv,timeout=180,check=True)
    assert old not in Dav.files and not (user/old).parent.exists()
    assert "sync/old-device" not in Dav.directories
    assert not (user/'.qiwo-sync/managed-v2.json').exists();assert not any('qiwo-managed' in p for _,p in Dav.requests)
    # Simulate another offline cache returning: native preflight must clear it
    # before its first Rime export/import; it must not republish the old device.
    (user/old).parent.mkdir(exist_ok=True);(user/old).write_bytes(data)
    Dav.pause=True;Dav.entered.clear();Dav.gate.clear()
    assert call('StartWebDavSync')=='started';assert Dav.entered.wait(5)
    assert call('StartManagedSyncTask','a'*64)=='busy'
    with (user/'.qiwo-sync/native-managed.lock').open('rb') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:pass
        else:raise AssertionError('native cleanup/sync task lost its gate')
    Dav.pause=False;Dav.gate.set();assert wait()=='succeeded',call('GetWebDavSyncError')
    assert old not in Dav.files and not (user/old).exists()
    # The actual old device may publish its retained local snapshot using the
    # same identity; no enrollment, retirement record or migration is needed.
    with tempfile.TemporaryDirectory(prefix='qiwo-returning-device-') as folder:
        returning=Path(folder);(returning/old).parent.mkdir(parents=True);(returning/old).write_bytes(data)
        subprocess.run([str(OUTPUT/'install/libexec/qiwo-rime-sync'),'sync-configured','--frontend','fcitx5-rime','--rime-user-dir',str(returning),'--device-id','old-device','--config',str(config),'--native-managed'],env=busenv,timeout=60,check=True,capture_output=True)
    assert old in Dav.files
    assert call('StartWebDavSync')=='started';assert wait()=='succeeded',call('GetWebDavSyncError');assert (user/old).read_bytes()==data
    assert not any('qiwo-managed' in p for _,p in Dav.requests)
    print('PASS: real assistant preview/confirmation/native cleanup, backups, no migration, native cache pruning, same-ID return and normal resync',flush=True)

if __name__=='__main__':
    profile=OUTPUT/'trial-autotest'
    if (profile/'session.json').exists():raise RuntimeError('Close only the dedicated test instance first')
    if profile.exists():shutil.rmtree(profile)
    server=http.server.ThreadingHTTPServer(('127.0.0.1',0),Dav);DAV_URL=f'http://127.0.0.1:{server.server_port}/dav'
    worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
    try:main(after_input=exercise,modes=(False,))
    finally:
        Dav.gate.set();server.shutdown();server.server_close();worker.join()
        if profile.exists() and not (profile/'session.json').exists():shutil.rmtree(profile)
