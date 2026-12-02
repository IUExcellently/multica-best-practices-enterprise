"""准备只含公开合成材料的独立试点 Git 基线。"""
import argparse
import json
from pathlib import Path

from .contract import ROOT, require
from .pilot import git

FILES = ("index.html", "app.js", "style.css", "AGENTS.md", "CLAUDE.md", "requirements.md",
         ".agents/skills/site-rules/SKILL.md")


def prepare(target):
    path = Path(target).expanduser()
    require(path.is_absolute() and path.parent.resolve() == path.parent and not path.exists()
            and not path.is_symlink(), "scope_denied", "使用全新绝对路径的独立试点目录")
    path.mkdir(mode=0o700)
    for file in FILES:
        output = path / file
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes((ROOT / "tests/fixtures/live" / file).read_bytes())
    git(path, "init", "--quiet", "--initial-branch=main")
    git(path, "add", "--", *FILES)
    git(path, "commit", "--quiet", "-m", "公开合成试点基线")
    return {"baseSha": git(path, "rev-parse", "HEAD"), "repo": str(path),
            "network": "none", "cases": ["live-01", "live-02"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="准备独立合成试点")
    parser.add_argument("target")
    print(json.dumps(prepare(parser.parse_args().target), ensure_ascii=False, indent=2))
