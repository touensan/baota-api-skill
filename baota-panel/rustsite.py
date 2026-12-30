"""RustSite over the signed BT plugin route. Send one JSON object via stdin."""
import argparse
import json
from pathlib import Path
import re
import sys
import bt_api as bt

ROUTE = "/plugin?action=a&name=rustsite&s=manage"
READS = {"overview", "buildStatus", "browse", "discover", "web", "sslCerts", "sslGet",
         "logs", "probe", "serviceSettings", "appCatalog"}


def call(panel, options, chunk=None):
    raw = json.dumps(options, ensure_ascii=False, allow_nan=False).encode()
    bt.require(len(raw) <= 131072, "options 不能超过 128 KiB。")
    parts = {"options": ("options.json", raw, "application/json")}
    if chunk is not None:
        parts["chunk"] = ("part.bin", chunk, "application/octet-stream")
    obj = panel.call(ROUTE, files=parts, timeout=300)
    if not isinstance(obj, dict) or obj.get("status") is not True:
        if isinstance(obj, dict) and "IP校验失败" in str(obj.get("msg")):
            bt.response_error(obj)
        if options["op"] in {"appCatalog", "appInspect", "appInstall", "appUpdate", "appHttps"} and isinstance(obj, dict):
            sensitive = [getattr(panel, "_key", ""), options.get("ticket", "")]
            for group in ("inputs", "database"):
                if isinstance(options.get(group), dict):
                    sensitive.extend(options[group].values())
            msg = str(obj.get("msg", ""))
            if (msg and len(msg) <= 240 and not re.search(r"[<>\r\n]|://[^ ]+@", msg)
                    and not any(isinstance(v, str) and v and v in msg for v in sensitive)):
                raise bt.Error("管理器返回（仅作诊断） " + msg)
        raise bt.Error("Rust 站点管理请求未确认，请核对插件版本、API 权限与站点状态。")
    return obj["data"]


def upload(panel, path):
    size = path.stat().st_size
    bt.require(path.is_file() and not path.is_symlink() and 0 < size <= 256 * 1024**2, "请选择 1 字节至 256 MiB 的普通文件。")
    offset, ticket = 0, ""
    with path.open("rb") as stream:
        while offset < size:
            length = min(2 * 1024**2, size - offset)
            part = stream.read(length)
            bt.require(len(part) == length, "发布文件在上传时发生变化。")
            reply = call(panel, dict(op="upload", size=size, ticket=ticket, offset=offset), part)
            offset += length
            bt.require(reply["offset"] == offset and re.fullmatch("[a-f0-9]{32}", reply["ticket"])
                       and (not ticket or ticket == reply["ticket"]), "上传分片确认失败。")
            ticket = reply["ticket"]
    return dict(ticket=ticket, size=size)


def read_ticket(path):
    data = json.loads(bt.private_value(path))
    bt.require(isinstance(data, dict) and set(data) == {"ticket", "size"}
               and isinstance(data["ticket"], str) and re.fullmatch("[a-f0-9]{32}", data["ticket"])
               and type(data["size"]) is int and 0 < data["size"] <= 256 * 1024**2,
               "上传凭据无效，请检查 --ticket-file。")
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("server", nargs="?")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--overview", action="store_true")
    mode.add_argument("--upload", type=Path)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--ticket-file", type=Path)
    args = parser.parse_args()
    panel = bt.Panel(bt.server_config(args.server))
    if args.upload:
        bt.require(args.apply and args.ticket_file, "上传需要 --apply 与私有 --ticket-file 路径。")
        bt.store_private(args.ticket_file, json.dumps(upload(panel, args.upload)))
        print("上传凭据已经单独保存。")
        return
    opts = {"op": "overview"} if args.overview else json.loads(sys.stdin.buffer.read(131073))
    bt.require(isinstance(opts, dict) and isinstance(opts.get("op"), str), "请提供包含 op 的 JSON 对象。")
    bt.require(opts["op"] in READS or args.apply, "写入或上传需明确授权后加 --apply。")
    if args.ticket_file:
        bt.require(opts["op"] in {"inspect", "create", "publish", "appInspect", "appInstall", "appUpdate"} and not {"ticket", "size"}.intersection(opts),
                   "上传凭据仅可用于检查、创建或发布，不能重复指定。")
        opts.update(read_ticket(args.ticket_file))
    print(json.dumps(bt.redact(call(panel, opts)), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    bt.run(main)
