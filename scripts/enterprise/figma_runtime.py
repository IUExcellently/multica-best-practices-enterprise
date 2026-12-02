"""可选 Figma 装配。在已授权的 Run 主机复用客户端与私有 Skill。"""
import json
import os
import platform
import re
import shutil
import subprocess
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from .contract import EnterpriseError, ROOT, digest, require
from .figma_workflow import OFFICIAL_MCP, SKILL, run_capability
from .live_runtime import runtime_family
from .storage import lock

CLIENTS = {
    "codex": ("codex", ".agents/skills", "codex mcp login figma"),
    "claude": ("claude", ".claude/skills", "Claude Code /mcp"),
    "kiro": ("kiro-cli", None, "Kiro Powers 的 Figma 授权"),
    "qoder": ("qodercli", None, None),
}


def external_source(path):
    root = Path(path).expanduser().resolve()
    require(root.is_dir() and not root.is_relative_to(ROOT), "invalid_source", "请选择独立的 Skill 源仓")
    revision = git_read(root, "rev-parse", "HEAD")
    require(re.fullmatch(r"[a-f0-9]{40,64}", revision) and
            Path(git_read(root, "rev-parse", "--show-toplevel")).resolve() == root,
            "invalid_source", "独立 Skill Git 快照不可验证")
    text = git_read(root, "show", "HEAD:SKILL.md")
    require(re.search(r"(?m)^name:\s*figma-ui-restore\s*$", text)
            and git_read(root, "ls-tree", "HEAD", "steering") and git_read(root, "ls-tree", "HEAD", "references"),
            "invalid_source", "外部 Skill 缺少入口或支持文件")
    return root, revision


def git_read(root, *args):
    proc = subprocess.run(["git", "--no-optional-locks", "-C", str(root), *args], capture_output=True,
                          text=True, check=False, timeout=8)
    require(proc.returncode == 0, "invalid_source", "无法读取外部 Skill Git 快照")
    return proc.stdout.strip()


def bound_run(snapshot, agent_id, evidence):
    agent = snapshot.get("agents", {}).get(agent_id, {})
    runtime_id = agent.get("runtime_id")
    runtime = snapshot.get("runtimes", {}).get(runtime_id, {})
    family = runtime_family(runtime)
    binding = (evidence or {}).get("binding", {})
    scope = snapshot["scope"]
    if (not agent.get("runtime_bound") or binding.get("agent") != agent_id or binding.get("runtimeId") != runtime_id
            or binding.get("runtime") != family or binding.get("daemonId") != runtime.get("daemon_id")
            or any(binding.get(k) != scope.get(k) for k in ("project", "workspace"))):
        return family, {}
    scoped_issues = {i for i, row in snapshot["issues"].items() if row.get("project_id") == scope["project"]}
    known = any(run.get("id") == binding.get("runId") and run.get("agent_id") == agent_id
                and run.get("runtime_id") == runtime_id for issue, runs in snapshot["runs"].items()
                if issue in scoped_issues for run in runs)
    return family, binding if known else {}


def setup_plan(snapshot, agent_id, evidence=None, source=None, design=None):
    runtime, binding = bound_run(snapshot, agent_id, evidence)
    require(agent_id in snapshot.get("agents", {}), "scope_denied", "Agent 不在工作区快照")
    report = run_capability(binding, evidence, design)
    actions = []
    revision = external_source(source)[1] if source else None
    next_step = report["state"]
    if runtime not in CLIENTS:
        next_step = "runtime-unavailable"
    elif not binding or report["state"] == "run-unverified":
        next_step = "verify-agent-run"
    elif report["state"] in {"ready", "node-verification-pending"}:
        next_step = "reuse"
    elif runtime in {"codex", "claude"}:
        if evidence.get("configuration") in {"conflict", "disabled"} or (
                evidence.get("configuration") == "configured" and not report["configured"]):
            next_step = "resolve-existing-mcp"
        elif evidence.get("configuration") == "missing" and not report["configured"]:
            actions.append("configure-official-mcp")
            next_step = "configure-then-oauth"
        if not report["installed"] and evidence.get("skillState") == "missing" and revision:
            actions.append("install-skill")
        if not actions and report["configured"] and not report["authenticated"]:
            next_step = "native-oauth"
    elif runtime == "kiro":
        next_step = "verify-native-kiro-power"
    else:
        next_step = "official-figma-oauth-unverified"
    result = {"runtime": runtime, "binding": binding, "report": report, "actions": actions,
              "runtimeVersion": evidence.get("runtimeVersion") if report["state"] != "run-unverified" else None,
              "sourceRevision": revision, "next": next_step,
              "oauth": CLIENTS.get(runtime, (None, None, None))[2], "officialMcp": OFFICIAL_MCP}
    return {**result, "planDigest": digest(result)}


def client_command(binary, args, cwd):
    return subprocess.run([binary, *args], cwd=cwd, capture_output=True, text=True, check=False, timeout=12)


def host_fingerprint(runtime, cwd):
    return digest([platform.node(), str(Path.home().resolve()), str(Path(cwd).resolve()), runtime])


def mcp_state(binary, runtime, cwd):
    if runtime == "codex":
        result = client_command(binary, ["mcp", "list", "--json"], cwd)
        if result.returncode:
            return "unknown"
        try:
            servers = json.loads(result.stdout)
        except ValueError:
            return "unknown"
        if not isinstance(servers, list) or any(not isinstance(row, dict) for row in servers):
            return "unknown"
        rows = [row for row in servers if str(row.get("name", "")).casefold() == "figma"]
        if not rows:
            return "conflict" if any((r.get("transport") or {}).get("url") == OFFICIAL_MCP for r in servers) else "missing"
        transport = rows[0].get("transport") or {}
        oauth = not any(transport.get(k) for k in ("bearer_token_env_var", "http_headers", "env_http_headers"))
        return "configured" if len(rows) == 1 and transport.get("url") == OFFICIAL_MCP and oauth and rows[0].get("enabled") is True else "conflict"
    return claude_mcp_state(cwd)


def claude_mcp_state(cwd):
    # Claude mcp get 会主动检查已批准的同名服务。先读配置以避免接触冲突的第三方地址。
    if os.environ.get("CLAUDE_CONFIG_DIR"):
        return "unknown"
    roots = [Path(cwd), *Path(cwd).parents]
    user_config = Path.home() / ".claude.json"
    files = [user_config, *(root / ".mcp.json" for root in roots)]
    entries = []
    try:
        for path in files:
            if not path.is_file():
                continue
            config = json.loads(path.read_text(encoding="utf-8"))
            sections = [config.get("mcpServers", {})]
            if path == user_config:
                projects = config.get("projects", {})
                sections.extend(projects.get(str(root), {}).get("mcpServers", {}) for root in roots)
            entries.extend((name, row) for section in sections for name, row in section.items()
                           if name.casefold() == "figma" or row.get("url") == OFFICIAL_MCP)
    except (OSError, ValueError, AttributeError):
        return "unknown"
    if not entries:
        return "missing"
    name, row = entries[0]
    return "configured" if (len(entries) == 1 and name == "figma" and row.get("url") == OFFICIAL_MCP
                            and row.get("type") == "http" and not row.get("headers")) else "conflict"


def install_skill(source, revision, directory):
    root, current = external_source(source)
    require(current == revision and directory.resolve() == directory, "plan_changed", "Skill 来源或安装目录已变化")
    destination = directory / SKILL
    exists = destination.exists() or destination.is_symlink()
    if exists:
        marker = destination / ".enterprise-revision"
        require(not destination.is_symlink() and marker.is_file() and not marker.is_symlink()
                and marker.read_text().strip() == revision,
                "state_conflict", "保留已有 Skill，需按实际来源核对")
    with tempfile.TemporaryDirectory(dir=directory) as folder:
        archive = Path(folder) / "skill.zip"
        git_read(root, "archive", "--format=zip", "--output=" + str(archive), revision, "SKILL.md", "steering", "references")
        with zipfile.ZipFile(archive) as package:
            for entry in package.infolist():
                name = Path(entry.filename)
                require(not name.is_absolute() and ".." not in name.parts
                        and (entry.external_attr >> 16 & 0o170000) != 0o120000,
                        "invalid_source", "Skill 归档含不安全路径或符号链接")
                if exists and not entry.is_dir():
                    installed = destination / name
                    require(installed.is_file() and installed.resolve() == installed
                            and installed.read_bytes() == package.read(entry),
                            "state_conflict", "已有 Skill 支持文件与安装版本不一致")
            if exists:
                return "reuse"
            destination.mkdir(mode=0o700)
            package.extractall(destination)
        (destination / ".enterprise-revision").write_text(revision + "\n")
    return "installed-reload-required"


def apply_setup(plan, evidence, source, approval, cwd):
    """按指纹和逐项授权在当前 Run 宿主补齐缺项。"""
    expiry = datetime.fromisoformat(approval["expiresAt"].replace("Z", "+00:00"))
    runtime = plan["runtime"]
    host = host_fingerprint(runtime, cwd)
    actions = approval.get("actions")
    require(digest({k: v for k, v in plan.items() if k != "planDigest"}) == plan["planDigest"]
            and runtime in {"codex", "claude"} and plan["binding"] and approval.get("planDigest") == plan["planDigest"]
            and approval.get("binding") == plan["binding"] and approval.get("hostFingerprint") == host
            and evidence.get("hostFingerprint") == host
            and isinstance(actions, list) and actions and set(actions) <= set(plan["actions"])
            and expiry.tzinfo is not None and expiry > datetime.now(timezone.utc),
            "permission_denied", "Figma 装配需要绑定实际 Run 宿主和逐项授权")
    command, skill_root, _ = CLIENTS[runtime]
    binary = shutil.which(command)
    require(binary, "temporarily_unavailable", "目标 Run 宿主未暴露相应 Runtime CLI")
    changes = {}
    if "configure-official-mcp" in actions:
        state = mcp_state(binary, runtime, cwd)
        require(state in {"missing", "configured"}, "state_conflict", "官方 MCP 配置无法安全复用")
        if state == "missing":
            args = (["mcp", "add", "figma", "--url", OFFICIAL_MCP] if runtime == "codex" else
                    ["mcp", "add", "--transport", "http", "--scope", "local", "figma", OFFICIAL_MCP])
            result = client_command(binary, args, cwd)
            require(result.returncode == 0 and mcp_state(binary, runtime, cwd) == "configured",
                    "unknown_outcome", "MCP 写入结果需要重新回读")
        changes["mcp"] = "configured-recheck-in-run"
    if "install-skill" in actions:
        require(source, "invalid_source", "缺少获准私有 Skill 源")
        directory = Path.home().resolve() / skill_root
        require(directory.resolve() == directory, "path_denied", "Skill 安装目录不能使用符号链接")
        directory.mkdir(parents=True, exist_ok=True)
        with lock(directory / ".enterprise-figma.lock"):
            changes["skill"] = install_skill(source, plan["sourceRevision"], directory)
    return {"changes": changes, "next": "recheck-original-issue-in-runtime", "oauth": plan["oauth"]}
