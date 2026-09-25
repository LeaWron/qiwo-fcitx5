#!/usr/bin/env python3
"""Real Rime identity migration, synchronization and restart on a disposable bus."""
import ast
import http.server
import json
import os
from pathlib import Path
import subprocess
import threading
import uuid

OUTPUT = Path(__file__).resolve().parents[3] / "local-artifacts/qiwo-fcitx5-companion"
os.environ["QIWO_FCITX5_ARTIFACTS"] = str(OUTPUT)
from desktop_sync import Dav, main, wait_until

NEW_ID = "qiwo-id-test-" + uuid.uuid4().hex[:12]


def exercise(env, xdo, snapshot, english):
    state = json.loads((OUTPUT / "trial-autotest/session.json").read_text())
    busenv = dict(env, DBUS_SESSION_BUS_ADDRESS=state["bus"])
    def call(method, *args):
        result = subprocess.check_output(["gdbus", "call", "--session", "--dest", "org.fcitx.Fcitx5",
            "--object-path", "/rime", "--method", "org.fcitx.Fcitx.Rime1." + method,
            *[json.dumps(a) for a in args]], env=busenv, text=True, timeout=5)
        return ast.literal_eval(result.replace("(false,)", "(False,)").replace("(true,)", "(True,)"))[0]
    def completed():
        wait_until(lambda: call("GetWebDavSyncStatus") in ("succeeded", "failed"), "identity/sync timeout", 90)
        assert call("GetWebDavSyncStatus") == "succeeded", call("GetWebDavSyncError")
    info = call("GetQiwoCompanionInfo")
    user = Path(info[1]); old_id = info[3]
    if english:
        assert old_id == NEW_ID, "ID did not survive process restart"
        assert (user / "sync" / NEW_ID / "identity-sentinel.txt").read_text() == "preserved"
        print("PASS: new native ID and migrated data survive process restart", flush=True)
        return

    old = user / "sync" / old_id
    old.mkdir(parents=True, exist_ok=True)
    (old / "identity-sentinel.txt").write_text("preserved")
    installation = user / "installation.yaml"
    with installation.open("a") as file: file.write("\nqiwo_identity_test: preserved\n")
    for invalid in ("", ".", "..", "../escape", 'id"injection', "x" * 129):
        assert call("ChangeQiwoDeviceId", invalid) == "invalid-device-id"
    conflict = user / "sync" / NEW_ID
    conflict.mkdir(); (conflict / "keep").write_text("untouched")
    assert call("ChangeQiwoDeviceId", NEW_ID) == "device-id-in-use"
    assert (conflict / "keep").read_text() == "untouched"
    (conflict / "keep").unlink(); conflict.rmdir()

    subprocess.run([xdo, "type", "n"], env=env, check=True)
    assert call("ChangeQiwoDeviceId", NEW_ID) == "composing"
    subprocess.run([xdo, "key", "Escape"], env=env, check=True)

    # Force preparation to fail without touching a pre-existing file or native ID.
    blocker = user / f".qiwo-installation-next-{state['fcitx5']}"
    blocker.write_text("do not overwrite")
    before = installation.read_bytes()
    assert call("ChangeQiwoDeviceId", NEW_ID) == "started"
    wait_until(lambda: call("GetWebDavSyncStatus") == "failed", "write failure was not reported")
    assert call("GetQiwoCompanionInfo")[3] == old_id
    assert installation.read_bytes() == before
    assert blocker.read_text() == "do not overwrite"
    assert (old / "identity-sentinel.txt").read_text() == "preserved"
    blocker.unlink()

    assert call("ChangeQiwoDeviceId", NEW_ID) == "started"
    assert call("CancelWebDavSync") is False
    completed()
    assert call("GetQiwoCompanionInfo")[3] == NEW_ID
    assert call("ChangeQiwoDeviceId", NEW_ID) == "unchanged"
    assert not old.exists(), "old export directory was not migrated"
    assert (conflict / "identity-sentinel.txt").read_text() == "preserved"
    import yaml
    document = yaml.safe_load(installation.read_text())
    assert document["installation_id"] == NEW_ID
    assert document["qiwo_identity_test"] == "preserved"

    CONFIG.write_text(json.dumps({"enabled": True, "remoteUrl": DAV_URL})); CONFIG.chmod(0o600)
    Dav.gate.clear(); Dav.entered.clear()
    assert call("StartWebDavSync") == "started"
    assert Dav.entered.wait(10)
    assert call("ChangeQiwoDeviceId", NEW_ID + "-busy") == "busy"
    Dav.gate.set(); completed()
    manifest = json.loads(Dav.files[".qiwo-sync-manifest.json"])
    assert manifest["deviceId"] == NEW_ID
    assert f"sync/{NEW_ID}/rime_frost.userdb.txt" in Dav.files
    assert "你好" in Dav.files[f"sync/{NEW_ID}/rime_frost.userdb.txt"].decode()
    print("PASS: ID validation, conflict/composition/busy guards, write failure/retry, YAML preservation, directory migration, live ID and WebDAV export alignment", flush=True)


if __name__ == "__main__":
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Dav)
    DAV_URL = f"http://127.0.0.1:{server.server_port}/dav"
    thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
    CONFIG = OUTPUT / "trial-autotest/config/fcitx5/conf/qiwo-webdav.json"
    if CONFIG.exists(): raise RuntimeError("Refusing to replace existing test settings")
    try:
        main(after_input=exercise)  # second launch uses English app, same Rime profile
    finally:
        Dav.gate.set(); server.shutdown(); server.server_close(); thread.join()
        CONFIG.unlink(missing_ok=True)
