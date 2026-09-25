# 自动空格扩展

WebDAV 完整同步在独立的 `--with-sync` 构建中提供，见 [SYNC.md](SYNC.md)。默认构建和已有自动空格试用入口保持不变。

在固定的 fcitx5-rime 5.1.14 上应用 `spacing.patch`，链接 `qiwo-input-format-core@8867b3d1c096e56862ca805f436d611c9c95005b` 的 C ABI。保留上游版权和许可；导出的上游源码和许可证位于构建目录的 `upstream/`。本目录没有复制一套空格规则。

## 构建与试用

在 QiWoIM 工作区根目录执行，先按上层 README 构建原型 SDK：

```bash
python3 qiwo-fcitx5/addon/build.py
python3 qiwo-fcitx5/addon/test.py
python3 qiwo-fcitx5/addon/tests/desktop_spacing.py
# 关闭原试用窗口后，启动自动空格版本：
python3 qiwo-fcitx5/addon/trial.py
```

全部输出和试用数据位于 `local-artifacts/qiwo-fcitx5-addon/`。SDK 通过只读使用的符号链接复用原型目录；不会重新解包或覆盖正在试用的原型库。脚本检测到此扩展的试用会话记录时拒绝重建；先正常关闭窗口。原桌面入口和 IBus 不变。

当前离线构建使用已安装的 Rust stable（验证时为 1.98.1），因为共享仓钉住的 1.95.0 没有安装；使用固定 Cargo.lock 和固定源码提交，实际编译器写入 `build-info.json`，不宣称产物字节级可复现。

在 F4 方案选单中打开“中英数字自动空格”。初始默认关闭，选择保存在独立用户目录的 `user.yaml`，键为 `var/option/auto_commit_spacing`。例如开启后输入“你好”，Shift 切到英文，再输入 `abc`，结果应为“你好 abc”。

新版隔离配置清空 `Hotkey/AltTriggerKeys`，让左 Shift 交给 Rime 切换中英文。否则 fcitx 的默认临时停用键会使英文输入绕过 addon，自动空格无法处理。Ctrl+空格仍可停用输入法，停用时不提供自动空格。这与 [fcitx 上游的临时切换键定义](https://github.com/fcitx/fcitx5/blob/master/src/lib/fcitx/globalconfig.cpp)一致；没有修改用户全局配置。

## 接入范围

- 键盘候选、鼠标候选和切换输入法时的实际提交都经过统一格式化。
- 英文直通仅在 Rime 未处理、未产生提交且未组词时检查；只有格式化确实改变文本才接管该按键。Ctrl、Alt、Super 和按键释放不会在此路径提交字符。
- 有有效周边文本时按 Unicode 字符位置切分，排除将被替换的选区；无有效周边文本时只处理本次提交内部，不猜测历史文本。
- Password/Sensitive 字段不格式化；正常输入保持共享核心的换行、标点和已有空格规则。
- Fcitx 状态菜单直接调用 Rime `set_option`，不会自动获得 Rime 方案选单的保存行为，因此扩展显式保存此开关，并在新会话恢复。当前只写本地用户目录；未来同步不得同步此设备偏好。

## 验证

共享核心 36 项 Rust 测试通过。`test.py` 用真实动态 addon、真实齐我方案和临时用户目录检查默认关闭、开启/关闭、左右边界、选区替换、补充平面 Unicode、鼠标选词、无周边文本降级、密码/敏感字段、英文直通、快捷键和释放键。随后退出整个进程再启动，验证开关恢复，日志为 `spacing.log`、`spacing-restart.log`，保存样例为 `spacing-saved-user.yaml`。

`desktop_spacing.py` 在独立 Xvfb、私有 D-Bus 和真实 GTK 3 输入模块中执行样例；临时添加测试快捷键，结束时删除源自定义文件。它的 `trial-autotest/` 与人工试用的 `trial/` 分开。原型的中文输入、预编辑、退格、回车、数字选词和应用状态测试也适用于此扩展。

2026-09-24 验证通过：默认中文与默认英文两个 GTK 窗口均能得到“你好 abc”；关闭空格开关得到“你好abc”；在 `abc` 前插入中文得到“你好 abc”。重复启动拒绝、退出清理和键盘布局保持检查通过。自动化模式记录的调试按键仅为固定测试样例，人工试用不启用该调试日志。

## 限制

带助手的实际应用入口，以及本轮 Qt 预编辑修复、Firefox 和 Electron 的上下文限制，见 [APPS.md](APPS.md)。以下描述针对第二阶段默认构建。

内部 addon ID 仍是 `rime`，只允许在隔离进程加载这一份 addon；尚未实现与社区 fcitx5-rime 的安装和启用互斥。GTK/X11 的结果不能代表 Qt、Electron 或原生 Wayland。暂不安装系统输入法；本页默认构建不包含 WebDAV，助手和更新通道尚未接入。

固定数据中的四条英文词条 `Encode failure` 与原型一致，另见上层 README。输入测试不注册 fcitx5 可执行文件内建的 keyboard factory，因此其 `Couldn't find keyboard-us` 提示不代表桌面运行时缺少键盘 addon。

### 管理同步内容

助手直接查看现有同步目录，支持预览并清理其他设备的残留。执行前暂停其他设备同步，
核对文件列表；助手先将内容备份到本地，再删除选定文件。不创建 v2 空间，也不迁移目录。

更新后的客户端在同步时删除云端已清理的其他设备缓存，不会代替该设备上传缓存。
原设备恢复使用时保留自己的本地词库，可重新上传。旧客户端也应更新后再恢复同步。

清理任务与同步、部署、设备 ID 修改共享原生互斥门。测试入口为
`python3 addon/tests/desktop_cleanup.py`，只操作独立测试实例和本机 WebDAV。

正式安装版须重新打包安装助手和同步程序；仅更新工作区里的试用构建不会更新系统菜单入口。
见 [系统安装说明](system/README.md)。
