"""构建本地候选包，不访问远端。"""
import argparse
import hashlib
import json
import zipfile
from pathlib import Path

from .contract import ROOT, require


def build(output):
    output = Path(output)
    require(output.suffix == ".zip" and output.parent.is_dir(), "invalid_output", "指定新 ZIP 文件")
    files = {"README.md", "docs/v1-mvp.md"}
    for name in ("scripts", "config", "schemas", "package", "templates", "tests"):
        for file in (ROOT / name).rglob("*"):
            if file.is_file() and not file.is_symlink() and file.suffix in {".py", ".json", ".md", ".sh", ".html", ".js"}:
                files.add(file.relative_to(ROOT).as_posix())
    with output.open("xb") as target:
        with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for file in sorted(files):
                meta = zipfile.ZipInfo(file)
                meta.compress_type = zipfile.ZIP_DEFLATED
                archive.writestr(meta, (ROOT / file).read_bytes())
    return {"files": len(files), "sha256": hashlib.sha256(output.read_bytes()).hexdigest()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="构建合成候选包")
    parser.add_argument("output")
    print(json.dumps(build(parser.parse_args().output), ensure_ascii=False))
