"""统一 V1 本地质量门。"""
import ast
import json
import re
import subprocess
import sys
from pathlib import Path

from scripts.enterprise.contract import ROOT, project_config, require

PRIVATE_PATH = re.compile(r"/Users/[^/\s]+/|https?://[^\s/]+\.(?:internal|corp)(?=[/:\s]|$)")
SECRETS = re.compile(r"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----|gh[pousr]_[A-Za-z0-9]{20,}|"
                     r"github_pat_[A-Za-z0-9_]{20,}|AKIA[A-Z0-9]{16}|sk-[A-Za-z0-9_-]{20,}")


def scan():
    roots = ("scripts", "config", "schemas", "package", "templates", "tests")
    for name in roots:
        for path in (ROOT / name).rglob("*"):
            if not path.is_file() or path.suffix not in {".py", ".json", ".md", ".sh", ".html", ".js"}:
                continue
            body = path.read_text(encoding="utf-8")
            if path.suffix == ".py":
                ast.parse(body, filename=str(path.relative_to(ROOT)))
            if path.suffix == ".json":
                json.loads(body)
            if path.resolve() != Path(__file__).resolve():
                require(not PRIVATE_PATH.search(body) and not SECRETS.search(body),
                        "sensitive_content", str(path.relative_to(ROOT)))


def check_templates():
    base = ROOT / "templates"
    languages = []
    for name in ("zh_CN", "en_US"):
        directory = base / name
        headers = {}
        for template in sorted(directory.rglob("*.md")):
            parts = template.read_text().split("---", 2)
            require(len(parts) == 3 and len(parts[2].strip()) > 12,
                    "template_invalid", str(template.relative_to(directory)))
            headers[str(template.relative_to(directory))] = parts[1]
        require(len(headers) == 6, "template_invalid", "模板数量不符")
        languages.append(headers)
    require(languages[0] == languages[1], "template_parity", "中英文契约元数据不同")


def main():
    scan()
    check_templates()
    project_config(ROOT / "config/project.example.json")
    print("源码 AST、配置 Schema、敏感模式、双语模板检查通过", flush=True)
    suites = [("tests/contracts", "test*.py")]
    suites.extend(("tests/integration", file.name)
                  for file in sorted((ROOT / "tests/integration").glob("test*.py")))
    for suite, pattern in suites:
        timeout = 40 if pattern == "test_live_pilot.py" else 25
        subprocess.run([sys.executable, "-B", "-m", "unittest", "discover", "-s", suite, "-p", pattern, "-v"],
                       cwd=ROOT, check=True, timeout=timeout)


if __name__ == "__main__":
    main()
