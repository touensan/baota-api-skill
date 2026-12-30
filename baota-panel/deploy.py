"""Install RustSite and RustIDC using authenticated Baota APIs only."""
import argparse
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import secrets
from urllib.parse import urljoin, urlsplit

import bt_api as bt
import rustsite

VERSION = "2.7.0"
RELEASE = f"https://github.com/touensan/baiyun-bt-rustsite/releases/download/v{VERSION}/rustsite.zip"
SHA256 = "6b7b0a829f3c8441995ebcc72fbf948756a8cc606933fdea113863d51a38cc27"
PANEL = "/www/server/panel"
LIMIT = 16 * 1024**2


def package(file=None):
    if file:
        bt.require(file.is_file() and not file.is_symlink() and file.stat().st_size <= LIMIT, "请选择官方插件 ZIP。")
        data = file.read_bytes()
    else:
        url = RELEASE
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
                bt.require(res.status == 200, "无法下载插件。可以从发布页下载后用 --zip 指定。")
                data = res.read(LIMIT + 1)
                break
            finally:
                conn.close()
        else:
            raise bt.Error("下载跳转过多，已停止。")
    bt.require(hashlib.sha256(data).hexdigest() == SHA256, "安装包 SHA-256 不匹配，未上传。")
    return data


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
    if installed == VERSION:
        return
    bt.require(not installed or (installed == "2.6.0" and upgrade),
               "保留已安装的插件。仅确认备份及同意从 2.6.0 升级后才使用 --upgrade-2-6。")
    data = package(file)
    # BT uses a single shared staging area and clears it on every plugin import.
    if exists(panel, PANEL, "temp"):
        tmp = panel.call("/files?action=GetDir", {"path": PANEL + "/temp", "p": 1})
        bt.require(tmp["PATH"] == PANEL + "/temp" and tmp["DIR"] == [] and tmp["FILES"] == [],
                   "宝塔插件临时目录正在使用或留有文件，未覆盖。请先核实进行中的插件操作。")
    meta = panel.call("/plugin?action=update_zip", {"name": "rustsite"},
                      files={"plugin_zip": ("rustsite.zip", data, "application/zip")}, timeout=120)
    stage = PANEL + "/temp/rustsite"
    bt.require(meta.get("name") == "rustsite" and meta.get("versions") == VERSION and meta.get("tmp_path") == stage
               and str(meta.get("old_version")) == (installed or "0"), "插件名称、路径或版本变化，未确认导入。")
    bt.require(plugin_version(panel) == installed, "插件状态已变更，请重查。")
    reply = panel.call("/plugin?action=input_zip", {"tmp_path": stage, "plugin_name": "rustsite"}, timeout=120)
    bt.require(reply.get("status") is True and plugin_version(panel) == VERSION, "导入未确认，请在软件商店核对版本。")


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


def public_check(domain):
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
                           and state.get("version") == "0.1.0", "未确认 RustIDC 就绪接口，请检查域名指向。")
        finally:
            conn.close()


def deploy(panel, args):
    sysinfo = panel.system()
    bt.require(sysinfo["version"].split(".")[0] == "13", "此安装流程面向宝塔 Linux 13.x，未修改面板。")
    version = plugin_version(panel)
    print("宝塔", sysinfo["version"], "· Rust 站点管理", version or "未安装")
    site = args.target != "manager"
    if site:
        bt.require(args.domain and (args.target == "https" or args.email), "请提供网站域名和管理员邮箱。")
        domain = args.domain.lower()
        validate_site(domain, args.email)
        bt.require(domain != panel.url.hostname, "网站不能与宝塔面板使用相同域名。请选空闲子域名。")
    if not args.apply:
        print("只读检查完成，未写入。")
        return
    if site:
        bt.require(args.accept_https, "签发证书需要域名授权和 --accept-https。")
    if args.target == "https":
        bt.require(version == VERSION, "请先检查已安装的管理器，重试证书不会修改插件。")
    else:
        install_plugin(panel, version, args.zip, args.upgrade_2_6)
    overview = rustsite.call(panel, {"op": "overview"})
    bt.require(overview.get("rustidcVersion") == "0.1.0", "面板暂未加载新版本，请刷新后核对。")
    print("管理器", VERSION, "已就绪。")
    if not site:
        return
    matches = [s for s in overview["sites"] if s["domain"] == domain]
    if args.target == "https":
        bt.require(len(matches) == 1 and matches[0].get("rustidc") and matches[0]["kind"] == "website",
                   "未找到本工具创建的站点，未改动证书。")
        record = matches[0]
    else:
        bt.require(not matches, "已有同名项目，未覆盖。若仅证书未完成，请使用 https 命令。")
        env = rustsite.call(panel, {"op": "rustidcCheck"})
        print("环境检查通过，MySQL", env["mysql"])
        record = rustsite.call(panel, dict(op="rustidcInstall", domain=domain, consent=True,
                                          email=args.email, adminPassword=password_for(domain)))
        bt.require(record["domain"] == domain, "站点域名不一致，已停止。")
    print("网站已创建。证书失败可用 https 命令单独重试，请勿重装。", flush=True)
    ssl = rustsite.call(panel, dict(op="rustidcHttps", domain=domain, confirm=domain,
                                    revision=record["revision"], consent=True))
    bt.require(ssl.get("https") is True and ssl.get("domain") == domain, "未确认 HTTPS。")
    health = rustsite.call(panel, dict(op="probe", domain=domain, kind="website"))
    bt.require(health.get("healthy") is True, "程序未就绪，请在管理器中检查运行概况。")
    public_check(domain)
    print(f"HTTPS 验证通过。官网 https://{domain}/  运营后台 https://{domain}/console/#/admin")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", choices=("manager", "rustidc", "https"))
    parser.add_argument("--server")
    parser.add_argument("--domain")
    parser.add_argument("--email")
    parser.add_argument("--zip", type=Path)
    parser.add_argument("--upgrade-2-6", action="store_true")
    parser.add_argument("--accept-https", action="store_true")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    deploy(bt.Panel(bt.server_config(args.server)), args)


if __name__ == "__main__":
    bt.run(main)
