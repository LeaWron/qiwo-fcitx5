#!/usr/bin/env python3
"""Native Rime management integration on a disposable bus and loopback WebDAV."""
import ast
import fcntl
import hashlib
import http.server
import json
import os
from pathlib import Path
import subprocess
import shutil
import threading
import uuid
from urllib.parse import unquote, quote
from xml.sax.saxutils import escape

COMPAT=os.environ.get('QIWO_MANAGED_COMPAT')=='1'
ADDON=Path(__file__).resolve().parents[1]
OUTPUT=ADDON.parents[1]/'local-artifacts/qiwo-fcitx5-companion'
os.environ['QIWO_FCITX5_ARTIFACTS']=str(OUTPUT)
from desktop_sync import main, wait_until

def encoded(value):return json.dumps(value,ensure_ascii=False,separators=(',',':')).encode()
def digest(value):return hashlib.sha256(encoded(value)).hexdigest()
def ref(data):return {'sha256':hashlib.sha256(data).hexdigest(),'size':len(data)}
class Dav(http.server.BaseHTTPRequestHandler):
    files={};requests=[];lock=threading.Lock()
    pause_state=False;entered=threading.Event();gate=threading.Event()
    def log_message(self,*_):pass
    def handle_request(self):
        path=unquote(self.path).removeprefix('/dav').lstrip('/')
        if self.command=='GET' and path=='.qiwo-managed-v2/state.json' and type(self).pause_state:
            type(self).entered.set();type(self).gate.wait(30)
        body=self.rfile.read(int(self.headers.get('Content-Length',0))) if self.command=='PUT' else b''
        with self.lock:
            self.requests.append((self.command,path))
            current=self.files.get(path);etag=(hashlib.sha256(current).hexdigest() if COMPAT else '"'+hashlib.sha256(current).hexdigest()+'"') if current is not None else ''
            if self.command=='PUT':
                if (not COMPAT and self.headers.get('If-None-Match')=='*' and current is not None) or (self.headers.get('If-Match') is not None and self.headers['If-Match']!=etag):code,data=412,b''
                else:self.files[path]=body;code,data=(204 if current is not None else 201),b''
            elif self.command=='MOVE':
                from urllib.parse import urlsplit
                target=unquote(urlsplit(self.headers['Destination']).path).removeprefix('/dav').lstrip('/')
                assert self.headers.get('Overwrite')=='F'
                if target in self.files:code,data=409,b''
                elif current is None:code,data=404,b''
                else:self.files[target]=current;del self.files[path];code,data=201,b''
            elif self.command=='MKCOL':code,data=201,b''
            elif self.command=='PROPFIND':
                folder=path.rstrip('/')
                prefix=folder+'/' if folder else ''
                children={folder:None}
                for name,content in self.files.items():
                    if not name.startswith(prefix):continue
                    rest=name[len(prefix):];part=rest.split('/')[0]
                    children[prefix+part]=None if '/' in rest else len(content)
                parts=[]
                for name,size in children.items():
                    href='/dav/'+quote(name)+('/' if size is None and name else '')
                    kind='<d:collection/>' if size is None else ''
                    length='' if size is None else f'<d:getcontentlength>{size}</d:getcontentlength>'
                    parts.append(f'<d:response><d:href>{escape(href)}</d:href><d:propstat><d:prop><d:resourcetype>{kind}</d:resourcetype>{length}</d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response>')
                code,data=207,('<d:multistatus xmlns:d="DAV:">'+''.join(parts)+'</d:multistatus>').encode()
            else:code,data=(404,b'') if current is None else (200,current)
        self.send_response(code);self.send_header('Content-Length',str(len(data)))
        if etag:self.send_header('ETag',etag)
        self.end_headers();self.wfile.write(data)
    do_GET=do_PUT=do_MKCOL=do_PROPFIND=do_MOVE=handle_request

def exercise(env,xdo,snapshot,english):
    profile=OUTPUT/'trial-autotest';session=json.loads((profile/'session.json').read_text());busenv=dict(env,DBUS_SESSION_BUS_ADDRESS=session['bus'])
    user=profile/'data/fcitx5/rime';config=profile/'config/fcitx5/conf/qiwo-webdav.json'
    def call(method,*args):
        output=subprocess.check_output(['gdbus','call','--session','--dest','org.fcitx.Fcitx5','--object-path','/rime','--method','org.fcitx.Fcitx.Rime1.'+method,*args],env=busenv,text=True,timeout=5)
        return ast.literal_eval(output)[0]
    def wait():
        wait_until(lambda:call('GetWebDavSyncStatus') in ('succeeded','failed','cancelled'),'native task did not finish',120)
        return call('GetWebDavSyncStatus')
    assert call('ManagedSyncCapability')=='qiwo-managed-v3-fcitx5-1'
    actor=call('GetQiwoCompanionInfo')[3]
    old_app=os.environ.get('QIWO_OLD_MANAGED_APP_HARNESS')
    if old_app:
        old_env=dict(busenv,QIWO_MANAGED_TEST_PROFILE=str(profile))
        old_env.pop('LD_LIBRARY_PATH',None);old_env.pop('LD_PRELOAD',None)
        result=subprocess.run([old_app,'--ignored','--exact','managed::tests::private_instance_management','--nocapture'],env=old_env,capture_output=True,timeout=30)
        assert result.returncode!=0 and '此实例尚不支持管理'.encode() in result.stderr,'old assistant did not reject the new native capability'
    config.write_bytes(encoded({'enabled':True,'remoteUrl':DAV_URL}));config.chmod(0o600)
    (user/'custom_phrase.txt').write_text('本机管理测试\tzzlocal\t1\n')
    assert call('StartWebDavSync')=='started';assert wait()=='succeeded',call('GetWebDavSyncError')
    Dav.files['sync/old-device/rime_frost.userdb.txt']=b'# Rime user dictionary\n#@/db_name\trime_frost\n#@/db_type\tuserdb\n#@/user_id\told-device\n'
    Dav.files['default.custom.yaml']=b'patch: {}\n'
    legacy={p:b for p,b in Dav.files.items() if not p.startswith('.') and not p.endswith(('user.yaml','installation.yaml','qiwo-corrector-debug.txt'))}
    before=dict(Dav.files)
    def run_job(job):
        task_id=uuid.uuid4().hex+uuid.uuid4().hex
        folder=user/'.qiwo-sync/managed-requests';folder.mkdir(exist_ok=True)
        request=folder/(task_id+'.json');request.write_bytes(encoded(job));request.chmod(0o600)
        assert call('StartManagedSyncTask',task_id)=='started'
        state=wait();result=json.loads((folder/(task_id+'.result.json')).read_text())
        assert state=='succeeded' and result['ok'],result
        return task_id
    migration_id=uuid.uuid4().hex
    migration={'transportProfile':'jianguoyun-opaque-cas-move-v1' if COMPAT else 'standard-cas-v2','operationId':migration_id,'actor':actor,'endpoint':digest([DAV_URL+'/.qiwo-managed-v2/state.json','']),'files':{p:ref(legacy[p]) for p in sorted(legacy)},'excluded':[]}
    harness=None if COMPAT else os.environ.get('QIWO_MANAGED_HELPER_HARNESS')
    if harness:
        appenv=dict(busenv,QIWO_MANAGED_TEST_PROFILE=str(profile))
        appenv.pop('LD_LIBRARY_PATH',None);appenv.pop('LD_PRELOAD',None)
        subprocess.run([harness,'--ignored','--exact','managed::tests::private_instance_management','--nocapture'],env=appenv,timeout=180,check=True)
    else:run_job({'action':'migrate','plan':migration})
    assert (user/'.qiwo-sync/managed-v2.json').exists()
    if COMPAT:
        assert json.loads(Dav.files['.qiwo-managed-v2/state.json'])['protocolVersion']==3
        old=os.environ.get('QIWO_OLD_MANAGED_HELPER')
        if old:
            start=len(Dav.requests)
            result=subprocess.run([old,'sync-configured','--frontend','fcitx5-rime','--rime-user-dir',str(user),'--device-id',actor,'--config',str(config),'--native-managed'],env=busenv,capture_output=True,timeout=20)
            assert result.returncode==4,'old helper did not reject v3 through its sync guard'
            assert len(Dav.requests)==start,'old helper accessed the network after reading incompatible enrollment'

    assert all(Dav.files[p]==b for p,b in before.items()),'legacy content changed during migration'
    def state():return json.loads(Dav.files['.qiwo-managed-v2/state.json'])
    def cleanup(selection,paths):
        observed=state()
        plan={'operationId':uuid.uuid4().hex,'actor':actor,'selection':selection,'stateDigest':digest(observed),'files':{p:observed['files'][p] for p in sorted(paths)}}
        run_job({'action':'cleanup','plan':plan});return plan
    retired=cleanup({'kind':'retire-device','deviceId':'old-device'},['sync/old-device/rime_frost.userdb.txt'])
    assert not (user/'sync/old-device/rime_frost.userdb.txt').exists()
    # Reintroduce a stale file to reproduce an old client/offline replica.
    zombie=user/'sync/old-device/rime_frost.userdb.txt';zombie.parent.mkdir(exist_ok=True);zombie.write_bytes(legacy['sync/old-device/rime_frost.userdb.txt'])
    assert call('StartWebDavSync')=='started';assert wait()=='succeeded',call('GetWebDavSyncError')
    assert not zombie.exists();assert not any(p.startswith('sync/old-device/') for p in state()['files'])
    observed=state();batch=observed['trash'][retired['operationId']]
    restore={'operationId':uuid.uuid4().hex,'actor':actor,'selection':{'kind':'restore','batchId':retired['operationId']},'stateDigest':digest(observed),'files':batch['files']}
    run_job({'action':'cleanup','plan':restore});assert zombie.read_bytes()==legacy['sync/old-device/rime_frost.userdb.txt']
    assert call('ChangeQiwoDeviceId','new-device')=='managed-identity-fixed'
    # The worker inherits the native lock; another instance cannot enter while
    # this process is blocked in network preflight (including after a host crash).
    Dav.pause_state=True;Dav.entered.clear();Dav.gate.clear()
    assert call('StartWebDavSync')=='started';assert Dav.entered.wait(5)
    with (user/'.qiwo-sync/native-managed.lock').open('rb') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:pass
        else:raise AssertionError('native task lost its filesystem gate')
    children={int(pid) for task in Path(f"/proc/{session['fcitx5']}/task").glob('*/children') for pid in task.read_text().split()}
    assert any(Path(f'/proc/{pid}/fd/198').exists() and os.readlink(f'/proc/{pid}/fd/198').endswith('native-managed.lock') for pid in children)
    assert call('StartManagedSyncTask','a'*64)=='busy'
    Dav.pause_state=False;Dav.gate.set();assert wait()=='succeeded'
    # A missing state cannot fall back to publishing a v1 manifest.
    managed_state=Dav.files.pop('.qiwo-managed-v2/state.json');start=len(Dav.requests)
    assert call('StartWebDavSync')=='started';assert wait()=='failed'
    assert all(method=='GET' for method,_ in Dav.requests[start:]),Dav.requests[start:]
    Dav.files['.qiwo-managed-v2/state.json']=managed_state
    assert all(Dav.files[p]==b for p,b in before.items()),'managed sync modified legacy namespace'
    print('PASS: real fcitx/Rime migration, cleanup, zombie quarantine before native import, restore, identity guard, and no legacy fallback',flush=True)

if __name__=='__main__':
    server=http.server.ThreadingHTTPServer(('127.0.0.1',0),Dav);DAV_URL=f'http://127.0.0.1:{server.server_port}/dav'
    worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
    config=OUTPUT/'trial-autotest/config/fcitx5/conf/qiwo-webdav.json'
    if config.exists():raise RuntimeError('Refusing to overwrite existing test config')
    profile=OUTPUT/'trial-autotest'
    if (profile/'session.json').exists():raise RuntimeError('Close the test instance first')
    # Enrollment binds the ephemeral DAV port; every run needs a fresh test profile.
    if profile.exists():shutil.rmtree(profile)
    try:main(after_input=exercise,modes=(False,))
    finally:
        Dav.gate.set();server.shutdown();server.server_close();worker.join();config.unlink(missing_ok=True)
        if profile.exists() and not (profile/'session.json').exists():shutil.rmtree(profile)
