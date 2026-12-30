# 宝塔 API Skill

用 **Codex 或 Claude Code** 操作自己的宝塔面板。可以只检查面板，也能全自动安装 [Rust 站点管理器](https://github.com/touensan/baiyun-bt-rustsite) 或直接搭好 [RustIDC](https://github.com/touensan/RustIDC) 网站。管理器只安装一次。每个应用独立下载，支持无域名服务和需要数据库、HTTPS 的网站。

## 先准备一台服务器

已经有宝塔面板就[直接检查环境](#先看需要什么环境)。只想把 Skill 装到自己的电脑上，可以先[复制安装提示词](#把下面这段提示词发给助手)。

**如果还没买服务器，我们极力推荐[雨云](https://www.rainyun.com/awa_?s=btapi)。**

[![雨云新人优惠，邀请码 awa](docs/images/rainyun-offer.png)](https://www.rainyun.com/awa_?s=btapi)

[前往雨云注册](https://www.rainyun.com/awa_?s=btapi)（推广链接），邀请码 **`awa`**。注册未满 3 个月并绑定微信的用户可按[活动规则](https://www.rainyun.com/docs/platform/reward/agent)领取首月五折券，适用产品和实际折扣以结算页为准。 通过推广链接注册，我们可能获得返佣。

在雨云「云产品 → 云服务器（RCS）」里选 Linux x86_64。搭小型网站可从 **2 核、4 GB 内存、60 GB SSD** 起步，选[普通独立公网 IPv4](https://www.rainyun.com/docs/products/rcs/manual/ip)。预装宝塔后等服务器显示「运行中」，点「管理面板」。[雨云官方图解](https://www.rainyun.com/docs/products/rcs/buy/start) · [新机器没有预装宝塔时怎么装](https://docs.bt.cn/getting-started/quick-installation-of-bt-panel)

## 先看需要什么环境

**执行助手的电脑**需要能访问 GitHub 和目标面板，使用 Python 3.10+，只用标准库。推荐使用本地 Codex CLI、Codex 桌面端或 Claude Code，执行机的公网出口要能固定到一个可信 IP。

**目标服务器**需要宝塔 Linux 面板 **13.x** 主账号，可访问的 HTTPS 面板根地址、端口和有效证书。只查询面板或安装管理器无需 MySQL。管理器面向 Linux x86_64 和 systemd，建站需要 Nginx（验证版本 1.24.0）。只运行内部服务时可省去域名和 Nginx。运行预编译程序不用安装 Rust。

**直接搭建 RustIDC** 另需一个已解析、未建站的域名，网站放行 80/443。本机 MySQL 用 3306、InnoDB，推荐 8.4，兼容 8.0 和 5.7.43 起的 5.7。程序自动建立 utf8mb4 数据库。网站和数据库所在磁盘各建议留 21 GiB 以上可用空间，并保留超过 10% 的空间和 inode。发布包使用 Rust 1.98.1、Node.js 22.23.3 构建，站长不用安装这些工具。

已用 RustIDC v0.1.0 在 **MySQL 5.7.43、8.0.46、8.4.13** 的独立空库验证建表、创建管理员和去掉初始密码配置后重启。其他小版本没有逐一验证。一键安装不支持 MySQL 5.6、5.7.42 及更早版本、9.x、MariaDB、PostgreSQL、SQLite 或远程数据库。如果现有 MySQL 版本不兼容，请另选服务器，避免影响其他网站。

![软件商店环境示意](docs/images/guide-environment.png)

**先分清两个 IP。** 域名解析填网站服务器的公网 IP。宝塔 API 白名单填运行 Codex 或 Claude Code 那台设备的出口 IP，下一步助手会帮你查。

## 把下面这段提示词发给助手

```text
请从 https://github.com/touensan/baota-api-skill
从 Releases 下载最新正式版，检查源码，按当前客户端安装一次。
Codex 用 python3 install.py codex
Claude Code 用 python3 install.py claude
已有同名 Skill 就保留它。进入本次下载的 baota-panel 目录读 SKILL.md，
运行 python3 bt_api.py public-ip，告诉我白名单该填的 IP。
只装本地 Skill，等我配置好宝塔再连。
```

如果同名 Skill 已存在，后续操作请助手直接使用这次下载的正式版里的 `baota-panel` 目录。原有 Skill 和私有配置都可以保留。

助手会从本次运行脚本的设备向 [ipify](https://www.ipify.org/) 查询公网 IPv4，查询时不发送密钥或面板地址。记下结果，下一步要用。若没有固定的可信出口，建议走[不开 API 的手动安装](https://github.com/touensan/RustIDC/blob/main/docs/baota.md#手动安装)。

## 在宝塔里授权

1. 用宝塔主账号进入 **设置 → 常用设置**，找到「API 接口」，打开开关后点 **API 接口配置**。有些版本直接显示「面板 API」。已启用的面板无需重置密钥。

![打开 API 接口配置](docs/images/guide-api.png)

2. 在 **IP 白名单** 中另起一行，粘贴助手刚才查到的公网 IP，点「保存」。在电脑执行就填电脑的出口 IP，在远程开发机执行就填远程开发机的出口 IP。图中的 `203.0.113.24` 是示例。不要照抄、删除已有项或允许所有 IP。

![授权调用方的 IP，每行一个](docs/images/guide-ip.png)

3. 复制「接口密钥」，按下面的方法交给工具。不要发到聊天、截图、网页表单或 Git 仓库。面板 API 具有管理权限，只授权可信设备。[宝塔官方 API 文档](https://docs.bt.cn/user-guide/config/common/panel-api)

## 密钥怎么交给工具

- **助手有安全输入功能**时，使用受保护的密钥输入，优先把密钥保存为仅本人可读的临时文件，由助手把路径传给 `BT_API_KEY_FILE`。面板根地址用 `BT_PANEL_URL`。密钥值也可通过私密环境变量 `BT_API_KEY` 提供。
- **没有安全输入功能**时，在自己电脑的终端运行下面对应的一条命令。将示例地址换成面板 HTTPS 地址和端口，去掉末尾的登录入口路径。粘贴时屏幕不会显示密钥，按回车保存。不要把密钥写在命令里。

Codex 用户运行

```sh
python3 ~/.agents/skills/baota-panel/bt_api.py connect https://panel.example.com:8888
```

Claude Code 用户运行

```sh
python3 ~/.claude/skills/baota-panel/bt_api.py connect https://panel.example.com:8888
```

隐藏输入会在 `~/.config/baota-panel/` 新建 `servers.json` 和 `panel.key`，保留已有配置。Linux/macOS 使用 600 文件权限，Windows 请确认个人目录访问权限。多台面板可以参考[配置样例](baota-panel/servers.example.json)。私有 CA 用 `BT_CA_FILE` 或 `ca_file`，证书域名必须匹配。

## 选择一段安装提示词

把示例面板地址、域名和邮箱换成自己的。**想装 RustIDC 直接用第二段即可。**

### 只装管理器

```text
我授权在 https://panel.example.com:8888 通过宝塔 API
全自动安装最新正式版 Rust 站点管理器。用 baota-panel 的
deploy.py manager，先检查面板，再加 --apply 安装。
密钥用安全输入或私有文件，聊天里不要显示密钥。
如果已安装就告诉我版本，不覆盖旧插件。
验证管理器接口。到这里结束，不建站、不建库。
```

成功后在「软件商店 → 已安装」找到「Rust 站点管理」，点「设置」。这一步不会创建网站。

### 全自动安装 RustIDC

```text
我授权在 https://panel.example.com:8888 上用宝塔 API
全自动安装 Rust 站点管理器和 RustIDC 新站。
域名 idc.example.com，管理员邮箱 admin@example.com。
我有权使用该域名，同意新建独立数据库、启动服务、
申请 Let's Encrypt 免费证书并强制 HTTPS。
密钥用安全输入或私有文件，不发到聊天中。
用本次下载的 baota-panel/deploy.py 先检查面板。
已有兼容管理器就直接复用，独立下载并校验最新 RustIDC 快捷包。
碰到已有站点或需要升级旧插件就停下，保留原数据。
完成后验证首页、后台入口和健康检查。
告诉我后台网址和密码文件位置，不要显示密码。
```

默认把随机管理员密码保存到**运行脚本的设备**上，助手只告诉你文件位置。本人打开文件后转存到密码管理器，确认可登录再删除临时密码文件。如需自定密码，可通过 `RUSTIDC_ADMIN_PASSWORD_FILE` 指定私人文件。

![后台入口示例，使用安装时的邮箱和密码登录](docs/images/plugin-done.png)

### 安装无域名应用

以 [Pulse](https://github.com/touensan/baiyun-bt-rustsite/tree/main/examples/pulse) 为例。它只在本机提供健康检查，无需 MySQL、Nginx 或域名。

```text
我授权在 https://panel.example.com:8888 上用宝塔 API
安装一个本机 Rust 服务，项目名 pulse。已有管理器就复用，
没有才安装。不要升级或降级已有管理器，不建站、不建库。
从 https://github.com/touensan/baiyun-bt-rustsite/releases/tag/pulse-v1.0.0
下载 pulse-linux-x86_64.zip 和 SHA256SUMS，核对文件摘要。
用本次下载的 baota-panel/deploy.py app 先检查，再用
--project pulse、--app-zip、--app-sha256 和 --apply 安装。
完成后告诉我运行状态和本机端口。不要在聊天中显示密钥。
```

其他项目可在[应用市场](https://github.com/touensan/baiyun-bt-rustsite/blob/main/APPS.md)找到发布入口。替换上面的项目、地址和文件名，按开发者要求提供授权和参数。使用专为站点管理器制作的独立应用 ZIP。

![应用市场提供开源项目、下载和导入入口](docs/images/app-market.png)

<details>
<summary>开发者拿到 Cargo 源码时怎么选</summary>

可以在自己的电脑或有余量的服务器里编译，做成匹配 Linux 服务器架构的独立 ZIP。将 ZIP 和 SHA-256 交给助手，走上面的成品安装流程。无需让面板连接自己的电脑。

让管理器代为编译时，先[核对可用内存、负载、磁盘与任务上限](https://github.com/touensan/baiyun-bt-rustsite/blob/main/BUILD.md#管理器自动编译的资源检查)，并配置 SSH 编译环境。它可以设在宝塔所在的服务器或另一台可信机器。确认源码、目标机器和文件清单后，再明确授权助手使用 `--allow-build`。普通成品包无需这个参数。

</details>

## 安装后收回临时权限

安装后移除本次临时加入的 IP。若只为这一次安装开启 API，且没有其他服务依赖它，可以关回去。请把接口密钥当作面板管理权限保管。[宝塔官方 API 说明](https://docs.bt.cn/user-guide/config/common/panel-api)

## 出现问题怎么办

- **IP 校验失败**时核对宝塔实际看到的 IP。更换网络或开启代理后，出口可能变化。确认 IP 属于自己后再修改白名单。
- **证书不受信任或收到登录页**时，核对面板域名、端口、面板 SSL、授权 IP 和两台机器的时间。不要关闭证书校验。
- **已有管理器或网站**时，工具会复用支持规范 1 的 3.0.0 或兼容新版，拒绝覆盖同名项目。旧版请先备份配置、网站和数据库，保留旧包。确认备份并授权后，可用 `python3 deploy.py manager --upgrade-manager --apply` 将 2.6.0、2.7.0 或 3.0.0 及以上版本升级到最新正式版。若宝塔正在导入其他插件或临时目录有文件，请先核对状态。
- **网站已创建但 HTTPS 失败**时检查域名的 A / AAAA 记录与 80、443 端口。请告诉助手「只为我的域名重试 HTTPS，不重建网站、数据库，不替换现有证书」。
- **请求超时**时先去插件和网站列表查看结果。程序不会自动删除数据库或重复提交。

## 手动安装和常用命令

[从 GitHub Releases 下载 Skill 源码 ZIP](https://github.com/touensan/baota-api-skill/releases/latest)，解压后进入项目目录。如果在中国大陆访问 GitHub 时下载缓慢或连接不稳定，可改用[夸克网盘备用下载](https://pan.quark.cn/s/34c37a280866)。

从本仓库根目录运行 `python3 install.py codex` 或 `python3 install.py claude`，同时安装用 `python3 install.py both`。只复制公开清单里的 Skill 文件，不修改已有同名 Skill。新会话中可用 `$baota-panel` 或 `/baota-panel`。参考 [Codex Skills](https://developers.openai.com/codex/skills/) 和 [Claude Code Skills](https://code.claude.com/docs/en/skills)。

在 `baota-panel` 目录中运行。默认仅执行只读检查，添加 `--apply` 才执行安装。新站还需 `--accept-https` 表示同意申请证书。

```sh
python3 bt_api.py system
python3 bt_api.py list-sites
python3 deploy.py manager
python3 deploy.py rustidc --domain idc.example.com --email admin@example.com
python3 rustsite.py --overview
```

新装或单独升级时，工具读取[管理器最新正式版](https://github.com/touensan/baiyun-bt-rustsite/releases/latest)，按版本下载 rustsite.zip 并核对 GitHub 发布的 SHA-256。校验失败即停止。离线 `--zip` 支持已内置摘要的 3.0.1 和 3.0.0。

**新版遇到问题时**，可从 [Skill 历史版本](https://github.com/touensan/baota-api-skill/releases) 下载上一版，在独立目录运行。管理器请从[发布记录](https://github.com/touensan/baiyun-bt-rustsite/releases) 选择上一版 rustsite.zip，确认数据兼容后在宝塔手动导入。若数据格式有变化，请按升级前备份恢复。脚本不会自动降级。

RustIDC 从其[最新发布](https://github.com/touensan/RustIDC/releases/latest)选择与版本对应的独立快捷包并校验摘要，缺包时停止。离线可指定 `--app-zip` 和 `--app-sha256`。其他应用、源码授权和单独升级管理器的参数见 [Skill](baota-panel/SKILL.md) 和 [Rust 管理接口](baota-panel/references/rustsite.md)。

本仓库为自用 Skill 的公开版，已移除服务器配置、内部取密逻辑与客户资料。宝塔导航图是操作示意，插件图使用示例数据。已验证宝塔 13.0.0 只读签名调用、隔离导入流程、真实 RustIDC 与 MySQL、Nginx 和临时 HTTPS。导入接口与证书签发方在隔离测试中模拟，未在公网执行实装签证。

[MIT 许可](LICENSE) · 社区项目，与宝塔官方无隶属关系。

问题反馈：[wsygxb@qq.com](mailto:wsygxb@qq.com)

<details>
<summary>微信</summary>

<img src="docs/contact/wechat-feedback.jpg" width="240" alt="微信二维码">

</details>
