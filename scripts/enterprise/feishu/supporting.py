"""从同一份源码装配飞书 Skill 的可移植运行文件。"""
from ..contract import ROOT

NAME = "enterprise-feishu-notify"
BASE = f"package/skills/{NAME}"
MODULES = ("__init__", "contract", "coordination", "live_policy", "pilot", "providers",
           "runtimes", "storage", "transport", "feishu/__init__", "feishu/__main__",
           "feishu/notify_feishu", "feishu/policy", "feishu/protocol", "feishu/trial")
SOURCES = {
    **{f"runtime/scripts/enterprise/{name}.py": f"scripts/enterprise/{name}.py" for name in MODULES},
    "requirements.txt": f"{BASE}/requirements.txt",
    "scripts/runtime_check.py": f"{BASE}/scripts/runtime_check.py",
    "references/feishu.example.json": "config/feishu.example.json",
}


def runtime_files(name):
    if name != NAME:
        return {}
    return {target: (ROOT / source).read_text(encoding="utf-8") for target, source in SOURCES.items()}
