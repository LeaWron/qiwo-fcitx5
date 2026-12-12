# 齐我 Fcitx5：X11 系统接入

> **开源声明与上游说明**
>
> 本项目基于 [fcitx/fcitx5-rime](https://github.com/fcitx/fcitx5-rime) 和 Fcitx5 生态构建，遵循 fcitx5-rime 的 [GNU LGPL-2.1+](LICENSE)，保留各组件的上游许可与[署名说明（NOTICE）](NOTICE.md)。
> 齐我集成了词库、WebDAV 跨端同步和伴侣端（齐我助手），并提供 Ubuntu 系统安装包。

日常使用入口已实现为系统安装包：安装到标准 `/usr` 目录，通过 im-config 启用，在真实桌面会话中提供输入法。普通应用无需从试用窗口启动。安装、词库及设备 ID 迁移、回退和卸载见 [X11 系统接入](addon/system/README.md)。助手入口为应用菜单的 **齐我输入法设置**，命令为 `qiwo-fcitx5-assistant`。

源码仓库：[LeaWron/qiwo-fcitx5](https://github.com/LeaWron/qiwo-fcitx5)。从空目录获取固定依赖、构建系统包和发布草稿，见 [BUILDING.md](BUILDING.md)；依赖提交记录在 `sources.lock.json`。

当前针对 Ubuntu 26.04 amd64、Qt 6.10.2，支持范围和浏览器限制见 [应用验证记录](addon/APPS.md)。Wayland 验证后置。下文保留早期隔离验证的构建说明，供开发回归使用。

`prototype/` 使用固定版本的**未修改上游 fcitx5-rime**，验证齐我数据、输入行为、应用规则和主题；`addon/` 在该基线上接入共享 Rust 自动空格核心、同步和助手，并提供本机 X11 系统包。Ubuntu 26.04 amd64 / X11 的应用内更新和定时自动同步已接入；跨发行版支持和 Wayland 验证尚未完成。

自动空格的构建、测试、试用入口和已知范围见 [addon/README.md](addon/README.md)。当前桌面入口已升级为包含助手、设备 ID 修改和同步的 X11 版本。

WebDAV 完整同步已在第三个独立构建中接入，使用方式见 [addon/SYNC.md](addon/SYNC.md)。本机模拟服务器已验证导出、网络同步、合并和部署；真实账户尚未连接。

助手接入使用第四个独立构建，入口见 [addon/COMPANION.md](addon/COMPANION.md)：运行 `addon/trial.py --with-companion`，在试用窗口点击「齐我助手」配置同步、查看进度和重新部署。

带助手的试用窗口也提供实际应用入口：Kate（Qt 6）、Firefox 和 Element（Electron）。准备方法、隔离范围和兼容验证记录见 [addon/APPS.md](addon/APPS.md)。Firefox GTK 当前保守禁用边界格式化以避免误插空格；原生 Wayland 的未通过项及复现脚本见 [addon/WAYLAND.md](addon/WAYLAND.md)。

早期兼容测试使用独立 XDG 目录、私有 Xvfb 和私有 D-Bus。系统接入阶段已安装 Qiwo / Fcitx 软件包，并将当前 X11 输入法切换为 Fcitx5；IBus 软件和原用户词库保留，原输入法配置已备份。正式桌面的 Qt / GTK 输入验收与回退方法见 [系统接入说明](addon/system/README.md)。

## 旧隔离试用入口（开发回归）

未启用系统版时，原桌面或应用菜单入口为 **“齐我输入法 · X11 试用”**。系统启用脚本会将已知旧桌面入口改为 **齐我输入法设置**，并隐藏旧试用菜单入口。开发者仍可通过以下手动命令使用隔离环境。

1. 在单行框输入 `nihao`，确认显示拼音和黑色候选窗，按空格得到“你好”。
2. 试试退格、数字选词、回车，以及多行框中的混合输入。
3. 点“打开默认英文测试”，输入 `nihao` 应得到字母；切回主窗口检查中文状态。
4. 点“结束试用”、关闭主窗口或按 `Ctrl+Q`。英文测试窗口、测试输入法和私有总线随之退出。

这个入口使用 **GTK 3 + X11**，当前 KDE X11 桌面可直接试用。它只为测试窗口及其中启动的应用设置输入模块，不启动 XIM/IBus 前端，不改全局环境变量或系统输入法选择；如果桌面已有 fcitx，它会拒绝替换。其他应用继续使用原输入法。Kate、Firefox 和 Element 的具体测试范围与限制见 [addon/APPS.md](addon/APPS.md)，不代表整个 Qt、浏览器或 Electron 平台均已验证。

当前入口的配置、词库学习记录和运行日志保存在 `local-artifacts/qiwo-fcitx5-companion/trial/`；窗口文本不另外写入文件。早期基线数据仍保留在 `qiwo-fcitx5-prototype/trial/`，不会自动迁移账号。自动化测试使用不同的 `trial-autotest/`，并且仅在自动化模式下记录样例输入用于断言。发生错误时查看相应目录下的 `session.log`。

手动启动，或重新生成桌面入口：

```bash
python3 qiwo-fcitx5/addon/trial.py --with-companion
# 只生成并验证工作区里的 .desktop 文件：
python3 qiwo-fcitx5/addon/install-x11-entry.py
# 添加当前用户的桌面和应用菜单入口（无需 root）：
python3 qiwo-fcitx5/addon/install-x11-entry.py --install
```

移除入口只需删除桌面和 `~/.local/share/applications/` 下的 `qiwo-fcitx5-trial.desktop`。入口没有添加开机启动。若移动工作区，需要重新生成路径对应的入口。

真实 GTK 链路回归测试：

```bash
python3 qiwo-fcitx5/prototype/tests/test_desktop_trial.py
```

该测试在私有 Xvfb 中发送真实 X11 按键，经 GTK 输入模块和 D-Bus 进入 fcitx5。覆盖中文、默认英文、重复启动拦截、正常关闭清理及键盘布局保持。截图保存在 `local-artifacts/qiwo-fcitx5-prototype/desktop-trial.png`。

## 已验证的基线

| 项目 | 版本 |
|---|---|
| 测试系统 | Ubuntu 26.04.1 amd64 |
| fcitx5 运行时 / SDK | 5.1.19-1，来自本机配置的 Ubuntu 软件源 |
| fcitx5-rime | 5.1.14，提交 `4e996319edea790495edc2c91893e9af4c4e6d6a` |
| librime | 系统安装的 1.16.1 |
| 齐我数据 | `dd57aff560030a7d1c40317e66e071092d63c465` |
| 编译环境 | GCC 15.2，测试程序使用 C++20 |

基线见 `prototype/baseline.json`。21 个下载包的版本、架构、SHA-256 见 `prototype/dependencies.lock.json`。当前 SDK 头文件使用 C++20，原交接文档的“C++17”不能直接作为该组合的构建要求。

## 复现

以下命令在 QiWoIM 工作区根目录执行。需要已有的 CMake、C++ 编译器、pkg-config、librime 开发包、Python 3、PyYAML；截图另需 Pillow 的 X11 支持。依赖锁仅覆盖本次额外下载的 Ubuntu amd64 软件包，不是完整容器镜像。

```bash
python3 qiwo-fcitx5/prototype/scripts/dependencies.py
python3 qiwo-fcitx5/prototype/scripts/build.py
python3 -m unittest discover -s qiwo-fcitx5/prototype/tests -v
python3 qiwo-fcitx5/prototype/scripts/smoke.py --fresh
python3 qiwo-fcitx5/prototype/scripts/daemon_smoke.py
python3 qiwo-fcitx5/prototype/scripts/visual_smoke.py
```

`dependencies.py` 只下载缺失文件并校验 SHA-256。`build.py` 从工作区已有的 Android 上游子模块和数据仓，通过 `git archive` 导出固定提交。若以后脱离本工作区使用，需要先提供这两个源仓库的固定提交。

编译依赖安装位置固定在 `local-artifacts/qiwo-fcitx5-prototype/sysroot`；脚本仅修正解包 SDK 中不可搬迁的 CMake 路径，不修改上游源码。编译输出位于 `build`，安装暂存位于 `install`。它们包含工作区绝对路径，不能直接当正式安装包分发。

`smoke.py --fresh` 在临时用户目录重新部署，测试结束清理临时词库。其他测试使用 `local-artifacts/qiwo-fcitx5-prototype/data/fcitx5/rime`。该目录完全独立于真实用户目录。

图形测试和私有 D-Bus 需要允许创建本地套接字。在限制套接字的沙箱里失败时，应给隔离测试相应执行权限；不需要安装系统软件或替换当前桌面输入法。脚本不带 `--replace`。

## 当前验证结果（2026-09-24）

| 项目 | 结果及范围 |
|---|---|
| 固定版本源码构建 | 通过；上游源码未改 |
| 齐我数据静态检查 | 79 份 YAML、8 个分发方案检查通过 |
| 默认方案部署 | 8 个默认方案均生成编译后的 schema；没有逐一验证每种输入方案的全部功能 |
| 中文候选和上屏 | `nihao` → 首选“你好” → 空格提交“你好” |
| 预编辑 | `ComposingText` 输出 `ni hao` |
| 编辑行为 | 退格删编码、回车提交 `nihao`、数字 2 选择第二候选通过 |
| 应用规则 | 模拟终端标识默认英文，输入 n 得到 n；模拟编辑器保持中文 |
| 状态隔离 | `InputState=Program`，切回模拟编辑器继续中文组词 |
| 实际守护进程 | 私有 D-Bus 中可加载内建 keyboard 和编译后的 rime addon，可读取配置并正常退出 |
| 候选窗 | 私有 Xvfb 中使用真实 Classic UI 渲染，截图为 `candidate.png` |
| 颜色转换 | 默认 ABGR、显式 ARGB/RGBA、透明与不透明黑色的三个测试通过 |

日志和截图位于 `local-artifacts/qiwo-fcitx5-prototype/`。输入测试使用一个最小的 C++ 前端模拟应用；它没有真实 fcitx5 可执行文件内建的静态 keyboard factory，所以日志可能出现 `Couldn't find keyboard-us`。独立的 `daemon_smoke.py` 使用实际 fcitx5 可执行文件验证 keyboard 正常加载。这两类测试覆盖不同层次。

首次干净部署发现四条 `Encode failure`：iPhone Air、macOS Tahoe、Turso、MacBook Neo。它们来自固定数据版本，当前没有修改词库；不能把“中文 smoke 通过”理解为词库毫无问题。具体日志见 `fresh-smoke.log`。

## 主题转换结论

已提供 `prototype/themes/qiwo-my-black/`，来源是本机现有 `weasel.custom.yaml` 中的 `my_black` 配色，转换器使用文本形式读取颜色，保留 8 位颜色的透明度。

- Weasel 默认是 ABGR：`0xFFBA14` 转成 `#14baffff`，即蓝色高亮文字。
- 窗口背景及选中候选背景都是黑色。原交接里的“黄色高亮”描述与配置不符。
- 标签、注释颜色分别映射；窗口圆角用九宫格 SVG 表达。
- 当前 Xvfb 没有桌面合成器，截图不能证明透明圆角在 KDE 上的最终效果。
- 预编辑和候选普通文本在源配置中的颜色不同，Classic UI 的 `NormalColor` 无法按同样方式直接一一对应；该原型优先候选文字颜色。
- `semi_hilite` 悬停行为没有映射；边距只是近似，字体和缩放还需要真实应用验证。
- Classic UI 主题会影响使用它的其他 fcitx5 输入法，首版安装器不能静默更改用户全局主题。

转换其他源文件：

```bash
python3 qiwo-fcitx5/prototype/scripts/convert_theme.py /path/to/weasel.custom.yaml /path/to/theme-output
```

当前转换器支持本项目采用的 `patch/preset_color_schemes/<name>` 扁平路径结构，不宣称支持全部 Weasel 配置形式。

## 尚未验证或实现

- X11 多屏、混合缩放和更多应用；Kate / Firefox 的候选位置及拖动回归见 [addon/APPS.md](addon/APPS.md)。Wayland 登录会话验证后置。
- 终端及更多编辑器/Electron 应用；已测 Kate、Firefox 和 Element，具体结果及限制见 [addon/APPS.md](addon/APPS.md)。
- 按应用“首次默认英文”和“每次重新聚焦强制英文”之间的产品选择。当前复用上游创建会话时应用规则的行为。
- 真实 WebDAV 服务验证、完整升级/卸载回归、更新通道；本机系统安装、启用和配置回退已接入，范围见 [系统接入说明](addon/system/README.md)。
- 与社区 fcitx5-rime 两个 addon 同进程加载。原型只有一个 Rime addon。
- IBus 与 Fcitx 软件包已在本机共存，当前启用 Fcitx；跨版本升级和更多发行版仍需验收。

## 后续实施顺序

齐我 addon、共享自动空格、异步完整同步、助手和设备 ID 联动已接入系统版。本机 X11 安装和切换已完成，后续继续完善 X11：

1. 补齐目标应用与多屏缩放检查，固定首版支持范围，保留浏览器上下文能力不足时的保守处理。
2. 补齐现有 Fcitx 用户配置的迁移策略，以及不同系统版本的安装适配；当前已通过包冲突声明确保与社区 `rime` addon 互斥，两种 Linux 前端数据目录独立。
3. 验证真实 WebDAV 服务、安装、卸载、升级和回退，完成独立文件清单与发布通道，再接入聚合仓和发布仓。
4. Wayland 登录会话及原生应用兼容验证放到后续阶段。

参考材料：工作区原始 `qiwo-fcitx5-handoff.md`；上游 [fcitx5-rime](https://github.com/fcitx/fcitx5-rime)、[主题机制](https://fcitx-im.org/wiki/Theme_Customization)、[Wayland 说明](https://fcitx-im.org/wiki/Using_Fcitx_5_on_Wayland/en)。
