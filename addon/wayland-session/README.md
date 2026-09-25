# 独立 Wayland 验证会话

这是供当前机器与当前用户使用的 **KWin Wayland 输入验证会话**，不是日常 Plasma 桌面或通用发行包。登录入口运行 KWin 的 DRM 后端、Qiwo 输入法和一个测试启动窗口；不启动 Plasma Shell，不替换系统 KWin，不修改默认登录会话。关闭验证窗口后回到登录界面，可重新选择原来的 Plasma X11。

当前固定 `kwin-wayland/libkwin6 4:6.6.6-0ubuntu0.1`、Qt Core `6.10.2+dfsg-7`。临时 v1 转发组件只在这个独立会话、指定配置路径中启用；系统版本改变后必须重新构建、验证。最终正式支持仍应采用修复后的 KWin，v3 尚未解决。

## 准备和安装

从工作区根目录运行：

```bash
python3 qiwo-fcitx5/addon/wayland-session/prepare.py
python3 local-artifacts/qiwo-wayland-session/runtime.py check
python3 qiwo-fcitx5/addon/wayland-session/test_runtime.py
python3 qiwo-fcitx5/addon/wayland-session/smoke.py
sudo python3 qiwo-fcitx5/addon/wayland-session/login_entry.py install
```

准备程序要求已有 `qiwo-fcitx5-wayland/` 构建及 v1 两组 30 轮成功证据，构建对应 KWin 插件，固定组件摘要。组件引用当前工作区内的绝对路径，不能移动目录；这不是可拷贝到其他机器的安装包。运行会话时的锁会阻止重新准备或覆盖正在加载的输入法。

唯一新增的系统文件是 `/usr/local/share/wayland-sessions/qiwo-wayland-validation.desktop`。安装器不覆盖不同内容的现有文件，不切换桌面、不重启 SDDM、不更改默认会话；只有添加或移除此文件需要管理员权限。SDDM 默认会读取这个目录，参见 [SDDM 会话目录说明](https://github.com/sddm/sddm/blob/develop/data/man/sddm.conf.rst.in)。

## 真实会话验收

1. 保存工作后自行注销，在登录界面选择 **Qiwo Wayland 验证**，仍以准备它的用户登录。
2. 等待窗口显示“输入法与兼容组件已就绪”。打开 Element，它使用空白配置，不登录账号；进入 Other homeserver 地址框测试。首次部署可能需要等待。
3. `Ctrl+Shift+J` 开启自动空格：测试“你好 abc”、在已有 abc 前插入中文、全选替换和焦点切换。`Ctrl+Shift+K` 关闭时应得到“你好abc”。同时检查物理显示器上的候选位置、字体及缩放。
4. 展开“记录 Element 手动验收结果”，按实际结果勾选并保存。Kate 入口供额外验证，不能把先前 X11 结果当成原生 Wayland 通过。
5. 点击“结束验证会话”，回到登录界面选择原来的 Plasma X11。之后可读取下面的结果文件继续排查。

这个会话没有桌面面板或锁屏功能，适合短时输入验收；测试完即退出。应用自身沙箱保留。Element 仍直接使用已安装的二进制，这不验证 Snap 启动器的权限约束。输入法不会连接已有 WebDAV 配置或用户 Rime 数据，正常运行不记录按键/周围正文，也不开浏览器调试端口。

原生输入法由 KWin `--inputmethod` 启动并接收专用 socket，遵循 [Fcitx 的 KWin 原生通道要求](https://fcitx-im.org/wiki/Using_Fcitx_5_on_Wayland/en)。没有把 GTK/Qt 全局强制切到 fcitx 模块。

## 记录、检查与回退

文件保存在 `local-artifacts/qiwo-wayland-session/`：

- `manifest.json`：用户、系统版本、输入法和 SDK 等组件摘要；每次启动前校验。
- `profile/status.json`：启动检查与 `mode`；`nested` 只是私有显示中的测试，`drm` 才是独立登录入口。
- `profile/manual-result.json`：用户勾选的输入验收记录，明确标为 `user-reported`。启动成功本身不会把 `real_session_verified` 设为真。
- `profile/kwin-support.txt`：KWin 显示/渲染环境信息；`kwin.log`、`fcitx.log`：启动诊断。
- `smoke-result.json`：嵌套入口的启动、组件身份和进程清理结果；`launcher.png`：入口截图。

系统升级或组件改变时入口会拒绝加载，直接返回登录界面。选择原来的 Plasma X11 后运行 `runtime.py check` 查看具体原因。如果停留在验证会话中，关闭主窗口即可退出；不要通过替换当前桌面的 KWin 来尝试启用。

移除登录入口：

```bash
sudo python3 qiwo-fcitx5/addon/wayland-session/login_entry.py remove
```

移除只删除这个可选入口，保留工作区中的配置和日志，不触碰原来的桌面、输入法或应用配置。
