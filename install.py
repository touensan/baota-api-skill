"""Install the reviewed skill files only. No dependencies or network requests."""
import argparse
import os
from pathlib import Path
import shutil
import tempfile

FILES = ("SKILL.md", "bt_api.py", "rustsite.py", "deploy.py", "servers.example.json",
         "references/rustsite.md", "agents/openai.yaml")
ROOTS = {"codex": ".agents/skills", "claude": ".claude/skills"}


def install(client):
    source = Path(__file__).resolve().parent / "baota-panel"
    parent = Path.home() / ROOTS[client]
    target = parent / source.name
    parent.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        f = source / name
        if not f.is_file() or f.resolve() != f:
            raise SystemExit("文件不完整或含符号链接。请重新下载公开版本。")
    if os.path.lexists(target):
        if not target.is_symlink() and all((target / name).is_file()
                and (target / name).resolve() == (target / name).absolute()
                and (target / name).read_bytes() == (source / name).read_bytes() for name in FILES):
            print(client, "已安装相同版本", target)
            return
        raise SystemExit(f"{target} 已有其他版本，未覆盖。请先核对现有 Skill。")
    with tempfile.TemporaryDirectory(dir=parent) as work:
        stage = Path(work) / source.name
        for name in FILES:
            (stage / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source / name, stage / name)
        stage.rename(target)
    print(client, "已安装", target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("client", choices=(*ROOTS, "both"))
    arg = parser.parse_args()
    for client in ROOTS if arg.client == "both" else (arg.client,):
        install(client)
