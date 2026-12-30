"""Install RustSite and RustIDC using authenticated Baota APIs only."""
import argparse
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import secrets
import tempfile
import time
from urllib.parse import urljoin, urlsplit

import bt_api as bt
import rustsite

MIN_MANAGER_VERSION = "3.0.0"
MANAGER_REPO = "touensan/baiyun-bt-rustsite"

OFFLINE_MANAGERS = {
    "116ceb6e9e12cfd93fbe15cf1136b4e2a2c6dae16483d0d6be93836d003acfe6": MIN_MANAGER_VERSION,
    "a87917ed0c1e201857b8b5fb358e3da1d894f1610b8b2454381076576a3d0c03": "3.0.1",
}
OFFLINE_SITE = "357ca035009cfc11ebec3af21e12fac97ccef372f2eaa9ea75a9e9ccfe5a21ef"
PANEL = "/www/server/panel"
LIMIT = 16 * 1024**2


def version_key(value):
    bt.require(isinstance(value, str) and re.fullmatch(r"[0-9]{1,9}(\.[0-9]{1,9}){2}", value), "无法确认管理器版本。")
    return tuple(map(int, value.split(".")))


def download(url, limit):
    for _ in range(5):
        u = bt.parse_origin("https://" + urlsplit(url).netloc)
        bt.require(urlsplit(url).scheme == "https" and u.hostname in {
            "github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"
        } and u.port in (None, 443), "下载地址异常。")
        conn = http.client.HTTPSConnection(u.hostname, timeout=90)
        try:
            path = urlsplit(url)
            conn.request("GET", path.path + ("?" + path.query if path.query else ""),
                         headers={"User-Agent": "baota-panel-skill"})
            res = conn.getresponse()
            if res.status in (301, 302, 303, 307, 308):
                url = urljoin(url, res.getheader("Location"))
                continue
            bt.require(res.status == 200, "无法下载文件，请检查发布页或使用已验证的本地 ZIP。")
            data = res.read(limit + 1)
            break
        finally:
            conn.close()
    else:
        raise bt.Error("下载跳转过多，已停止。")
    bt.require(len(data) <= limit, "文件过大。")
    return data


def latest_manager():
    conn = http.client.HTTPSConnection("api.github.com", timeout=25)
    try:
        conn.request("GET", f"/repos/{MANAGER_REPO}/releases/latest",
                     headers={"User-Agent": "baota-panel-skill"})
        response = conn.getresponse()
        bt.require(response.status == 200, "无法获取管理器最新正式版，未安装。")
        release = json.loads(response.read(1024**2))
    finally:
        conn.close()
    tag = release.get("tag_name")
    bt.require(release.get("draft") is False and release.get("prerelease") is False
               and isinstance(tag, str) and tag.startswith("v")
               and version_key(tag[1:]) >= version_key(MIN_MANAGER_VERSION), "无法确认管理器正式版。")
    items = [a for a in release.get("assets", []) if a.get("name") == "rustsite.zip"]
    bt.require(len(items) == 1 and re.fullmatch("sha256:[a-f0-9]{64}", items[0].get("digest") or ""),
               "管理器正式版缺少唯一安装包或摘要，未安装。")
    return tag[1:], items[0]["digest"][7:]


def package(file, installed=None):
    if file:
        bt.require(file.is_file() and not file.is_symlink() and file.stat().st_size <= LIMIT, "请选择官方插件 ZIP。")
        data = file.read_bytes()
        target = OFFLINE_MANAGERS.get(hashlib.sha256(data).hexdigest())
        bt.require(target, "离线插件不在已验证版本中，未上传。")
        return target, data
    target, checksum = latest_manager()
    if installed and version_key(installed) >= version_key(target):
        return installed, None
    data = download(f"https://github.com/{MANAGER_REPO}/releases/download/v{target}/rustsite.zip", LIMIT)
    bt.require(hashlib.sha256(data).hexdigest() == checksum, "安装包 SHA-256 不匹配，未上传。")
    return target, data


def exists(panel, parent, filename):
    reply = panel.call("/files?action=CheckExistsFiles", {"dfile": parent, "filename": filename})
    bt.require(isinstance(reply, list) and (not reply or len(reply) == 1 and reply[0]["filename"] == filename),
               "无法确认插件目录状态，已停止。")
    return bool(reply)


def plugin_version(panel):
    if not exists(panel, PANEL + "/plugin", "rustsite"):
        return None
    data = panel.call("/files?action=GetFileBody", {"path": PANEL + "/plugin/rustsite/info.json"})
    meta = json.loads(data["data"])
    bt.require(meta["name"] == "rustsite" and re.fullmatch(r"\d+\.\d+\.\d+", meta["versions"]),
               "已有同名目录且无法确认版本，不覆盖。")
    return meta["versions"]


def install_plugin(panel, installed, file, upgrade):
    if installed:
        compatible = version_key(installed) >= version_key(MIN_MANAGER_VERSION)
        if compatible and not upgrade:
            return installed
        bt.require(upgrade and (compatible or installed in ("2.6.0", "2.7.0")),
                   "保留已安装的插件。仅在备份并明确授权后单独运行 manager --upgrade-manager。")
    target, data = package(file, installed)
    if installed and version_key(installed) >= version_key(target):
        return installed
    print("准备安装管理器", target)
    # BT uses a single shared staging area and clears it on every plugin import.
    if exists(panel, PANEL, "temp"):
        tmp = panel.call("/files?action=GetDir", {"path": PANEL + "/temp", "p": 1})
        bt.require(tmp["PATH"] == PANEL + "/temp" and tmp["DIR"] == [] and tmp["FILES"] == [],
                   "宝塔插件临时目录正在使用或留有文件，未覆盖。请先核实进行中的插件操作。")
    meta = panel.call("/plugin?action=update_zip", {"name": "rustsite"},
                      files={"plugin_zip": ("rustsite.zip", data, "application/zip")}, timeout=120)
    stage = PANEL + "/temp/rustsite"
    bt.require(meta.get("name") == "rustsite" and meta.get("versions") == target and meta.get("tmp_path") == stage
               and str(meta.get("old_version")) == (installed or "0"), "插件名称、路径或版本变化，未确认导入。")
    bt.require(plugin_version(panel) == installed, "插件状态已变更，请重查。")
    reply = panel.call("/plugin?action=input_zip", {"tmp_path": stage, "plugin_name": "rustsite"}, timeout=120)
    bt.require(reply.get("status") is True and plugin_version(panel) == target, "导入未确认，请在软件商店核对版本。")
    return target


def validate_site(domain, email):
    bt.require(1 < len(domain.split(".")) <= 25 and len(domain) <= 180 and not domain.split(".")[-1].isdigit()
               and all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", name) for name in domain.split(".")),
               "请提供空闲网站域名，去掉协议、路径和端口。")
    if email is not None:
        bt.require(len(email) <= 190 and re.fullmatch(r"[a-zA-Z0-9._+-]+@[a-zA-Z0-9-]+(?:[.][a-zA-Z0-9-]+)+", email),
                   "请检查管理员邮箱。")


def password_for(domain):
    if os.environ.get("RUSTIDC_ADMIN_PASSWORD_FILE"):
        password = bt.private_value(os.environ["RUSTIDC_ADMIN_PASSWORD_FILE"])
    elif os.environ.get("RUSTIDC_ADMIN_PASSWORD"):
        password = os.environ["RUSTIDC_ADMIN_PASSWORD"]
    else:
        # Keep the new password available even if the request times out after first boot.
        path = bt.HOME / (domain + "-" + secrets.token_hex(4) + ".password")
        password = secrets.token_urlsafe(24)
        bt.store_private(path, password)
        print("管理员密码已存到执行机个人文件，请本人查看并转存到密码管理器", path, flush=True)
    bt.require(len(password) >= 12 and len(password.encode()) <= 128 and password.isprintable()
               and password == password.strip(), "请设置 12 个字符以上的独立管理员密码。")
    return password


def public_check(domain, version):
    for path in ("/health/ready", "/", "/console/"):
        conn = http.client.HTTPSConnection(domain, timeout=15)
        try:
            conn.request("GET", path)
            response = conn.getresponse()
            bt.require(response.status == 200, "网站已创建，公网 HTTPS 检查未通过。请核对解析、证书与防火墙。")
            if path == "/health/ready":
                body = response.read(2048)
                state = json.loads(body)
                bt.require(isinstance(state, dict) and state.get("ok") is True and state.get("lab") is False
                           and state.get("version") == version, "未确认 RustIDC 就绪接口，请检查域名指向。")
        finally:
            conn.close()


def application_package(args):
    """Pin publisher, asset naming and SHA. No manager file can substitute for an app."""
    file, checksum = args.app_zip, args.app_sha256
    if file:
        bt.require(file.is_file() and not file.is_symlink() and 0 < file.stat().st_size <= 256 * 1024**2,
                   "请选择独立应用 ZIP。")
        if args.target == "rustidc" and not checksum:
            checksum = OFFLINE_SITE
        bt.require(checksum and re.fullmatch("[a-f0-9]{64}", checksum), "请用 --app-sha256 提供开发者公布的 SHA-256。")
        data = file.read_bytes()
    else:
        bt.require(args.target == "rustidc" and not checksum, "请指定独立应用包和校验值。")
        conn = http.client.HTTPSConnection("api.github.com", timeout=25)
        try:
            conn.request("GET", "/repos/touensan/RustIDC/releases/latest", headers={"User-Agent": "baota-panel-skill"})
            response = conn.getresponse()
            bt.require(response.status == 200, "未能读取 RustIDC 最新发布，请单独下载应用 ZIP 后指定 --app-zip 和 --app-sha256。")
            release = json.loads(response.read(1024**2))
        finally:
            conn.close()
        tag = release["tag_name"]
        bt.require(re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tag), "无法确认 RustIDC 发布版本。")
        filename = f"rustidc-{tag[1:]}-rustsite-linux-x86_64.zip"
        items = [asset for asset in release["assets"] if asset["name"] == filename]
        bt.require(len(items) == 1 and re.fullmatch("sha256:[a-f0-9]{64}", items[0].get("digest") or ""),
                   "当前发布缺少独立快捷安装包或摘要，未退回旧版本。")
        checksum = items[0]["digest"][7:]
        data = download(f"https://github.com/touensan/RustIDC/releases/download/{tag}/{filename}", 256 * 1024**2)
    bt.require(checksum not in OFFLINE_MANAGERS and hashlib.sha256(data).hexdigest() == checksum,
               "应用包类型或 SHA-256 不匹配，请重新下载独立应用包。")
    return data


def install_app(panel, args, domain, web, data):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "application.zip"
        path.write_bytes(data)
        ticket = rustsite.upload(panel, path)
    info = rustsite.call(panel, dict(ticket, op="appInspect"))
    app = info["app"]
    bt.require(app.get("schema") == 1 and app["access"] in ("both", "website" if web else "internal"),
               "应用规范或访问方式不兼容。")
    if info["cargo"]:
        bt.require(args.allow_build and info["builder"], "源码需要已配置的构建机和 --allow-build 授权。")
    else:
        bt.require(info["fingerprint"] == hashlib.sha256(data).hexdigest(), "上传后的应用摘要不一致。")
    if args.target == "rustidc":
        bt.require(app["id"] == "rustidc" and not info["cargo"] and app.get("mysql")
                   and {f["env"] for f in app["fields"] if f.get("firstBoot")} ==
                   {"RUSTIDC_ADMIN_EMAIL", "RUSTIDC_ADMIN_PASSWORD"}, "未确认 RustIDC 安装清单，未启动。")
        print("已验证 RustIDC", info["version"], "· MySQL", info["mysql"])
        values = {"RUSTIDC_ADMIN_EMAIL": args.email, "RUSTIDC_ADMIN_PASSWORD": password_for(domain)}
    else:
        values = json.loads(bt.private_value(args.inputs_file)) if args.inputs_file else {}
        bt.require(isinstance(values, dict) and set(values) == {s["env"] for s in app["fields"]},
                   "请核对清单字段，使用 --inputs-file 指定私有 JSON 文件。")
        bt.require(not app.get("mysql") or args.create_database, "应用需要建库授权，请核对后使用 --create-database。")
    params = dict(ticket, op="appInstall", domain=domain, kind="website" if web else "project",
                  fingerprint=info["fingerprint"], consent=True, inputs=values, allowBuild=args.allow_build)
    if app.get("mysql"):
        params["database"] = {"mode": "auto"}
    record = rustsite.call(panel, params)
    if "build" in record:
        job = record["build"]
        while not job["done"]:
            time.sleep(5)
            job = rustsite.call(panel, dict(op="buildStatus", id=job["id"]))
        bt.require(job["success"] and "installed" in job, "编译或启动未确认，请在管理器中检查编译任务。")
        record = job["installed"]
    bt.require(record["domain"] == domain and record["kind"] == params["kind"]
               and record["app"]["id"] == app["id"] and record["version"] == info["version"],
               "导入结果不一致，请检查应用和实际运行版本。")
    return record


def deploy(panel, args):
    sysinfo = panel.system()
    bt.require(sysinfo["version"].split(".")[0] == "13", "此安装流程面向宝塔 Linux 13.x，未修改面板。")
    version = plugin_version(panel)
    print("宝塔", sysinfo["version"], "· Rust 站点管理", version or "未安装")
    site = args.target != "manager"
    web = not args.project
    bt.require(args.target == "manager" or not args.upgrade_manager, "升级管理器需单独执行 manager，安装应用不会替换它。")
    if site:
        bt.require(bool(args.domain) != bool(args.project) and (web or args.target == "app"),
                   "请选择 --domain 网站域名或 --project 内部服务名。")
        domain = args.domain.lower() if web else args.project
        if web:
            bt.require(args.target != "rustidc" or args.email, "请提供管理员邮箱。")
            validate_site(domain, args.email)
            bt.require(domain != panel.url.hostname, "网站不能与宝塔面板使用相同域名。请选空闲子域名。")
        else:
            bt.require(re.fullmatch(r"[a-zA-Z0-9一-鿿][a-zA-Z0-9_一-鿿.-]{0,47}", domain)
                       and ".." not in domain and not domain.endswith("."), "请检查内部服务名。")
    if not args.apply:
        print("只读检查完成，未写入。")
        return
    if site and web:
        bt.require(args.accept_https, "签发证书需要域名授权和 --accept-https。")
    if args.target == "https":
        bt.require(version and version_key(version) >= version_key(MIN_MANAGER_VERSION), "请先检查管理器。重试证书不会修改插件。")
    installing = args.target in ("rustidc", "app")
    if version and site:
        bt.require(version_key(version) >= version_key(MIN_MANAGER_VERSION), "现有管理器过旧。请备份后单独升级，未覆盖现有插件。")
    # Verify a requested package before changing a fresh panel. Don't replace a present manager.
    data = application_package(args) if installing and not version else None
    active = version if args.target == "https" else install_plugin(panel, version, args.zip, args.upgrade_manager)
    overview = rustsite.call(panel, {"op": "overview"})
    bt.require(overview.get("managerVersion") == active, "管理器版本尚未确认，请刷新面板并检查。")
    print("管理器", active, "已就绪。")
    if not site:
        return
    bt.require(1 in overview.get("appSchemas", []), "此管理器不支持应用规范 1，未更换管理器。")
    matches = [s for s in overview["sites"] if s["domain"] == domain]
    if args.target == "https":
        bt.require(len(matches) == 1 and matches[0].get("app") and matches[0]["kind"] == "website",
                   "未找到快捷安装的网站，未改动证书。")
        record = matches[0]
    else:
        bt.require(not matches, "已有同名项目，未覆盖。若仅证书未完成，请使用 https 命令。")
        record = install_app(panel, args, domain, web, data or application_package(args))
    if web:
        print("网站已创建。证书失败可用 https 命令单独重试，请勿重装。", flush=True)
        ssl = rustsite.call(panel, dict(op="appHttps", domain=domain, confirm=domain,
                                       revision=record["revision"], consent=True))
        bt.require(ssl.get("https") is True and ssl.get("domain") == domain, "未确认 HTTPS。")
    health = rustsite.call(panel, dict(op="probe", domain=domain, kind=record["kind"]))
    bt.require(health.get("healthy") is True, "程序未就绪，请在管理器中检查运行概况。")
    if not web:
        print("内部服务已通过运行检查。", domain, "端口", record.get("port") or "无需端口")
    elif record["app"]["id"] == "rustidc":
        public_check(domain, record["version"])
        print(f"HTTPS 验证通过。官网 https://{domain}/  运营后台 https://{domain}/console/#/admin")
    else:
        print(f"已启用 HTTPS，程序运行检查通过。https://{domain}/")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", choices=("manager", "rustidc", "app", "https"))
    parser.add_argument("--server")
    parser.add_argument("--domain")
    parser.add_argument("--project")
    parser.add_argument("--email")
    parser.add_argument("--zip", type=Path, help="仅指定管理器 ZIP")
    parser.add_argument("--app-zip", type=Path)
    parser.add_argument("--app-sha256")
    parser.add_argument("--inputs-file", type=Path)
    parser.add_argument("--create-database", action="store_true")
    parser.add_argument("--allow-build", action="store_true")
    parser.add_argument("--upgrade-manager", action="store_true")
    parser.add_argument("--accept-https", action="store_true")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    deploy(bt.Panel(bt.server_config(args.server)), args)


if __name__ == "__main__":
    bt.run(main)
