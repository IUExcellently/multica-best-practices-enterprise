"""核心 Runtime 的只读发现与统一信封。"""
import hashlib
import os
import re
import shutil
import subprocess
from pathlib import Path

from .contract import STANDARD_ID, require

RUNTIMES = {"codex": ("codex", ".agents"), "claude": ("claude", ".claude"),
            "kiro": ("kiro-cli", ".kiro")}
EXTENSIONS = {"qoder": ("qodercli", ".qoder")}


def probe_command(args, timeout=2):
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False)
        return result.stdout if result.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def version(output):
    match = re.search(r"\b\d+\.\d+\.\d+(?:[-+][\w.-]+)?\b", output or "")
    return match[0] if match else "unknown"


def find_standard(runtime, config, home=None):
    home = Path(home) if home is not None else Path.home()
    explicit = config["standards"]
    if explicit["source"]:
        path = Path(explicit["source"]).expanduser()
        sources = [("configured", path if path.name == "SKILL.md" else path / "SKILL.md")]
    elif runtime in RUNTIMES or runtime in EXTENSIONS:
        directory = (os.environ.get("CLAUDE_CONFIG_DIR") if runtime == "claude" else
                     os.environ.get("CODEX_HOME") if runtime == "codex" else None)
        candidates = [Path(directory) / "skills"] if directory and Path(directory).is_absolute() else []
        runtime_spec = RUNTIMES.get(runtime) or EXTENSIONS[runtime]
        candidates.append(home / runtime_spec[1] / "skills")
        if runtime == "codex":
            candidates.append(home / ".codex" / "skills")
        sources = [("runtime-global", p / STANDARD_ID / "SKILL.md") for p in candidates]
    else:
        sources = []

    for source, path in sources:
        try:
            if not path.is_file() or path.stat().st_size > 1024 * 1024:
                continue
            content = path.read_bytes()
        except OSError:
            continue
        if not re.search(rb"(?m)^name:[\t ]*himate-development-standards[\t ]*$", content):
            continue
        sha = hashlib.sha256(content).hexdigest()
        require(not explicit["sha256"] or sha == explicit["sha256"], "skill_digest_mismatch", "企业 Skill 摘要不符")
        release = re.search(rb"(?m)^version:[\t ]*([0-9][A-Za-z0-9.+-]*)", content)
        return {"state": "discovered", "source": source, "sha256": sha,
                "version": release[1].decode() if release else "unknown", "loaded": False}
    return {"state": "missing", "loaded": False,
            "action": "由管理员提供获准来源、版本和摘要，再在隔离 Run 中验证读取"}


def discover(config, include_extensions=False):
    results = {}
    candidates = {**RUNTIMES, **EXTENSIONS} if include_extensions else RUNTIMES
    for runtime, (command, _) in candidates.items():
        binary = shutil.which(command)
        metadata = version(probe_command([binary, "--version"])) if binary else "unknown"
        results[runtime] = {"present": bool(binary), "version": metadata,
                            "authentication": "unverified", "execution": "pending_authorization",
                            "skill": find_standard(runtime, config)}
    return results


def load_synthetic_standard(config):
    explicit = config["standards"]
    if not explicit["source"]:
        return None
    reference = find_standard("local", config)
    require(reference["state"] == "discovered", "skill_missing", reference.get("action", "Skill 不可用"))
    path = Path(explicit["source"]).expanduser()
    content = (path if path.name == "SKILL.md" else path / "SKILL.md").read_bytes()
    require(hashlib.sha256(content).hexdigest() == reference["sha256"],
            "skill_digest_mismatch", "企业 Skill 源内容在加载前变化")
    require(b"enterprise-fixture-marker: preserve-project-rules" in content.splitlines(),
            "skill_runtime_pending", "仅合成测试规范可经本地固定角色加载")
    return {**reference, "loaded": True, "scope": "synthetic-fixture", "policy": "preserve-project-rules"}


def envelope(package, role, action_key):
    require(role in {"developer", "reviewer"}, "role_denied", "角色不可执行")
    return {"packageId": package["packageId"], "workspaceRef": package["workspaceRef"],
            "projectRef": package["projectRef"], "issueRef": package["issueRef"],
            "revision": package["revision"], "attempt": package["attempt"],
            "baseSha": package["baseSha"], "objective": package["objective"],
            "acceptance": package["acceptance"], "allowedPaths": package["allowedPaths"],
            "role": role, "actionKey": action_key, "runtime": package["runtime"],
            "budget": package["budget"], "standardsRef": package.get("standardsRef"),
            "toolPolicy": "synthetic-fixture-only"}


def assert_result(message, expected, subject):
    for field in ("packageId", "revision", "attempt", "role", "actionKey"):
        require(message.get(field) == expected[field], "stale_result", f"回执字段 {field} 不匹配")
    require(message.get("issuer") == subject and message.get("outcome") in {"passed", "failed", "cancelled"},
            "evidence_denied", "回执身份或结果不符")


def compare_project_rules(baseline, current, conflict=None):
    require(baseline == current, "rules_modified", "项目规则内容或路径发生变化")
    if conflict:
        require(all(conflict.get(k) for k in ("enterpriseSource", "projectSource", "scope", "reason")),
                "invalid_conflict", "规范冲突缺少来源或影响范围")
        return {"status": "blocked", "reason": "standards_conflict", "conflict": conflict}
    return {"status": "unchanged"}
