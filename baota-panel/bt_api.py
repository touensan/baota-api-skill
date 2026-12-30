"""Signed Baota requests. Credentials stay on the caller's machine."""
import argparse
import getpass
import hashlib
import http.client
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import ssl
import stat
import sys
import time
from urllib.parse import urlsplit, urlencode

HOME = Path.home() / ".config" / "baota-panel"
SENSITIVE = re.compile(r"key|token|secret|pass(wd|word)?|authorization|cookie|ticket|credential|private|api[_-]?sk|密码|密钥|私钥|口令|凭证|^env$|^args$", re.I)


class Error(Exception):
    pass


def require(ok, message):
    if not ok:
        raise Error(message)


def private_value(path):
    path = Path(path).expanduser()
    mode = path.lstat()
    require(stat.S_ISREG(mode.st_mode) and mode.st_size <= 4096 and
            (os.name == "nt" or (mode.st_uid == os.getuid() and not mode.st_mode & 0o077)),
            "凭据文件须为本人专用的普通文件。在 Linux 或 macOS 上使用权限 600。")
    return path.read_text(encoding="utf-8").rstrip("\r\n")


def store_private(path, value):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    require(not path.parent.is_symlink(), "请使用个人私有目录。")
    with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w", encoding="utf-8") as file:
        file.write(value + "\n")


def server_config(name=None):
    if not name and os.environ.get("BT_PANEL_URL"):
        return {"panel_url": os.environ["BT_PANEL_URL"],
                "api_key_file": os.environ.get("BT_API_KEY_FILE"), "api_key_env": "BT_API_KEY",
                "ca_file": os.environ.get("BT_CA_FILE")}
    path = Path(os.environ.get("BT_PANEL_SERVERS_FILE", HOME / "servers.json")).expanduser()
    require(path.is_file(), "请先设置 BT_PANEL_URL 和受保护的密钥来源，或使用 bt_api.py connect。")
    cfg = json.loads(path.read_text(encoding="utf-8"))
    name = name or cfg.get("default")
    matched = [item for k, item in cfg["servers"].items() if name == k or name in item.get("aliases", [])]
    require(len(matched) == 1, "面板名称不存在或别名重复。")
    profile = dict(matched[0], _config_dir=path.resolve().parent)
    if os.environ.get("BT_CA_FILE") and not profile.get("ca_file"):
        profile["ca_file"] = str(Path(os.environ["BT_CA_FILE"]).expanduser().resolve())
    return profile


def local_path(cfg, name):
    return cfg.get("_config_dir", Path.cwd()) / Path(cfg[name]).expanduser()


def api_key(cfg):
    value = (private_value(local_path(cfg, "api_key_file")) if cfg.get("api_key_file")
             else os.environ.get(cfg.get("api_key_env", "BT_API_KEY"), ""))
    require(value and not any(c.isspace() for c in value), "接口密钥为空或含空格。请用安全输入或专用文件提供。")
    return value


def md5_hex(value):
    return hashlib.md5(str(value).encode("utf-8")).hexdigest()


def signed_params(key, extra):
    require(not set(extra).intersection({"request_time", "request_token", "client_bind_token"}), "禁止覆盖认证参数。")
    stamp = str(int(time.time()))
    return dict(extra, request_time=stamp, request_token=md5_hex(stamp + md5_hex(key)))


def redact(value):
    if isinstance(value, dict):
        return {k: ("***" if SENSITIVE.search(k) else redact(v)) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v) for v in value]
    if isinstance(value, str):
        if re.search(r"-----BEGIN |://[^/\s]+@|\bBearer\s+|\bBasic\s+", value, re.I):
            return "***"
        return "\n".join("***" if SENSITIVE.search(line) else line for line in value.splitlines())
    return value


def parse_origin(origin):
    url = urlsplit(origin)
    require(url.hostname and url.username is None and url.password is None and not url.fragment
            and not url.query and url.path in ("", "/") and not re.search(r"[\s\\]", origin)
            and (url.scheme == "https" or (url.scheme == "http" and url.hostname in ("127.0.0.1", "::1"))),
            "请填面板 HTTPS 根地址和端口，去掉安全入口路径。HTTP 仅限本机回环。")
    return url


def multipart(fields, files):
    boundary = secrets.token_hex(24)
    parts = []
    for key, value in fields.items():
        require(re.fullmatch(r"[a-zA-Z0-9_]+", key), "表单字段无效。")
        parts += [f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode()]
    for key, (filename, payload, mime) in files.items():
        parts += [f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"; filename="{filename}"\r\nContent-Type: {mime}\r\n\r\n'.encode(),
                  payload, b"\r\n"]
    return b"".join(parts) + f"--{boundary}--\r\n".encode(), "multipart/form-data; boundary=" + boundary


def response_error(obj):
    # Avoid echoing raw responses, including HTML, file contents and signed parameters.
    msg = str(obj.get("msg", "")) if isinstance(obj, dict) else ""
    ip = re.search(r"IP校验失败.*?\[([a-fA-F0-9:.]+)\]", msg)
    if ip:
        raise Error("宝塔看到的来源 IP 为 " + str(ipaddress.ip_address(ip[1])) + "，请核实后只添加这个 IP。")
    raise Error("宝塔拒绝请求。请检查 API 开关、IP 白名单、密钥、时间和操作权限。")


class Panel:
    def __init__(self, cfg):
        self.url = parse_origin(cfg["panel_url"])
        self.ctx = ssl.create_default_context(cafile=str(local_path(cfg, "ca_file")) if cfg.get("ca_file") else None)
        self._key = api_key(cfg)

    def call(self, path, params=None, files=None, timeout=30):
        require(path.startswith("/") and not path.startswith("//") and not urlsplit(path).netloc
                and not re.search(r"(?:request_token|request_time|client_bind_token)", path, re.I), "面板路径无效。")
        fields = signed_params(self._key, params or {})
        if files:
            body, content = multipart(fields, files)
        else:
            body, content = urlencode(fields).encode(), "application/x-www-form-urlencoded"
        url = self.url
        conn = (http.client.HTTPSConnection(url.hostname, url.port, timeout=timeout, context=self.ctx)
                if url.scheme == "https" else http.client.HTTPConnection(url.hostname, url.port, timeout=timeout))
        try:
            conn.request("POST", path, body=body, headers={"Content-Type": content})
            result = conn.getresponse()
            require(result.status == 200, f"宝塔返回 HTTP {result.status}，未跟随跳转。请核对面板根地址和 API。")
            raw = result.read(8 * 1024**2 + 1)
            require(len(raw) <= 8 * 1024**2, "面板响应过大。")
            try:
                obj = json.loads(raw)
            except ValueError:
                raise Error("面板没有返回 JSON，请检查面板地址、API 开关、IP 白名单和密钥。") from None
            if isinstance(obj, dict) and obj.get("status") is False and not path.startswith("/plugin?action=a&"):
                response_error(obj)
            return obj
        finally:
            conn.close()

    def system(self):
        result = self.call("/system?action=GetSystemTotal")
        require(isinstance(result, dict) and re.fullmatch(r"\d+(?:\.\d+){1,3}", str(result.get("version", ""))),
                "未取得面板版本。请检查 API 授权。")
        return {"version": result["version"], "system": result.get("system", "")}


def run(fn):
    try:
        fn()
    except Error as exc:
        sys.exit(str(exc))
    except ssl.SSLCertVerificationError:
        sys.exit("证书校验失败。请使用匹配域名的可信证书，或指定受信任的 CA。")
    except (OSError, ValueError, TypeError, KeyError, http.client.HTTPException, EOFError) as exc:
        sys.exit("操作未确认（%s）。检查配置及面板实际状态，勿盲目重复写入。" % type(exc).__name__)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("public-ip")
    sub.add_parser("list-servers")
    sub.add_parser("connect").add_argument("origin")
    for cmd in ("system", "list-sites", "get-file", "call"):
        p = sub.add_parser(cmd)
        p.add_argument("server", nargs="?")
        if cmd in ("get-file", "call"):
            p.add_argument("path")
        if cmd == "call":
            p.add_argument("--apply", action="store_true", required=True)
    args = parser.parse_args()
    if args.command == "public-ip":
        conn = http.client.HTTPSConnection("api.ipify.org", timeout=10)
        try:
            conn.request("GET", "/")
            result = conn.getresponse()
            require(result.status == 200, "未能查询出口 IP。")
            print(ipaddress.IPv4Address(result.read(64).decode().strip()))
        finally:
            conn.close()
        return
    if args.command == "connect":
        parse_origin(args.origin)
        require(sys.stdin.isatty(), "请在自己的交互终端运行，或使用受保护的密钥文件。")
        key = getpass.getpass("宝塔接口密钥（隐藏输入） ")
        cfg = {"panel_url": args.origin, "api_key_file": "panel.key"}
        require(not (HOME / "servers.json").exists(), "已有配置，请核对已有面板，不会覆盖。")
        require(key.strip() and key == key.strip(), "请重新复制接口密钥。")
        store_private(HOME / "panel.key", key)
        store_private(HOME / "servers.json", json.dumps({"default": "panel", "servers": {"panel": cfg}}))
        print("已保存至个人配置目录。请执行 system 核对授权。")
        return
    if args.command == "list-servers":
        p = Path(os.environ.get("BT_PANEL_SERVERS_FILE", HOME / "servers.json")).expanduser()
        print(*json.loads(p.read_text(encoding="utf-8"))["servers"], sep="\n")
        return
    panel = Panel(server_config(args.server))
    if args.command == "system":
        data = panel.system()
    elif args.command == "list-sites":
        result = panel.call("/data?action=getData&table=sites", dict(p=1, limit=50, order="id desc"))
        data = [{k: row.get(k) for k in ("id", "name", "status")} for row in result["data"]]
    elif args.command == "get-file":
        data = panel.call("/files?action=GetFileBody", {"path": args.path})["data"]
    else:
        data = panel.call(args.path, json.load(sys.stdin))
    print(json.dumps(redact(data), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    run(main)
