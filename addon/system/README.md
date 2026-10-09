# X11 系统接入（Ubuntu 26.04 amd64）

系统版通过 Ubuntu 的 Fcitx5、im-config 和真实桌面 D-Bus 运行。GTK / Qt 输入模块安装到系统标准目录，普通应用直接使用输入法；不需要先打开试用窗口，不依赖工作区路径。

## 构建与安装

首次从 Git 克隆时先按 [固定源码构建说明](../../BUILDING.md) 获取依赖并构建；以下命令用于已有构建依赖的工作区。

在工作区根目录运行：

```bash
python3 qiwo-fcitx5/addon/build.py --with-companion --system
python3 qiwo-fcitx5/addon/companion-build.py
python3 qiwo-fcitx5/addon/app-dependencies.py
python3 qiwo-fcitx5/addon/system/package.py
sudo apt-get --no-remove --no-install-recommends install ./local-artifacts/qiwo-fcitx5-system/qiwo-fcitx5_0.1.3_amd64.deb
```

本地包包含齐我 Rime 扩展、数据、同步程序、助手，以及修复了 X11 候选位置的 GTK3 / Qt6 模块。Fcitx 运行时、设置工具和 GTK2 / GTK4 / Qt5 模块使用发行版软件包。

内部 addon ID 仍为 `rime`。包声明与社区 `fcitx5-rime`、原版 GTK3 / Qt6 模块冲突并提供相应能力，避免两份插件争用同一位置。安装命令使用 `--no-remove`，已有冲突包时会停止，需要先处理冲突，不会自动移除原输入法。

Qt6 模块与 `qt6-base-private-abi (= 6.10.2)` 匹配。系统升级到其他 Qt 私有 ABI 时，需要重新构建适配的软件包。当前包只针对上述系统组合，不是通用 Linux 包。

## 启用

以桌面用户运行，不要加 sudo：

```bash
# 从已关闭的原试用实例迁移设备 ID、词库和 WebDAV 配置：
qiwo-fcitx5-setup enable --import-trial /absolute/path/to/local-artifacts/qiwo-fcitx5-companion/trial
# 或为首次安装创建新的 Fcitx5 用户目录：
qiwo-fcitx5-setup enable
qiwo-fcitx5-setup status
```

启用脚本配置 im-config 和 KDE X11 环境，启动系统 Fcitx5。已有其他 Fcitx 用户配置时会拒绝覆盖；重复启用不重写词库或用户偏好。迁移必须先关闭整个试用窗口，避免复制正在使用的数据库。Rime 的绝对同步目录会改为正式目录，设备 ID 保持不变。IBus 的词库和配置不迁移、不删除。

- Rime 用户目录：`~/.local/share/fcitx5/rime/`
- 同步设置：`~/.config/fcitx5/conf/qiwo-webdav.json`，权限 `600`
- 启用记录与原配置备份：`~/.local/state/qiwo-fcitx5/`
- 助手：应用菜单的“齐我输入法设置”，或 `qiwo-fcitx5-assistant`
- 托盘入口（`.4` 起）：选中齐我输入法后，右键 Fcitx 托盘图标 → “齐我助手”

支持 XDG 自定义目录。上述为默认路径。已打开的应用可能保留原输入模块；重新打开应用，或保存工作后重新登录 X11，完成全会话环境切换。脚本不会自动注销桌面。

首次启动会在正式目录重新部署方案和词库，可能需要数十秒。启动成功表示桌面服务已建立，输入验收还需等待方案部署完成。

## 定时自动同步（0.1.3 起）

在齐我输入法设置中填写自动同步间隔并保存：0 关闭，1–10080 分钟。旧配置默认关闭，不会因升级自动连接服务器。设置约 5 秒内生效，首次等待一个完整间隔；手动或自动同步结束（包括取消、失败）后重新计时。网络失败按同一间隔重试，不补跑休眠期间错过的周期。

调度由 Fcitx5 本体执行，关闭助手仍有效；退出 Fcitx5 后停止，下次启动重新计时。正在组词、Rime 维护、部署、修改设备 ID 或安装更新时延后执行，使用手动同步相同的锁与完整同步流程。关闭自动同步不取消已经开始的任务，可在助手中单独取消。

开发回归：`addon/tests/auto_sync.cpp` 验证计时、延后、重试和关闭；`python3 qiwo-fcitx5/addon/tests/desktop_auto_sync.py` 在私有 X11 / D-Bus 及临时用户目录验证无助手时定时触发、更新期间延后和实时关闭，不使用真实同步账号。

## 应用内更新（0.1.2 起）

从应用菜单打开“齐我输入法设置”，会自动检查 `fcitx5-v*` 正式发布；也可点击“检查更新”，或从输入法托盘菜单进入“检查更新”。有新版本时点击“立即更新”，完成系统授权后，程序会恢复输入法并重新打开新版助手。

更新先核对版本、架构、发布地址、下载大小和 SHA-256，再检查 APT 安装条件。当前输入、同步、部署或内容管理未结束时不能安装。输入法进程完全退出后才备份词库，随后通过系统 APT 安装，保留设备 ID、学习数据及同步配置。下载或校验失败不会关闭输入法；取消授权后恢复原实例。未保存的设置须先保存，避免重启助手时丢失修改。

首次从 0.1.1 升级，需要手动安装一次 0.1.2；旧版助手未包含更新组件。后续更新可直接在设置窗口中完成。隔离运行环境和私有测试总线不安装系统更新。

更新状态、日志和保留的词库备份位于 `~/.local/state/qiwo-fcitx5/updater/`，支持 XDG 自定义状态目录。只有桌面用户可读取这些文件，更新过程不访问 GitHub CI 密钥，也不运行 WebDAV 同步。

## 回退、卸载与升级

```bash
qiwo-fcitx5-setup rollback
# 保存工作后重新登录 X11，完整恢复原输入法环境。
sudo apt-get remove qiwo-fcitx5
```

回退会恢复原 im-config 和本脚本修改过的入口、KDE 环境配置；若这些文件后来被用户修改，会拒绝覆盖并给出路径。正式 Fcitx5 的词库、设备 ID 和同步设置保留，可再次启用。软件包卸载不删除用户词库；Fcitx 的发行版依赖也不会自动移除。应先回退，再卸载。

升级时先完成正在进行的输入和同步，关闭齐我助手并退出 Fcitx5，等待进程完全退出后再备份词库、安装新包，最后运行 `qiwo-fcitx5-setup enable`。可用 `pgrep -x fcitx5` 检查进程是否仍在；D-Bus 接口消失时，LevelDB 可能还在关闭和写入，不能据此开始复制词库。启用脚本识别已配置实例，保留已有偏好和数据。

### 0.1.1 升级验收

版本号统一为 `主版本.次版本.修订号`。`0.1.1` 高于此前的 `0.1.0+日期` 本地包，APT 可以正常升级，不需要降级参数。

本机已从 `0.1.0+20260925.5` 升级到 `0.1.1`：旧引擎完全退出后备份并校验 516 个 Rime 文件，安装期间用户文件与同步配置保持一致，设备 ID 和登录启动配置保留。重启后，普通 Qt6 和 GTK3 验证窗口均经 `/usr` 下的系统输入模块输入“你好”。相关日志保留在工作区 `local-artifacts/repo-delivery/upgrade-0.1.1.log` 和 `system-input-0.1.1.log`。

重启系统后进入新的 X11 会话，未手动启动输入法即检测到系统 Fcitx5 与齐我引擎已运行；用户会话的 GTK／Qt 输入环境正确，原生 Rime 设备 ID 和同步配置保留。新会话中的 Qt6、GTK3 验证窗口均经系统模块输入“你好”。升级与重登自动启动验收通过，记录见工作区 `local-artifacts/repo-delivery/relogin-0.1.1-initial.json` 和 `relogin-0.1.1-input.log`。Wayland 验证后置。以下日期版说明保留为历史记录。

`0.1.0+20260925.3` 是助手与同步程序的更新，取消空间迁移，改为现有目录的设备残留清理。
相对 `.2`，包内只有这两个可执行程序及构建记录的内容发生变化；输入模块、共享词库和
配置入口逐文件核对一致。此更新可在同步空闲、助手已关闭时安装，无需重启 Fcitx5 或重新部署。
安装后从“齐我输入法设置”进入“管理同步内容”，应看到“预览清理此设备残留”，不再出现“管理空间”。
工作区试用构建与 `/usr/lib/qiwo-fcitx5/` 正式安装相互独立，更新前者不会自动更新后者。

`0.1.0+20260925.4` 合并上述更新，并在原生输入法状态菜单第一层增加“齐我助手”。
该动作使用 `/usr/bin/qiwo-fcitx5-assistant`，继承当前会话并明确选择 Fcitx 前端。
此包还更新了 Rime 插件，因此安装后须在完成当前输入、同步空闲时重启 Fcitx5，菜单才会刷新。

## 验证

```bash
python3 qiwo-fcitx5/addon/tests/test_system_setup.py
```

测试覆盖词库与设备 ID 迁移（包括 LevelDB 写前日志）、绝对同步目录修正、密码原样保留、重复启用、回退后重新启用、拒绝覆盖现有数据与后续修改。实际系统验收还应确认：会话总线的齐我接口可用、模块来自 `/usr`、普通应用能输入中文、助手读取正式目录，以及重新登录后的自动启动。

X11 已知边界：Firefox GTK 不可靠的周围文本和 Element 无周围文本能力仍保守处理；多屏混合缩放及 Snap 权限需独立验收。Wayland 验证后置。

## 本机接入结果（2026-09-25）

已安装 `qiwo-fcitx5 0.1.0+20260925.2` 和 Fcitx5 5.1.19，启用真实桌面 D-Bus、XIM 及工具包前端，原 IBus 守护进程退出，原配置和数据保留。试用目录的 Rime 设备 ID、学习数据及同步配置已迁移到正式目录，原密码字节与 `600` 权限核对通过。

真实 X11 桌面中，经 systemd 用户会话环境启动的普通 KDialog（Qt6）和 GTK3 控件均输入并返回“你好”；进程确认加载 `/usr` 下的输入模块，未使用私有总线、临时 XDG 配置或自定义模块缓存。系统 Fcitx 的映射库中没有工作区路径。桌面面板已刷新并继承 Fcitx 环境，正式助手已从 `/usr/lib/qiwo-fcitx5/qiwo-companion` 打开。旧试用桌面快捷方式已转为设置入口，旧试用菜单项隐藏。

日志与验收记录：`local-artifacts/qiwo-fcitx5-system/system-install.log`、`system-enable.log`、`system-input-result.json`、`system-input-test.log`、`setup-unit-tests.log`。配置迁移与回退单元测试通过；没有为了验证自动启动而注销用户桌面，也未向真实 WebDAV 服务发起同步。首轮自动输入检查返回拼音，延长测试窗口的输入事件等待后，Qt / GTK 检查通过；不能据此认定首轮失败由部署造成，验收脚本同时增加了显式方案就绪检查。

`.5` 更新助手和同步程序：清理预览包含目录，文件删除后由深到浅移除空设备目录；
已空的设备也可单独预览清理。非空目录保留，`sync/` 根目录、本机目录和备份不会删除。
执行期间仍须暂停其他设备同步。本次插件未变，关闭并重新打开助手即可使用新功能。
