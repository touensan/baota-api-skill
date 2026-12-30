# 宝塔 Rust 站点管理 3.0 调用参考

在 [技能主文件](../SKILL.md) 所在目录操作。下面示例使用 Bash。已有多个面板时把服务器别名加在 rustsite.py 后。

```bash
rustsite_api=(python3 rustsite.py)
"${rustsite_api[@]}" --overview
echo '{"op":"discover"}' | "${rustsite_api[@]}"
echo '{"op":"probe","domain":"order-api","kind":"project"}' | "${rustsite_api[@]}"
```

### 快捷安装应用

优先按[技能主文件](../SKILL.md)使用 `deploy.py`。新面板获准后只导入一次管理器。已装管理器先查 `overview.managerVersion` 与 `appSchemas`，兼容就复用，安装应用不得更换插件。`appCatalog` 返回开源项目和发布入口。新项目可直接导入，无需预先上架。

`rustsite.py` 从标准输入接收 JSON，`options` 自动作为文件提交。写入、上传和检查应用包前先核对授权，附加 `--apply`。上传可用 `--apply --upload /path/to/app.zip --ticket-file /private/ticket.json`。在 `appInspect`、`appInstall`、`appUpdate` 或普通操作 `inspect`、`create` 中使用同一个 `--ticket-file` 补齐上传凭据。用完清理这份临时文件。

1. 先 `appInspect` 核对应用 ID、发行版本、最低管理器版本、用途、指纹与输入项。普通成品 ZIP 要核对发布者 SHA-256。自行编译的程序按成品包导入。管理器自动编译时，先审查源文件和编译目标，单独授权传输与编译。目标可以是同机或其他可信 Linux 环境，[查看配置和资源要求](https://github.com/touensan/baiyun-bt-rustsite/blob/main/BUILD.md#配置同机或远程编译)。
2. `appInstall` 复用凭据，带上 `fingerprint`、`consent=true`、`kind` 和 `domain`。内部项目用 `project` 与项目名。网站用 `website` 与空闲域名。只传清单要求的 `inputs` 和 `database`。敏感内容只从私有文件输入。源码构建按 `buildStatus` 检查结果。
3. 网站在证书授权后调用 `appHttps`，附加 `domain`、`confirm` 等于域名、`revision` 与 `consent=true`。只需重试 HTTPS 时使用 `deploy.py https`，不要重建站点。用 `probe` 核对状态。
4. 更新先确认有备份和授权，用 `appUpdate` 指定同一应用更高版本、最新 `revision`、原项目、来源和指纹。不传初始化表单或数据库。更新失败先核实现场，代码回退不恢复数据库。

[完整接口](https://github.com/touensan/baiyun-bt-rustsite/blob/main/API.md#快捷安装接口) · [应用规范 1](https://github.com/touensan/baiyun-bt-rustsite/blob/main/QUICKSTART.md)

### 2.5 / 2.6 新增与变更操作（自动发现接管、完整 SSL 证书、全域名可删与已接管服务绑域）

| 操作 | 参数和边界 |
|---|---|
| discover | 只读。扫描本机运行中 Rust systemd 服务与独立监听进程及关联宝塔/Nginx 站点，返回 `items`（含 `service`、`unit`、`port`、`discoveredSites`、`managed`、`takeoverable`） |
| takeover | 写入。传 `unit`、可选 `sites`（须来自服务端自动发现）和 `primarySite`，无损登记至 `linked-services.json`，不重启服务 |
| unlink | 原服务写入。传 `kind="project"`、`domain`、`revision`、`confirm=domain`，仅移出列表不停止服务 |
| sslGet / sslCerts | 网站只读。分别查询当前证书详情与宝塔「证书夹」列表（CLI 助手会自动遮挡私钥字段） |
| sslSave / sslClose / sslDeploy / sslRenew | 网站写入。传 `confirm=站点名`、`digest`、`revision`；`sslSave` 须经 multipart 提交 `key`/`csr`；`sslDeploy` 传 `sslHash` 或 `certName` |
| bind / unbind / issue | `bind`/`unbind` 支持 `*.example.com` 和 `:port`；`unbind` 支持删除任意域名（含最后一个域名，自动移除宝塔站点包装但保持 Rust 服务运行，PID 不变）；`issue` 支持 `replace=true` 替换重签且不强制包含初始域名 |
| expose | 支持插件托管 HTTP 项目及已接管的 TCP 系统服务直接绑定新域名并自动创建反向代理，`site` 和 `confirm` 填新域名 |

### 2.4 站点操作

从 overview 取原始 kind、domain、revision。一个系统服务可以关联多个网站，websites 数组的第一项为首选入口。传 site 选择网站，不能把服务标识替换为域名。比如先查询 `{"op":"web","kind":"project","domain":"order-api","site":"app.example.org"}`。网站写入同时提交最新 web 返回的 digest 和当前 revision，每次变更后重新查询。绑定多个域名逐个调用 bind，删除附加域名用 unbind。issue、https 的 confirm 填所选站点主域名。

| 操作 | 参数和边界 |
|---|---|
| expose | 运行中的插件托管 HTTP 项目首次建站，site 和 confirm 填新域名 |
| siteMeta | note 和 edate，日期格式 YYYY-MM-DD，永久传空字符串 |
| siteBackup / siteRestore | 备份 Nginx 站点配置。恢复路由传 history 中的 backup 标识和 confirm 主域名 |
| routeEdit | source、target 均为站内路径，精确匹配。移除传 target=null |
| proxyPath | 仅原服务中有 editable 的路由，index 填 editable 数值，target 填上游路径或空串，不能更换主机和端口 |
| serviceSettings | 查询原服务的当前运行目录、候选 releases 和开机启动 |
| serviceBoot | 原服务写入，enable 为布尔值 |
| switchRelease | 原服务写入，directory 从 releases 的 path 选择，confirm 填服务标识。操作会重启共享的服务 |

原服务只通过管理员私有清单 `/opt/bt-rust-sites/linked-services.json` 登记。每个服务的 entry、port 之外可设置 sites 数组，每项包含 name 和宝塔站点 id，独立 Nginx 入口 id 为 null。switch 为 true 时才允许选择同一服务 releases 下已验证的非特权程序目录。不得传入外部自选单元名。

### 操作顺序

1. 用 overview 返回的 sites 核对 kind、domain、revision、mode。未绑域名的独立项目不会出现在宝塔普通网站列表。读取 build 获取最近任务。日志和命令参数可能有敏感内容，按需局部读取并脱敏。
2. 目录导入先 browse，再 inspect。核对 entries、entry、files、fingerprint 和 builder。若 cargo 为真，确认编译目标和文件传输授权后再提交。环境变量经受保护的标准输入传递。不要把秘密填进命令行、示例或源文件。
3. 成品上传使用 `"${rustsite_api[@]}" --apply --upload /path/to/release.zip --ticket-file /private/ticket.json`，用 --ticket-file 读入 ticket 和 size，依次用于 inspect 和 create 或 publish。分片由助手自动处理。
4. 新建或更新若返回 build，取 build.id 轮询 buildStatus，直到 done 并检查 success。发布后重新查 overview、probe，网站再测试实际 HTTP。出现版本冲突先核对他人改动。解除托管保留网站和数据。没有删除操作。
5. API 原始响应需同时检查 HTTP 和 status，助手在成功时仅输出 data。收到 HTML 或登录提示时检查版本、面板地址、时间同步、API 开关、签名及 IP 白名单。原生签名不覆盖正文，远程仅走 HTTPS。

下面是单次请求的 JSON 示例。读操作直接提交。写操作只在明确授权后替换占位值并逐个执行。

```json
{"op":"inspect","sourceDir":"/www/wwwroot/order-api-src"}
```

```json
{"op":"create","kind":"project","domain":"order-api","sourceDir":"/www/wwwroot/order-api-src","entry":"shop/api","fingerprint":"来自 inspect","cargo":true,"trusted":true,"allowBuild":true,"check":"http"}
```

```json
{"op":"restart","kind":"project","domain":"order-api","revision":"来自最新 overview"}
```

## 操作和参数

项目定位使用 `kind="project"` 和 `domain="项目名"`，网站使用 `kind="website"` 和 `domain="主域名"`。下面的“写入”都要同时传定位字段和从 `overview` 取得的当前 `revision`。操作后重新读取，旧版本号会被拒绝。创建时不需要版本号。布尔值、数字和数组使用 JSON 原生类型。

| op | 参数和用途 |
| --- | --- |
| overview | 无额外参数。返回 platform、sites 和最近的 build，sites 同时包含网站和独立项目 |
| browse | path 留空列出允许的目录根，传绝对路径列出下级文件夹 |
| inspect | 传 sourceDir，或上传返回的 ticket 和 size。返回 entries、entry、fronts 等，目录还返回 fingerprint |
| upload | 传总字节数 size 和偏移 offset，首片从 0 开始，后续带上一次返回的 ticket 和 offset。每片 2 MiB，末片取余量，文件最大 256 MiB。助手用 --upload 完成 |
| create | 传定位字段、程序来源和运行参数。网站自动建站，域名必须未占用 |
| publish | 写入。更换程序或重新编译，传新来源和需要的运行参数 |
| buildStatus | 用 create 或 publish 返回的 build.id 作为 id。后台任务完成后检查 done 和 success。一次一个任务，仅保留最近一次状态 |
| settings | 写入。修改运行参数，成功后重启。提交 env 时保留未指定的变量，用 null 删除指定变量 |
| start / stop / restart | 写入。启动、停止或重启当前版本 |
| probe / logs | 仅传定位字段。运行检查或最近 100 行运行日志，分享前检查敏感内容 |
| rollback | 写入。切回上一版程序及其配置，持久数据不回退 |
| detach | 写入。confirm 填项目名或主域名，停止并解除托管，保留数据和宝塔网站 |
| restore | 写入。重新托管已解除的项目 |
| recover | 写入。仅用于 pending 为真的中断事务，恢复已保存的状态 |
| web | 仅传网站定位字段。查询域名列表、证书覆盖、有效期及 HTTPS 状态 |
| bind / unbind | 网站写入。alias 填域名（支持通配符与 `:port`），解绑时另传 confirm 等于 alias，支持删除含最后一个域名在内的任意域名 |
| issue | 网站写入。申请或替换部署证书，domains 是已解析并绑定的非通配符域名数组。获得明确授权后传 consent=true 和 confirm 等于站点名 |
| https | 网站写入。enable 为布尔值，confirm 等于主域名。开启前证书须有效并覆盖全部域名 |

### 程序来源与参数

- 内置示例传 `sample=true`。服务器目录传 `sourceDir`、`fingerprint`、`entry` 和 `trusted=true`。源码再传 `cargo=true`、`allowBuild=true`，可选 `features` 字符串数组和 `noDefault` 布尔值。
- 上传成品先用 --upload，再用 inspect，确认后把返回的 ticket、size 和选定的 entry 及 trusted=true 传给创建或发布。上传凭据在发布过程中会被消费。
- 运行参数包括 `check`（http、tcp 或 worker，网站只用 http）、`port`（0 自动）、`health`、`cwd`、`args` 数组、`env` 对象、`boot`、`restart`（no、always、on-failure）、`memory`（MiB）和 `cpu`（100 为一核）。发布可传版本名 `version`。
- 网站前后端分离在创建或发布时传 `frontend` 相对目录、`prefix` 接口前缀、`strip` 是否去掉前缀、`spa` 是否开启单页路由回退。更新时重新传入这些字段。
