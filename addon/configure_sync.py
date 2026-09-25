#!/usr/bin/env python3
"""Configure only the independent sync trial; never read the IBus account."""
import getpass
import json
import os
from pathlib import Path
import tempfile
from urllib.parse import urlsplit

OUTPUT = Path(__file__).resolve().parents[2] / "local-artifacts/qiwo-fcitx5-sync"


def main():
    remote = input("WebDAV 完整同步目录 URL（含远端目录路径）: ").strip()
    url = urlsplit(remote)
    if url.scheme not in ("http", "https") or not url.hostname or url.username or url.password or url.query or url.fragment:
        raise SystemExit("请输入不含用户名、密码、查询参数和片段的 HTTP(S) 地址。")
    username = input("用户名（匿名服务留空）: ").strip()
    value = {"enabled": True, "remoteUrl": remote}
    if username:
        value.update(username=username, password=getpass.getpass("WebDAV 密码（不回显）: "))
    directory = OUTPUT / "trial/config/fcitx5/conf"
    directory.mkdir(parents=True, exist_ok=True)
    destination = directory / "qiwo-webdav.json"
    fd, name = tempfile.mkstemp(prefix=".qiwo-webdav-", dir=directory)
    try:
        with os.fdopen(fd, "w") as file:
            json.dump(value, file, ensure_ascii=False, indent=2)
            file.write("\n")
        os.replace(name, destination)
    finally:
        Path(name).unlink(missing_ok=True)
    print(f"已保存到 {destination}（仅当前用户可读，密码保存在本机文件中）。")
    print("打开同步试用版后点击“立即同步”。保存配置本身不会连接服务器。")


if __name__ == "__main__":
    main()
