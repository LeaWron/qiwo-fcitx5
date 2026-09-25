# 原生 Wayland 隔离回归

后续已准备固定版本的[独立登录验证会话](wayland-session/README.md)，供真实显示器验收；其启动检查与嵌套测试不能替代真实 Wayland 登录结果。

**系统原生 Wayland 自动空格尚未通过，手动试用入口仍是 X11。加入隔离 KWin 转发修补后，v1 已分别通过带协议日志与关闭日志的两组 30 轮回归；这不代表系统 KWin 已修复。** 下面的诊断脚本在私有 Xvfb 中启动嵌套 KWin Wayland，再由 KWin 启动 Qiwo Fcitx 输入法和独立 Element 配置，用来复现原生协议问题；不会切换当前桌面会话。当前已知失败会返回非零退出码，不计作兼容通过。

```bash
python3 qiwo-fcitx5/addon/tests/desktop_wayland.py
# 对照 text-input-v3：
QIWO_WAYLAND_PROTOCOL=3 python3 qiwo-fcitx5/addon/tests/desktop_wayland.py
# 仅在空白测试配置中记录协议和按键（日志包含测试文字）：
QIWO_WAYLAND_TRACE=1 python3 qiwo-fcitx5/addon/tests/desktop_wayland.py
# 增加连续编辑轮数：
QIWO_WAYLAND_STRESS=30 python3 qiwo-fcitx5/addon/tests/desktop_wayland.py
```

依赖已构建的 `qiwo-fcitx5-companion` 插件及 SDK、本机 `kwin_wayland`、Python GTK/Pillow/websockets 和 Element。脚本不安装系统软件。配置、测试日志和结果都在 `local-artifacts/qiwo-fcitx5-companion/wayland-autotest/`，使用文件锁避免同一测试同时启动。

KWin 通过 `--inputmethod` 把专用 Wayland socket 交给 Fcitx，仅启用 `wayland` / `waylandim` 原生输入通道以及必需模块，不启用 GTK D-Bus frontend、XIM 或 IBus。脚本检查实际加载的插件路径、Qiwo 协议标识和独立 Rime 数据目录，防止测到系统输入法。

Element 使用独立 `--profile-dir`，指定 `--ozone-platform=wayland --enable-wayland-ime --wayland-text-input-version=1`，也可通过上述环境变量对照 v3。[Fcitx 的 KWin / Chromium 配置说明](https://fcitx-im.org/wiki/Using_Fcitx_5_on_Wayland/en) 倾向推荐 v1，但本机组合仍以实测为准。只在 Other homeserver 地址框输入测试文字，不提交地址、不登录账号。空白测试配置使用 `--password-store=basic`；首次提示只针对这个配置。

测试通过外层 X11 窗口发送按键，内层应用完全使用 Wayland。通过仅绑定 `127.0.0.1` 随机端口的测试实例调试接口读取实际输入框内容，不通过 DOM 注入文字，也不让剪贴板工具改变焦点。测试结束时端口随应用一并关闭。自动空格开关、中文候选/提交、中英文切换、光标前插入、全选替换、焦点变化都按精确文本断言；不容许空格差异。

## 嵌套环境的处理

- KWin `6.6.6` 的嵌套 X11 键盘设备名为空；默认 `KWIN_DEVICE_SKIPS_INPUT_METHOD` 按逗号分割后包含空串，因此会跳过该设备的输入法处理。只在测试 KWin 进程中把该变量设为不匹配任何设备的名字。依据：[按键分发](https://github.com/KDE/kwin/blob/master/src/input.cpp)、[嵌套 X11 设备初始化](https://github.com/KDE/kwin/blob/master/src/backends/x11/x11_windowed_backend.cpp)。不能把这个嵌套环境现象当作普通 Wayland 会话的输入法缺陷。
- Element `1.12.15` 创建隐藏主窗口并等待 `ready-to-show`，在本嵌套环境中可能一直不显示。测试使用 Element 自带的第二实例唤起逻辑显示同一配置的现有窗口，再等待离线欢迎页绘制完成。没有修改 Element 程序文件。
- Xvfb 使用软件绘制：KWin 设置 `KWIN_COMPOSE=Q`，Element 使用 `--disable-gpu`。应用自身沙箱保持启用。因此本测试不覆盖硬件加速、真实显示器、多屏和混合缩放。

## 结果与证据

2026-09-25，原生 KWin `6.6.6` / Element `1.12.15` / Fcitx `5.1.19`：两个原生通道都能显示中文候选并提交“你好”，但均未通过跨次提交的自动空格。

| 协议 | 开启空格后输入中文、Shift、abc | 结论 |
|---|---|---|
| text-input-v1 | 实际“你好abc”，预期“你好 abc” | 失败；协议日志显示 Element 已发送“你好”等正文更新，Fcitx 端却只收到最初的空正文 |
| text-input-v3 | 实际“你好 a b c”，预期“你好 abc” | 失败；自己的提交尚未回传正文时，下一个字母仍按旧边界格式化 |

进一步核对确认：[KWin 6.6.6 的 `surroundingTextChanged()`](https://github.com/KDE/kwin/blob/v6.6.6/src/inputmethod.cpp#L382) 只转发 v2/v3，漏掉了已连接变化信号的 v1。v1 的 `set_surrounding_text()` 会立即发出变化信号，问题不在客户端没有发送 `commit_state`。仓库中的 [KWin 补丁](tests/wayland/kwin-v1-surrounding.patch) 给此函数补上 v1 分支，可严格应用于 6.6.6 源码。

补上转发后还复现了一次“全选替换多尾空格”：客户端仍回报 `ni ha` 时，插件已经显示 `ni hao` 并处理选词。Qiwo 现在在本次组词中记录实际输出的预编辑版本，精确重建正文与替换范围，识别这种延迟回报。最多保留 64 个版本，提交、清空或新组词时清除；没有根据按键推测应用正文。回归覆盖延迟预编辑、真实左右邻居及跨组词隔离。

v3 的双侧日志显示，输入法提交 `" x"` 后，下一个 `y` 可先于 `"你好 x"` 正文更新到达，此时又提交了 `" y"`。日志开销会影响复现位置，因此一次慢速通过不足以关闭问题。v3 暂不启用。

早期记录把 X11 KWin 的 `6.6.4` 当成了原生版本；已用包版本核实并纠正为 `kwin-wayland/libkwin6 6.6.6-0ubuntu0.1`。新版测试将系统包及浏览器引擎版本写入结果，避免混淆。

## 隔离验证 KWin 修补

只为测试编译一个 KWin 原生插件，连接同一个 v1 变化信号并执行上述补丁等价的转发。**没有重编译或替换系统 KWin，也没有向上游提交补丁。** 插件默认禁用，工厂校验私有测试标记与配置路径，测试单独传入插件搜索路径并核验加载标记。包版本、SHA-256 和 KWin 插件 ABI 均固定；全局构建锁防止覆盖测试进程已加载的插件。

```bash
# 当原试用窗口仍在运行时，用独立目录构建，避免覆盖它加载的插件。
export QIWO_FCITX5_ARTIFACTS="$PWD/local-artifacts/qiwo-fcitx5-wayland"
python3 qiwo-fcitx5/addon/build.py --with-companion
python3 qiwo-fcitx5/addon/tests/wayland/build_kwin_probe.py --download
QIWO_WAYLAND_KWIN_V1_FIX=1 QIWO_WAYLAND_TRACE=1 QIWO_WAYLAND_STRESS=30 \
  python3 qiwo-fcitx5/addon/tests/desktop_wayland.py
# 同样用例关闭协议日志复测：
QIWO_WAYLAND_KWIN_V1_FIX=1 QIWO_WAYLAND_STRESS=30 \
  python3 qiwo-fcitx5/addon/tests/desktop_wayland.py
```

构建仅下载并解包开发依赖到 `local-artifacts/qiwo-wayland-diagnostics/`，不安装系统包。测试正文、截图、结果位于选定构建目录的 `wayland-autotest/`。系统 KWin 版本不匹配时构建会拒绝继续，不能跨版本复用插件。修补验证通过也不意味着可把这个诊断插件安装到日常桌面；正式接入应使用修复后的 KWin，并另测真实 Wayland 登录会话。

未修补系统的固定证据（`qiwo-fcitx5-companion/wayland-autotest/`）：`v1-result.json`、`v1-context-excerpt.txt`、`v1-element.log`、`v1-fcitx.log`、`v3-result.json`、`v3-failure.png`。

独立新构建 `qiwo-fcitx5-wayland/` 的验证结果：

- v1 + KWin 诊断修补：带日志 30 轮、无日志 30 轮均通过，中文候选与提交、Shift 切换、左右边界、全选替换、焦点切换、开关均精确匹配；进程清理检查通过。
- `wayland-autotest/v1-fixed-trace-result.json`、`v1-fixed-normal-result.json` 及对应双侧日志、截图保存完整证据；无日志结果确认 Electron `41.0.3` / Chromium `146.0.7680.80`。
- 格式化与进程重启回归通过：`spacing-preedit-history.log`；Kate / Firefox 的 X11 回归通过（10 轮，Firefox 继续保守处理）：`apps-preedit-history.log`。
- 独立输出只用于本轮验证。正在运行的原试用窗口仍使用先前构建，没有覆盖其已加载库；关闭窗口后可重新构建普通 companion 以使用预编辑修复。该 addon 修复本身不能代替 KWin 的 v1 转发补丁。

`result.json` 记录成功与否、用例、协议、上下文能力、插件身份及进程清理结果；`candidate.png` 和 `result.png` 用于检查候选和提交，失败时保存 `failure.png`。`kwin.log`、`fcitx.log`、`element.log` 分别保留各进程的日志。

仅这个版本的 Element / KWin 的两个协议属于本轮诊断范围。原生 Firefox、真实 Wayland 登录会话和其他 Electron 应用需要另测；不能由单个原生通道推断整个 Linux 桌面已兼容。
