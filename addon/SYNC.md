# WebDAV 完整同步试用

此阶段在自动空格基线上增加手动完整同步，输出单独放在 `local-artifacts/qiwo-fcitx5-sync/`，不替换已有自动空格构建、桌面快捷方式或 IBus。只在用户点击同步后连接所配置的服务器；此处保留早期手动同步说明。0.1.3 起可在助手中设置定时同步，由 Fcitx5 本体执行；不会读取 IBus 的账户。

## 使用

从 QiWoIM 工作区根目录执行：

```bash
python3 qiwo-fcitx5/addon/build.py --with-sync
python3 qiwo-fcitx5/addon/configure_sync.py
python3 qiwo-fcitx5/addon/trial.py --with-sync
```

配置工具要求完整 WebDAV 同步目录 URL，例如 `https://dav.example.com/qiwo-rime-sync`，不自动追加路径。用户名留空表示匿名服务。密码不回显，保存在独立试用目录的 `trial/config/fcitx5/conf/qiwo-webdav.json`，权限 0600；当前没有接入系统钥匙串。也可手工用 `passwordEnv` 指向启动试用进程时已有的密码环境变量，替代 JSON 的 `password` 字段。

配置文件位于 Rime 用户目录外，不参与同步。保存配置不会发起网络请求。关闭其他 fcitx 隔离试用窗口，再打开此版本，点击“立即同步”。界面显示导出、网络同步、等待完成组词、合并、部署、完成或失败状态，并提供取消按钮。原 Rime 状态菜单中的同步操作也会进入这条完整流程。

设备标识使用此 Rime 目录原有的 `installation_id`，没有在本阶段增加改名功能。词库独立于 IBus；如果同一台机器上两种前端都连接同一个远端目录，它们各用独立设备 ID，通过文本快照交换词频。

## 实现

`sync.patch` 在 `spacing.patch` 后应用。`QiwoSync` 的所有 Rime 调用及状态转换都在 fcitx 事件线程执行：

1. 子进程只检查配置，不写文件、不联网；未配置和无效配置会停止流程。
2. 确认没有未完成的组词，保存会话开关，调用 Rime `sync_user_data()` 导出，异步等待维护完成通知。
3. 用 `posix_spawn` 启动共享 Rust CLI 的 `sync-configured`；定时器以 `waitpid(WNOHANG)` 检查退出，不在输入线程等待网络。命令行不携带密码。
4. 网络成功后等待现有组词结束，再调用 Rime 合并下载的用户词典快照。
5. 重新部署并刷新应用规则；只有全部阶段完成才报告成功。

重复请求返回 busy。同步期间暂停引擎的重复部署、配置重载和自动本地同步，避免交叉维护；用户可在完成后重新操作。网络总时限为 180 秒，检查配置为 10 秒。取消或退出会杀死并回收此 addon 自己的网络子进程；不能中断 Rime 内部维护线程，因此维护阶段的取消会等本地操作结束。取消不回滚已完成的文件传输，重试沿用共享核心的冲突备份和合并逻辑。

网络失败不触发后续合并/部署，也不会被报告为成功。错误状态不包含服务器响应正文或凭据。当前 UI 只提供简要阶段和错误提示，详细同步数量、账户界面、系统钥匙串尚未接入；自动定时同步已在 0.1.3 接入。

本阶段拒绝自定义到用户目录以外的 Rime `sync_dir`，避免共享核心在引擎运行中改动其词库路径。`user.yaml` 和 `installation.yaml` 在根目录以及 `sync/<id>/` 导出副本中都被排除，`qiwo-corrector-debug.txt` 调试日志也不上传，设备偏好保留在本机；Rust 与 Android 的选择规则和契约用例已同时更新。旧版本已经上传到服务器的文件不会被这次变更自动删除。

## 进程接口

私有会话总线 `org.fcitx.Fcitx5`，路径 `/rime`，接口 `org.fcitx.Fcitx.Rime1`：

- `StartWebDavSync() → string`：started / busy / composing / rime-busy / not-configured 等。
- `GetWebDavSyncStatus() → string`：idle / checking / exporting / network / waiting-for-idle / merging / deploying / succeeded / failed / cancelling / cancelled。
- `GetWebDavSyncError() → string`：最近的固定错误代码，不含凭据。
- `CancelWebDavSync() → bool`：是否接受取消请求。

助手已在独立试用构建中通过这些方法接入，入口见 [COMPANION.md](COMPANION.md)。完整词库同步由输入法编排，不能只调用网络 CLI 就宣称词库同步完成。

## 验证与边界

```bash
python3 qiwo-fcitx5/addon/test.py --with-sync
python3 qiwo-fcitx5/addon/tests/desktop_sync.py
# 共享核心完整回归（Rust stable，离线依赖；网络测试只访问回环服务）：
cd qiwo-sync-core
RUSTUP_TOOLCHAIN=stable cargo test --offline --locked --workspace
```

`desktop_sync.py` 使用真实 GTK 输入模块、实际 Rime addon、实际 Rust 同步程序和回环 HTTP WebDAV 模拟服务。检查真实导出、远端新词合并、本地编译方案变化、输入期间慢网不阻塞、等待组词、重复请求、HTTP 401、失败重试、取消和子进程清理。测试账户和目录独立于人工试用；`sync-test-result.json` 记录阶段序列与验证结果。调试按键日志仅在自动化测试启用。

2026-09-24：上述完整链路测试通过，包括关闭窗口时终止并回收正在等待网络的子进程；共享核心及 CLI 的 47 项 Rust 测试通过，自动空格及重启恢复回归通过。Rust/Android 契约文件逐字节一致且两侧 SHA-256 断言匹配。

构建记录固定上游/格式化核心提交，以及共享同步核心当前工作树的源码 SHA-256；共享核心改动尚未发布。测试未使用真实 WebDAV 账户，没有验证具体服务商、HTTPS 证书部署、Qt/Electron/Wayland 或正式安装升级。Android 侧只同步选择规则与测试用例，本环境未运行 Android Gradle 构建。
