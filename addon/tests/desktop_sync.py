#!/usr/bin/env python3
"""Real GTK + Rime + Rust worker against a loopback-only WebDAV fixture."""
import ast
import hashlib
import http.server
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
from urllib.parse import unquote

ADDON = Path(__file__).resolve().parents[1]
OUTPUT = Path(os.environ.get("QIWO_FCITX5_ARTIFACTS", ADDON.parents[1] / "local-artifacts/qiwo-fcitx5-sync"))
os.environ["QIWO_FCITX5_ARTIFACTS"] = str(OUTPUT)
os.environ["QIWO_TRIAL_HAS_SPACING"] = "1"
os.environ["QIWO_TRIAL_HAS_SYNC"] = "1"
sys.path.insert(0, str(ADDON.parent / "prototype/tests"))
from test_desktop_trial import main, wait_until


class Dav(http.server.BaseHTTPRequestHandler):
    files = {}
    gate = threading.Event()
    entered = threading.Event()
    deny = False
    methods = []
    def log_message(self, *_): pass
    def handle_request(self):
        type(self).methods.append(self.command)
        type(self).entered.set()
        if not type(self).gate.wait(30):
            self.send_error(503); return
        if type(self).deny:
            self.send_error(401); return
        path = unquote(self.path).removeprefix("/dav/")
        if self.command == "PROPFIND":
            code, data = 207, b""
        elif self.command == "MKCOL":
            code, data = 201, b""
        elif self.command == "PUT":
            data = self.rfile.read(int(self.headers.get("Content-Length", "0")))
            type(self).files[path] = data
            code, data = 201, b""
        else:
            data = type(self).files.get(path)
            code, data = (404, b"") if data is None else (200, data)
        self.send_response(code)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        try: self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError): pass
    do_GET = do_PUT = do_PROPFIND = do_MKCOL = handle_request


def manifest(files):
    return json.dumps({"version": 1, "deviceId": "other-device", "frontend": "qiwo-android",
        "updatedAtUtc": "2026-09-24T00:00:00Z", "files": {
            name: {"relativePath": name, "size": len(data), "sha256": hashlib.sha256(data).hexdigest(),
                   "lastWriteUtc": "2026-09-24T00:00:00Z"} for name, data in files.items()}}).encode()


def exercise(env, xdo, snapshot, english):
    state = json.loads((OUTPUT / "trial-autotest/session.json").read_text())
    busenv = dict(env, DBUS_SESSION_BUS_ADDRESS=state["bus"])
    user = OUTPUT / "trial-autotest/data/fcitx5/rime"
    config = OUTPUT / "trial-autotest/config/fcitx5/conf/qiwo-webdav.json"
    def call(method):
        result = subprocess.check_output(["gdbus", "call", "--session", "--dest", "org.fcitx.Fcitx5",
            "--object-path", "/rime", "--method", "org.fcitx.Fcitx.Rime1." + method], env=busenv, text=True, timeout=3)
        if method in ("StartWebDavSync", "CancelWebDavSync"):
            print(method, result.strip(), flush=True)
        return result.strip() if method == "CancelWebDavSync" else ast.literal_eval(result)[0]
    def key(*keys): subprocess.run([xdo, "key", *keys], env=env, check=True)
    def type_text(text): subprocess.run([xdo, "type", "--clearmodifiers", "--delay", "80", text], env=env, check=True)
    states = []
    def status():
        value = call("GetWebDavSyncStatus")
        if not states or states[-1] != value: states.append(value)
        if value == "failed": print("Native failure:", call("GetWebDavSyncError"), flush=True)
        return value
    def until(wanted, timeout=90):
        wait_until(lambda: status() in wanted, f"Sync did not reach {wanted}; states={states}; error={call('GetWebDavSyncError')}", timeout)
    def sync_success():
        assert call("StartWebDavSync") == "started"
        until({"succeeded", "failed"})
        assert status() == "succeeded", call("GetWebDavSyncError")

    # No implicit use of the IBus account or existing real-server credentials.
    assert call("StartWebDavSync") == "not-configured"
    settings = {"enabled": True, "remoteUrl": DAV_URL}
    config.write_text(json.dumps(settings)); config.chmod(0o644)
    assert call("StartWebDavSync") == "started"
    until({"failed"})
    assert call("GetWebDavSyncError") == "invalid-settings"
    assert not Dav.methods, "invalid config contacted the server"
    config.chmod(0o600)
    (user / "custom_phrase.txt").write_text("本地同步测试\tzzlocal\t1\n")
    compiled_path = user / "build/rime_frost.schema.yaml"
    compiled_before = (compiled_path.read_bytes(), compiled_path.stat().st_mtime_ns)
    # Rime-compatible remote snapshot that must be merged, not merely downloaded.
    remote = b"# Rime user dictionary\n#@/db_name\trime_frost\n#@/db_type\tuserdb\n#@/rime_version\t1.16.1\n#@/tick\t100\n#@/user_id\tother-device\n" + "qi wo tong bu hui gui \t齐我同步回归\tc=100 d=100 t=100\n".encode()
    Dav.files = {"sync/other-device/rime_frost.userdb.txt": remote,
                 "rime_frost.custom.yaml": b"patch:\n  menu/page_size: 6\n"}
    Dav.files[".qiwo-sync-manifest.json"] = manifest(Dav.files)
    Dav.gate.clear(); Dav.entered.clear()
    assert call("StartWebDavSync") == "started"
    assert call("StartWebDavSync") == "busy"
    until({"network"})
    assert Dav.entered.wait(5), "worker did not contact loopback DAV"
    # The private bus and actual input must remain usable during slow network I/O.
    before = time.monotonic()
    assert call("GetCurrentSchema") == "rime_frost"
    assert time.monotonic() - before < 1.5, "input loop blocked on WebDAV"
    type_text("nihao")
    Dav.gate.set()
    until({"waiting-merge", "failed"})
    assert status() == "waiting-merge", call("GetWebDavSyncError")
    key("space")
    until({"succeeded", "failed"})
    assert status() == "succeeded", call("GetWebDavSyncError")
    import yaml
    installed = yaml.safe_load((user / "installation.yaml").read_text())
    device = installed["installation_id"]
    sent = json.loads(Dav.files[".qiwo-sync-manifest.json"])
    assert sent["frontend"] == "fcitx5-rime"
    assert sent["deviceId"] == device
    assert "你好" in Dav.files[f"sync/{device}/rime_frost.userdb.txt"].decode()
    assert "齐我同步回归" in (user / "sync" / device / "rime_frost.userdb.txt").read_text(), "remote dictionary was not merged"
    schema = yaml.safe_load((user / "build/rime_frost.schema.yaml").read_text())
    assert (compiled_path.read_bytes(), compiled_path.stat().st_mtime_ns) == compiled_before, "sync must not compile downloaded configuration"
    assert schema["menu"]["page_size"] != 6
    helper = str(OUTPUT / "install/libexec/qiwo-rime-sync")
    candidates = list(OUTPUT.rglob("qiwo-rime-sync"))
    helper = str(next(p for p in candidates if p.is_file() and "/target/" not in str(p)))
    pending = json.loads(subprocess.check_output([helper, "sync-state", "--rime-user-dir", str(user)], env=busenv))
    assert not pending["pendingMerge"], "dictionary completion did not acknowledge its generation"
    assert any(f["path"] == "rime_frost.custom.yaml" for f in pending["pendingDeploy"])
    assert call("QiwoDeploy") == "started"
    until({"succeeded", "failed"})
    assert status() == "succeeded", call("GetWebDavSyncError")
    schema = yaml.safe_load((user / "build/rime_frost.schema.yaml").read_text())
    assert schema["menu"]["page_size"] == 6
    assert not json.loads(subprocess.check_output([helper, "sync-state", "--rime-user-dir", str(user)], env=busenv))["pendingDeploy"]
    assert not any(Path(name).name in ("user.yaml", "installation.yaml", "qiwo-corrector-debug.txt") for name in sent["files"])
    assert not any(".userdb/" in name or name.startswith("build/") for name in sent["files"])
    print("PASS: export → real WebDAV → merge without full deployment → explicit manual deploy, remote word import, local device-state exclusion, responsive input and busy guard")

    # Authentication failure is terminal, doesn't redeploy, and permits retry.
    before_schema = (user / "build/rime_frost.schema.yaml").stat().st_mtime_ns
    Dav.deny = True
    assert call("StartWebDavSync") == "started"
    until({"failed"})
    assert call("GetWebDavSyncError") == "network-failed"
    assert (user / "build/rime_frost.schema.yaml").stat().st_mtime_ns == before_schema
    Dav.deny = False
    sync_success()
    # Cancellation terminates the actual worker and leaves Rime usable.
    Dav.gate.clear(); Dav.entered.clear()
    assert call("StartWebDavSync") == "started"
    until({"network"})
    assert Dav.entered.wait(5)
    worker_paths = list(Path(f"/proc/{state['fcitx5']}/task").glob("*/children"))
    workers = set(int(p) for path in worker_paths for p in path.read_text().split())
    workers = {pid for pid in workers if Path(f"/proc/{pid}/comm").read_text().strip() == "qiwo-rime-sync"}
    assert workers, "missing worker process"
    assert call("CancelWebDavSync") == "(true,)"
    until({"cancelled"})
    assert all(not Path(f"/proc/{pid}").exists() for pid in workers), "worker leaked after cancellation"
    Dav.gate.set()
    assert call("GetCurrentSchema") == "rime_frost"
    sync_success()
    print("PASS: HTTP failure, retry, cancellation, child cleanup, subsequent sync")
    (OUTPUT / "sync-test-result.json").write_text(json.dumps({"states": states, "frontend": sent["frontend"],
        "uploaded_paths": sorted(sent["files"]), "dictionary_merged": True, "config_deployed": True}, indent=2))
    # The caller next closes the GTK window. Leave a blocked worker running to
    # verify that normal addon destruction also kills and reaps its own child.
    Dav.gate.clear(); Dav.entered.clear()
    assert call("StartWebDavSync") == "started"
    until({"network"})
    assert Dav.entered.wait(5)
    paths = list(Path(f"/proc/{state['fcitx5']}/task").glob("*/children"))
    global EXIT_WORKERS
    candidates = {int(pid) for path in paths for pid in path.read_text().split()}
    EXIT_WORKERS = {pid for pid in candidates if Path(f"/proc/{pid}/comm").read_text().strip() == "qiwo-rime-sync"}
    assert EXIT_WORKERS
    config.unlink()


if __name__ == "__main__":
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Dav)
    DAV_URL = f"http://127.0.0.1:{server.server_port}/dav"
    thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
    config = OUTPUT / "trial-autotest/config/fcitx5/conf/qiwo-webdav.json"
    if config.exists(): raise RuntimeError("Refusing to overwrite existing test settings")
    profile = OUTPUT / "trial-autotest"
    if (profile / "session.json").exists(): raise RuntimeError("Refusing to replace an active test profile")
    if profile.exists():
        profile.rename(OUTPUT / f"trial-autotest-previous-{time.time_ns()}")
    try:
        main(after_input=exercise, modes=(False,))
        assert all(not Path(f"/proc/{pid}").exists() for pid in EXIT_WORKERS), "worker leaked on shutdown"
        print("PASS: closing the trial cancels and reaps an active network worker")
    finally:
        Dav.gate.set(); server.shutdown(); server.server_close(); thread.join()
        config.unlink(missing_ok=True)
