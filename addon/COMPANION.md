# fcitx5 助手隔离试用

系统安装版已提供：日常使用请从应用菜单打开 **齐我输入法设置**，或运行 `qiwo-fcitx5-assistant`。它连接真实桌面的齐我 Fcitx5，读取正式用户目录；安装和从试用目录迁移的方法见 [系统接入说明](system/README.md)。以下为保留的隔离测试入口。

这一阶段把现有 `qiwo-companion` 接入齐我 fcitx5 扩展，仍是 GTK/X11 开发试用，不是正式系统安装。

## 入口

在工作区根目录运行：

```bash
python3 qiwo-fcitx5/addon/build.py --with-companion
python3 qiwo-fcitx5/addon/companion-build.py
python3 qiwo-fcitx5/addon/trial.py --with-companion
```

在试用窗口点击 **齐我助手**。该按钮把试用实例的私有总线传给助手，并明确指定 `--frontend fcitx5-rime`。不要直接打开系统里的旧版助手。

带助手的构建也注册原生“齐我助手”状态菜单动作。正式安装时使用系统启动入口；
试用构建使用 `companion-launch.py`，继承试用的私有总线与配置目录。

桌面和应用菜单的 **齐我输入法 · X11 试用** 现已指向本版本。重新生成或升级旧的基线入口可运行 `python3 qiwo-fcitx5/addon/install-x11-entry.py --install`；脚本只覆盖本项目已知内容的入口，遇到自定义内容会拒绝覆盖。更新构建后需关闭整个试用窗口再重新打开。

窗口底部的实际应用入口及 Qt 模块准备步骤见 [APPS.md](APPS.md)。

助手顶部显示输入法版本，展开「查看数据和配置位置」可核对实际目录。填写 **包含同步目录的完整 WebDAV URL**，例如 `https://dav.example.com/qiwo-rime-sync`，然后保存、测试连接或立即同步。URL 不会自动追加目录。

设备 ID 可以编辑，点击「保存配置」后会应用到 Rime。名称按与其他端相同的规则规范化，例如 `My Desktop` 变为 `my-desktop`，保存结束后界面显示实际生效的值。即使尚未填写 WebDAV 地址，也可以单独保存设备 ID；地址为空时 WebDAV 保持关闭。

本阶段独立数据位于 `local-artifacts/qiwo-fcitx5-companion/trial/`。不会自动复制早期试用或 IBus 的账号；如需真实服务器同步，请在此助手中自行配置。配置文件权限为 `600`，密码中的空格会保留；留空密码会保留已有密码或 `passwordEnv` 引用。要切换为匿名访问，同时清空用户名和密码。

## 已接入行为

- 配置文件、设备 ID 和数据目录由正在运行的 addon 返回，助手不猜测用户目录。
- 修改设备 ID 时，先校验名称与目录冲突，再保存当前会话、停止 Rime、迁移本机 `sync/<旧ID>` 目录、更新 `installation.yaml` 并重新初始化 Rime。助手等到新 ID 生效后才报告保存成功；下一次导出和 WebDAV manifest 使用新 ID。
- 目标 ID 的目录若已存在，会明确拒绝修改，不覆盖已有设备快照；正在组词、同步或部署时也会拒绝。修改 ID 的短暂维护过程不接受取消。文件准备失败保留原 ID 和目录，可排除原因后重试。
- 远端原有的旧 ID 历史快照会保留，后续同步可能重新下载这些历史目录；它们不会改变当前设备的新 ID。
- 同步全部交给输入法：导出 → WebDAV → 合并 → 部署；助手显示阶段，可请求取消。
- 重新部署同样在输入法进程内完成，组词或维护期间会拒绝重复操作。
- 取消不撤销已传输的文件，正在进行的原生词典维护会等待结束。
- 开放手动完整同步及自动同步间隔（0 关闭，1–10080 分钟）；Fcitx5 本体负责定时执行，关闭助手后仍有效。推送、拉取不单独提供。
- fcitx5 更新通道尚未发布，检查更新会说明这一状态；后端也拒绝调用 IBus 安装器。
- 未指定前端时，助手保留原平台入口。未知、缺失或重复的 `--frontend` 参数直接报错。
- 助手绑定启动时的 D-Bus 唯一实例。连接断开后操作失败，不转向新进程、IBus 或文件级同步；需要从试用窗口重新打开助手。

关闭主试用窗口会一并结束助手和试用输入法。只关闭助手不会中止输入法已接受的同步；可重新打开助手查看进度。

## 接口与验证

在原有同步接口之外，`/rime` 的 `org.fcitx.Fcitx.Rime1` 新增：

- `GetQiwoCompanionInfo() → as`：协议 `qiwo-fcitx5-v1`、用户目录、配置文件、设备 ID、构建说明。
- `QiwoDeploy() → s`：使用与同步相同的维护状态机，返回 `started / busy / rime-busy / composing` 等；通过同步状态接口观察完成与错误。
- `ChangeQiwoDeviceId(s) → s`：接收已规范化的 ID，返回 `started / unchanged / invalid-device-id / device-id-in-use / busy / rime-busy / composing` 等；运行阶段为 `changing-device-id`，结束后通过状态和 `GetQiwoCompanionInfo` 核对结果。

这些方法只在 `--with-companion` 构建启用。助手 D-Bus 调用有 3 秒超时，阻塞调用在后台执行。

```bash
# Rust 单元测试和可执行文件构建：
python3 qiwo-fcitx5/addon/companion-build.py
# 真实 GTK + Rime + 助手后端 + Tauri 窗口 + 本机模拟 WebDAV：
python3 qiwo-fcitx5/addon/tests/desktop_companion.py
# 设备 ID 校验、冲突/组词/忙碌保护、写入失败重试、迁移、同步和重启：
python3 qiwo-fcitx5/addon/tests/desktop_identity.py
# 对新的 addon 运行既有完整同步回归：
QIWO_FCITX5_ARTIFACTS="$PWD/local-artifacts/qiwo-fcitx5-companion" python3 qiwo-fcitx5/addon/tests/desktop_sync.py
# 静态界面路由、任务按钮状态、密码保留和断线处理：
node qiwo-companion/tests/fcitx-ui.cjs
```

图形测试使用独立 Xvfb 和 `trial-autotest`，不连接真实账号。`companion-window.png` 为窗口截图。专用 Rust 集成测试默认忽略，仅由上述脚本在核对私有实例路径后运行。构建脚本复用工作区中已有的解包 SDK，不安装系统包、不替换已安装的助手。

Qt/Firefox/Electron 的实际应用验证与限制见 [APPS.md](APPS.md)。原生 Wayland 的独立诊断见 [WAYLAND.md](WAYLAND.md)，尚未通过兼容验收；仍未覆盖真实 WebDAV 服务商、正式打包升级和跨平台助手构建。

首次运行时，Rime 的同步目录可能仍是相对路径 `sync`；扩展按 Rime 用户目录解析后再检查范围，因此全新实例也能直接同步。外部自定义同步目录仍会被拒绝。

2026-09-24：9 项助手 Rust 单元测试、专用真实实例后端测试、静态界面测试、全新 Rime 目录首次同步、自动空格及重启恢复、完整同步异常路径回归通过。真实 Tauri/WebKitGTK 窗口内输入 `nihao` 并选词，剪贴板读回 `你好`；窗口截图已核对。运行库仅额外提供试用输入模块所需的 Fcitx GClient，其余 GTK/WebKit 依赖使用系统版本。

2026-09-25：设备 ID 修改已接入。10 项助手单元测试及共享 ID 规范化用例通过；真实窗口编辑、保存、规范化显示、重新加载后的同步通过；输入法侧迁移、目标冲突、组词/忙碌保护、文件准备失败重试和进程重启恢复通过。部署成功通知早于维护线程退出时，现在会等待线程就绪后补加载应用中英文规则。更新后需关闭并重新打开整个试用窗口，使新 addon 生效。

同日 X11 收尾：常用构建更新后重新通过设备 ID 校验、冲突/忙碌保护、写入失败重试、目录迁移、Rime 实际 ID 与 WebDAV 导出路径一致性，以及进程重启后的 ID 和数据恢复。日志为 `local-artifacts/qiwo-fcitx5-companion/x11-identity-test.log`。Qt / GTK 候选位置修复及三应用验收见 [APPS.md](APPS.md)；Wayland 会话验证后置。
