# 实际应用隔离试用（X11）

系统接入的安装与启用见 [system/README.md](system/README.md)。系统版将本页的 Qt / GTK 修复安装到标准模块目录，普通应用直接使用输入法。以下隔离入口和回归脚本继续用于兼容性测试。

在带助手的试用窗口底部，可以启动 **Kate · Qt 6**、**Firefox · 浏览器** 和 **Element · Electron**。应用缺失或 Qt 输入模块尚未准备时，对应按钮会禁用并显示原因。

```bash
# Ubuntu 26.04 amd64：下载、校验并在工作区构建 X11 Qt 6 / GTK 3 输入模块：
python3 qiwo-fcitx5/addon/app-dependencies.py
python3 qiwo-fcitx5/addon/trial.py --with-companion
```

Qt 模块基于 `fcitx5-qt 5.1.13`，应用 `qt-x11-cursor.patch`，配合本机 Qt 包 `6.10.2+dfsg-7`。源码和开发包的 SHA-256 固定在 `qt-x11-build.py`、`qt-x11-dependencies.lock.json`；已有依赖时可直接运行 `python3 qiwo-fcitx5/addon/qt-x11-build.py` 离线重建。产物在 `local-artifacts/qiwo-fcitx5-apps/qt-x11/plugins/`，不替换系统模块。构建和 Kate 启动时都核对系统 Qt 包版本；其他发行版或 Qt 私有 ABI 版本需要重新适配，不应直接复用这些二进制文件。启动应用时只额外提供 Fcitx 客户端库，不把整个开发 SDK 的 GTK/GLib/Qt 加载到系统应用。

Firefox / Element 使用基于 `fcitx5-gtk 5.1.6` 的 GTK 3 模块，源码 SHA-256 固定在 `gtk-x11-build.py`，应用 `gtk-x11-cursor.patch`。产物在 `local-artifacts/qiwo-fcitx5-apps/gtk-x11/`；入口为各应用生成独立模块缓存。构建依赖本机 GTK 3、X11、xkbcommon 开发文件以及已有原型 SDK 内的 ECM；已有源码时可运行 `python3 qiwo-fcitx5/addon/gtk-x11-build.py` 离线重建。Qt 与 GTK 的构建记录均写入各自目录的 `build-info.json`。

应用共用试用实例的私有 D-Bus，各自的配置、缓存、状态和浏览器资料位于 `local-artifacts/qiwo-fcitx5-companion/trial/apps/<应用>/`。Firefox 使用明确的独立 profile 和 `--no-remote`；Kate 使用新的匿名实例并保持前台进程；Element 使用独立 `--profile-dir`。主试用窗口关闭时，这些应用也会结束，需要保留的文字请先自行保存。启动失败日志位于对应目录的 `launch.log`。

Firefox 和 Element 在本机来自 Snap；本入口直接运行已挂载的程序，保留应用自身的沙箱，不经过 Snap 启动器。本轮因此不代表 Snap 权限环境已通过验证。Element 的空白试用配置不使用系统钥匙串，首次会提示使用较弱的本地存储；该实例仅用于输入测试，请勿登录账号。Firefox 默认打开仓库内的离线测试页，不向服务器上传测试文字。

## 手动检查

1. Kate 新建文档；Firefox 使用离线页；Element 点击 Sign in → Edit，在 Other homeserver 框输入测试文字，不点 Continue。
2. 输入 `nihao`，检查拼音与候选位置，按空格提交“你好”。移动窗口后再试。
3. 在方案选单开启自动空格，Shift 切英文后输入 `abc`，Kate 应为“你好 abc”；关闭选项后应为“你好abc”。Firefox / GTK 和 Element / X11 保留“你好abc”，只格式化本次提交内部的文字，见下方限制。
4. 在 `abc` 前插入中文；选择整段后替换；切换到主试用窗口再返回，检查文字是否重复或进入错误窗口。
5. 在浏览器的单行、多行、富文本框分别输入。密码框只用测试字符，检查其原始输入行为。

## 自动回归

```bash
python3 qiwo-fcitx5/addon/tests/desktop_apps.py
# 仅运行指定应用：
QIWO_APPS_TEST=kate,firefox python3 qiwo-fcitx5/addon/tests/desktop_apps.py
# 在独立 Xvfb 内运行本机 KWin（独立 D-Bus/配置，关闭合成）：
QIWO_TRIAL_TEST_KWIN=1 QIWO_APPS_TEST=kate,firefox QIWO_APPS_STRESS=10 python3 qiwo-fcitx5/addon/tests/desktop_apps.py
# 真实窗口拖动：检查候选框无需再次按键就跟随窗口；三应用完整回归：
QIWO_TRIAL_TEST_KWIN=1 QIWO_APPS_DRAG=1 QIWO_APPS_STRESS=30 python3 qiwo-fcitx5/addon/tests/desktop_apps.py
QIWO_FCITX5_ARTIFACTS="$PWD/local-artifacts/qiwo-fcitx5-companion" python3 qiwo-fcitx5/addon/test.py
```

真实应用测试在私有 Xvfb 中发送 X11 按键，使用剪贴板检查实际提交文字。仅 `trial-autotest` 配置添加测试用的自动空格开关快捷键，完成后恢复原自定义方案。截图、输入上下文信息和结果保存在 `local-artifacts/qiwo-fcitx5-companion/apps-*`。这些测试不能与同一 profile 的其他图形回归同时运行。

## 已定位的问题

Kate / KTextEditor 把内嵌的预编辑文字包含在 surrounding text 中；原格式化逻辑把临时拼音视为右侧正文，在空白行选词后多加尾部空格。现在记录组词开始前的替换范围，只有周围文字精确等于“原左侧正文 + 本次组词实际显示过的预编辑 + 原右侧正文”，且光标仍位于该范围时，才使用原上下文。正常控件中恰好与拼音相同的正文不会被当作预编辑剔除。此修复不依赖应用名，包含选区、Unicode 和连续提交回归。

Qt 可能不发送首次空白上下文。若组词前没有有效快照，提交时只处理本次文字内部的空格，不拿后来出现的拼音猜测相邻正文。

在 KWin X11 下实际拖动 Kate，已复现窗口移动 `(100, 80)` 后候选框仍留在原位。Qt 的局部光标矩形没有变化，原模块没有监听顶层窗口位置变化。试用模块现在仅在 `xcb` 下监听窗口的 x/y 和屏幕变化，为当前焦点窗口重新上报全局光标矩形。补丁见 `qt-x11-cursor.patch`；上游基线见 [fcitx5-qt 5.1.13](https://github.com/fcitx/fcitx5-qt/tree/5.1.13)。

Firefox / GTK 也复现相同的拖动问题。GTK 模块仅对 X11 窗口连接顶层 widget 的 `configure-event`，在坐标更新后为仍持有焦点的输入上下文重新上报光标矩形；更换客户端窗口或销毁上下文时清理监听和待处理回调。原生 X11 事件过滤器在本机 Firefox 上未收到拖动通知，因此补丁使用 GTK 通知，不使用定时轮询。上游基线见 [fcitx5-gtk 5.1.6](https://github.com/fcitx/fcitx5-gtk/tree/5.1.6)。

Firefox 154 的 GTK 通道会在清空后的下一按键仍返回旧正文与选区。同步模式仍复现 `abc` 变为 `a bc`；Firefox 自身的 IME 日志也显示，此时 `GetCurrentParagraph()` 返回旧的“你好 abc”和 `selLength=6`。此外 GTK3 的接口只有光标位置，Fcitx GTK 仅能从原生 GtkTextView 获取选区锚点，Firefox 控件无法提供完整替换范围。不能通过按键历史可靠补全这些信息。

**当前对 `program=firefox`、`frontend=dbus` 保守禁用边界自动空格**，避免读取错误的相邻正文；选项打开时仍处理本次提交内部的“中文ABC → 中文 ABC”，关闭与密码框保持原样。该限制不影响其他应用和原生 Wayland frontend；也不代表其他 Firefox 衍生浏览器已验证。入口已移除没有可靠效果的强制同步模式。回归不再接受 `KNOWN LIMIT` 空格差异，所有文字与空格都必须精确匹配。

参考：[Mozilla GTK 输入上下文实现](https://github.com/mozilla-firefox/firefox/blob/main/widget/gtk/IMContextWrapper.cpp)、[Fcitx GTK3 的周围文字及选区处理](https://github.com/fcitx/fcitx5-gtk/blob/master/gtk3/fcitximcontext.cpp)。

Element 1.12.15 的 X11/GTK 输入上下文未报告 `SurroundingText` 能力，中文候选、提交和中英文切换可用，跨次输入的边界自动空格不可用。保持已有的“无上下文仅处理本次提交内部文字”降级策略，不通过猜测输入历史来插入空格。[Chromium 的 GTK 输入实现](https://chromium.googlesource.com/chromium/src/+/refs/heads/main/ui/gtk/input_method_context_impl_gtk.cc) 中 `SetSurroundingText` 仍为空，相关信号处理也未实现；原生 Wayland v1/v3 的后续对照诊断见 [WAYLAND.md](WAYLAND.md)，系统两条通道仍未通过边界自动空格；附加 KWin 修补的隔离 v1 验证单独记录。

| 本机应用 | X11 测试范围 | 边界自动空格 |
|---|---|---|
| Kate 25.12.3 / Qt 6.10.2 / KTextEditor 6.24.0 | 编辑区、候选、窗口拖动、选区、焦点 | 通过，含预编辑兼容修复 |
| Firefox 154.0 | 单行、多行、contenteditable、窗口拖动、选区、焦点 | 保守禁用边界格式化；本次提交内部格式化保留 |
| Element 1.12.15 | 服务器地址编辑框、候选、选区、焦点 | 不支持，已验证保守降级 |

2026-09-25：实际入口按钮、主窗口关闭后的应用进程清理、模块加载路径和键盘布局保持检查通过；完整 WebDAV 成功/失败/重试/取消及原有自动空格回归通过。Firefox 曾完整通过 20 轮连续重输，但其他运行仍能复现仅空格差异，不能据单轮成功消除该已知限制。

初次用 KWin X11 `6.6.4` 排查时，Firefox 的旧上下文/额外空格问题仍能复现，证明并非仅由缺少窗口管理器造成。当时只记录了直接移动窗口后的候选停留现象；后续已补上真实拖动检查及 Qt / GTK 两处修复，见上文和下方收尾记录。多屏与混合缩放仍待验证。

2026-09-25 后续：KWin 下 Kate 完整边界格式化与 Firefox 保守处理通过，Firefox 连续清空、移动光标、重输 30 轮及单行/多行/富文本均严格匹配；额外空格不再作为已知差异放行。格式化回归覆盖旧上下文、开关、密码框，以及对 Qt / 原生 Wayland 路径的影响。证据：`apps-safe-boundary.log`、`spacing-browser-policy.log`。

同日后续：增加本次组词的历史预编辑精确匹配，修复原生 v1 客户端延迟回报造成的尾空格。独立 `qiwo-fcitx5-wayland/` 构建通过格式化/重启回归，以及 Kate、Firefox 10 轮 X11 回归；详情和原生 KWin 修补条件见 [WAYLAND.md](WAYLAND.md)。

首轮历史证据（反映修复前状况）：`apps-all-result.json`、`apps-all-test.log`、`apps-known-firefox.json`、`apps-kwin-test.log`、`apps-sync-test.log`；`apps-launcher.png` 展示实际入口，`apps-*-candidate*.png` 展示候选窗。

## 本轮 X11 收尾（2026-09-25）

最新的预编辑历史匹配修复已进入常用 `qiwo-fcitx5-companion` 构建，自动空格及重启恢复回归通过。桌面和菜单入口已升级为 **齐我输入法 · X11 试用**，包含助手、设备 ID 修改和同步。

固定构建后，KWin 下 Kate、Firefox、Element 的整体验收通过。Kate 和 Firefox 的应用窗口移动 `(100, 80)` 后，候选框也移动相同距离，无需再次按键；随后继续选词和提交正常。Firefox 30 轮清空、移动光标和重输，以及单行、多行、富文本的文字均严格匹配。实际按钮启动、模块加载路径、主窗口退出后的子进程清理和键盘布局保持检查通过。

证据保存在 `local-artifacts/qiwo-fcitx5-companion/`：`apps-x11-acceptance.log`、`apps-x11-acceptance.json`、`apps-kate-drag.png`、`apps-firefox-drag.png`。修复前的 Kate 位置证据为 `apps-x11-kate-before-fix.png` 和 `apps-x11-drag-before-fix.json`。Element 的拖动、多屏和混合缩放不包含在本轮验收范围中。

## 范围

本阶段的可用试用入口使用 X11；原生 Wayland 已有独立诊断脚本和失败证据，尚未开放普通入口。真实 Wayland 登录会话、Qt 5、Snap 启动器权限、多显示器混合缩放、VS Code 等其他 Electron 应用仍需单独验证；不能从一个应用推断整个工具包或全部发行版兼容。
