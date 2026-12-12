# 从固定源码构建 X11 系统包

当前目标为 Ubuntu 26.04 amd64，Fcitx5 5.1.19、Qt 6.10.2。其他发行版或 Qt 私有 ABI 需要新的依赖锁和实机验收。源码版本及 deb 下载校验和均固定，实际 Rust 编译器写入构建记录；不宣称字节级可复现。

## 获取源码

在一个空工作目录中执行：

```sh
git clone https://github.com/LeaWron/qiwo-fcitx5.git
python3 qiwo-fcitx5/tools/sources.py
```

工具按 `sources.lock.json` 中的 HTTPS 地址拉取兄弟目录。助手仓库公开前需要读取权限，公开后可匿名拉取。不需要克隆整个 Android 工程，也不会切换或覆盖已有仓库。已存在但提交不符、工作区不干净或子模块不匹配时，会停止并报告路径。

## 构建

安装 `.github/workflows/package.yml` 中列出的 Ubuntu 构建依赖，并安装 Rust stable，然后运行：

```sh
bash qiwo-fcitx5/tools/build-system.sh
python3 qiwo-fcitx5/tools/source-bundle.py
```

输出位于 `local-artifacts/qiwo-fcitx5-system/`，包括 deb、固定版本源码包、`SHA256SUMS` 和构建记录。构建与测试不会启用系统输入法。安装、设备 ID 及词库迁移见 [系统接入说明](addon/system/README.md)。

源码包从 Git 提交导出，包含助手子模块；不会收录用户词库、WebDAV 配置、本机验证记录或构建缓存。源码包中的各目录可阅读和审计；若要重新运行带 Git 校验的构建入口，请先按锁文件克隆对应仓库。

## CI 与发布

版本采用 `主版本.次版本.修订号`（如 `0.1.1`），deb、发布标题及 `fcitx5-v0.1.1` 标签保持一致，不再把日期和构建次数写入版本号。首次使用此规则的 `0.1.1` 可直接升级此前的 `0.1.0+日期` 本地包。

普通推送执行 Python 语法、依赖锁、迁移回退和主题测试。完整构建由手动触发或 `fcitx5-v<deb版本>` 标签触发，在 Ubuntu 26.04 容器中运行，标签必须与 `addon/system/package.py` 的 `VERSION` 完全一致。

完整构建使用以下仓库凭据。

- `QIWO_COMPANION_DEPLOY_KEY` 在 `qiwo-companion` 公开后可省略。默认直接通过 HTTPS 拉取，配置该只读部署密钥时仅助手仓库改用 SSH。
- `QIWO_RELEASES_TOKEN`：写入 `LeaWron/qiwo-releases` 的权限，用于完整构建中的发布权限验证及标签构建的附件上传。

完整构建会先创建一个临时发布草稿、上传固定测试附件，再删除该草稿，验证发布凭据的实际写入权限；源码密钥仅用于拉取锁文件中固定的助手提交，SSH 主机密钥通过 GitHub HTTPS 元数据核验。凭据不写入源码或日志。

成功后上传构建附件；标签构建会在统一下载仓库创建草稿，附安装包和校验和。完整源码包包含助手源码，仅作为构建附件保留，不上传到公开下载仓库。公开 Fcitx5 仓库前应先确认助手源码可以公开。已有同名发布会停止，避免无意替换已发布附件。草稿检查完成后再发布给用户。

本机也可在完整构建、源码归档及校验后执行：

```sh
python3 qiwo-fcitx5/tools/publish.py fcitx5-v0.1.4
```

0.1.2 起，设置助手从 `fcitx5-v*` 正式通道检查并安装 deb 更新，助手随输入法一同升级。发布附件必须保留准确的文件名和 GitHub SHA-256 digest；草稿和预发布版本不进入应用内通道。不要将 IBus 的 `lin-v*` 安装包用于升级 Fcitx5。

助手与桌面各端共用 `companion-v*` 通用发布基线。锁文件同时记录助手源码提交和通用标签；本地编译前核对源版本，正式发布前校验公开的 `companion-manifest.json`。通用三端发布未完成、缺少附件或源码不匹配时，Fcitx5 不得先公开。
