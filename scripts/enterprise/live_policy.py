"""真实试点配置、作用域与分层预算。配置只引用站外批准和隔离证据。"""
import json
import os
import re
import stat
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from .contract import digest, require, safe_path, validate_file

UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", re.I)
SHA = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")
ROLE_TYPES = {"leader", "developer", "reviewer"}
CORE_RUNTIMES = {"codex", "claude", "kiro"}
RUNTIMES = CORE_RUNTIMES | {"qoder"}
INHERITED_MODEL = "runtime-default"
BOUNDARIES = {"repo-isolation", "read-write-scope", "process-policy", "network-policy",
              "credentials", "state-isolation", "verifier-isolation", "project-rules", "spend-limit"}
OPERATIONS = {"install", "dispatch", "delivery", "cancel"}
BUDGET = {"apiSeconds": 12, "runtimeSeconds": 1800, "leaderSeconds": 600,
          "developerSeconds": 1500, "reviewerSeconds": 900, "observeSeconds": 45,
          "packageSeconds": 3600, "maxWaitSeconds": 1800, "observations": 120,
          "pollSeconds": 3, "reworks": 1, "apiRetries": 2}


def uuid(value):
    require(isinstance(value, str) and UUID.fullmatch(value), "scope_denied", "期望平台返回完整 UUID")
    return value


def load_config(path):
    file = Path(path).expanduser()
    require(file.is_file() and file.stat().st_size <= 65536, "invalid_config", "试点配置缺失或过大")
    config = json.loads(file.read_text())
    validate_config(config)
    return config


def validate_config(config):
    require(isinstance(config, dict) and config.get("environment") == "multica-pilot",
            "scope_denied", "真实命令只接收独立试点配置")
    for key in ("workspace", "project"):
        uuid(config[key])
    server = urlsplit(config["server"])
    require(server.hostname and server.scheme == "https" and not server.username
            and not server.password and server.path in {"", "/"} and not server.query and not server.fragment,
            "scope_denied", "试点服务须指定 HTTPS 源，禁止 URL 携带凭据")
    require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", config["profile"]),
            "scope_denied", "真实试点须指定独立 CLI profile")
    require(re.fullmatch(r"[a-z][a-z0-9-]{2,24}", config["prefix"]), "invalid_config", "试点资源前缀无效")
    validate_file(config["roles"], "live-role-bindings-v1.json")
    mode = config.get("assemblyMode", "semi-automatic")
    require(mode in {"manual", "semi-automatic", "automatic"}, "invalid_config", "未知装配模式")
    existing = []
    for item in config["roles"].values():
        if item.get("runtimeId"):
            uuid(item["runtimeId"])
        if item.get("runtime"):
            require(item["runtime"] in RUNTIMES, "invalid_config", "Runtime 类型无效")
        if item.get("model"):
            require(isinstance(item["model"], str) and re.fullmatch(r"[\w./:-]{1,120}", item["model"]),
                    "invalid_config", "模型名称无效")
        if mode == "automatic":
            require(item.get("model") != INHERITED_MODEL and all(item.get(field) for field in ("runtime", "runtimeId", "model", "provider",
                                                     "accountRef", "daemonRef")),
                    "invalid_config", "Automatic 缺明确的 Runtime、模型、提供商、账户或执行环境")
        if item.get("agentId"):
            existing.append(uuid(item["agentId"]))
    require(len(existing) == len(set(existing)), "scope_denied", "角色不能共用 Agent")
    require(config["allowedPaths"] and all(safe_path(p) for p in config["allowedPaths"]),
            "scope_denied", "必须提供文件白名单")
    validate_project_config(config)
    require(SHA.fullmatch(config["baseSha"]), "invalid_config", "缺有效 Git SHA 或目录基线摘要")
    require(isinstance(config["repo"], str) and Path(config["repo"]).is_absolute(),
            "invalid_config", "试点仓须用获准目录的绝对路径")
    checks = config["checks"]
    assertions = config.get("trustedAssertions")
    available = {"filter-control", "empty-state", "email-type", "status-announcement"}
    if assertions is not None:
        require(isinstance(assertions, dict) and assertions, "invalid_config", "独立静态断言为空")
        for spec in assertions.values():
            require(isinstance(spec, dict) and set(spec) == {"path", "containsOnce"}
                    and spec["path"] in config["allowedPaths"] and isinstance(spec["containsOnce"], list)
                    and spec["containsOnce"] and all(isinstance(x, str) and 0 < len(x) <= 500
                                                      for x in spec["containsOnce"]),
                    "invalid_config", "独立静态断言必须绑定获准路径")
        available = set(assertions)
    else:
        require(set(config["allowedPaths"]) <= {"index.html", "app.js", "style.css"}, "invalid_config",
                "真实项目须配置独立验收断言")
    require(checks and checks.keys() <= {"live-01", "live-02"} and all(
        isinstance(items, list) and items and len(items) == len(set(items)) and set(items) <= available
        for items in checks.values()), "invalid_config", "验收集须来自受控判卷目录")
    intake = config.get("assignmentIntake")
    if intake is not None:
        require(isinstance(intake, dict) and set(intake) == {"case"} and intake["case"] in checks
                and "projectResource" in config, "invalid_config", "原生分配入口须绑定 Project 与获准验收用例")
    verification = config.get("verificationIds", [])
    verifier = config.get("trustedVerifier")
    if verification or verifier is not None:
        require(isinstance(verification, list) and 0 < len(verification) <= 10
                and all(isinstance(item, str) and re.fullmatch(r"[a-z][a-z0-9-]{1,60}", item) for item in verification)
                and len(set(verification)) == len(verification), "invalid_config", "真实验证项 ID 无效")
        require(isinstance(verifier, dict) and isinstance(verifier.get("path"), str)
                and Path(verifier["path"]).is_absolute() and re.fullmatch(r"[a-f0-9]{64}", verifier.get("sha256", ""))
                and type(verifier.get("timeoutSeconds", 90)) is int
                and 1 <= verifier.get("timeoutSeconds", 90) <= 120, "invalid_config", "独立验证入口配置无效")
    require(config.get("budget", {}).keys() <= BUDGET.keys(), "invalid_config", "未知预算字段")
    for key, value in config.get("budget", {}).items():
        require(type(value) is int and (0 if key in {"reworks", "apiRetries"} else 1) <= value <=
                (36000 if key.endswith("Seconds") else 1000), "invalid_config", f"预算字段 {key} 无效")
    return config


def validate_project_config(config):
    from .live_project import remote_identity

    spec = config.get("projectResource")
    remotes = config.get("expectedRemotes", {})
    require(isinstance(remotes, dict) and all(isinstance(name, str) and re.fullmatch(r"[\w.-]+", name)
                                              for name in remotes), "invalid_config", "远端授权格式无效")
    for value in remotes.values():
        remote_identity(value)
    root = config.get("repositoryRoot")
    require(root is None or isinstance(root, str) and Path(root).is_absolute(), "invalid_config", "仓库根目录无效")
    native = config.get("nativeWorktree")
    if spec is None:
        require(not remotes and root is None and native is None and "trustedAssertions" not in config,
                "invalid_config", "真实项目须配置 Multica Project 资源")
        return
    require(isinstance(spec, dict) and spec.get("type") in {"local_directory", "github_repo"}
            and spec.get("executionMode") in {"worktree", "in_place"}
            and type(spec.get("git", True)) is bool, "invalid_config", "项目资源配置无效")
    uuid(spec.get("id"))
    uuid(spec.get("daemonId"))
    if spec["type"] == "github_repo":
        require(spec.get("git", True) and spec["executionMode"] == "worktree",
                "invalid_config", "GitHub 资源须使用 Worktree")
        remote_identity(spec.get("url"))
    if spec.get("git") is False:
        require(spec["executionMode"] == "in_place" and not remotes and root is None,
                "invalid_config", "非 Git 目录只支持串行 In Place")
    if spec["executionMode"] == "in_place":
        require(root in {None, config["repo"]}, "invalid_config", "In Place 必须绑定项目根目录")
    if native is not None:
        require(isinstance(native, dict) and set(native) == {"provider", "workspacesRoot"}
                and native["provider"] == "multica-task-root-index" and isinstance(native["workspacesRoot"], str)
                and Path(native["workspacesRoot"]).is_absolute() and spec["type"] == "local_directory"
                and spec["executionMode"] == "worktree" and root in {None, config["repo"]},
                "invalid_config", "原生目录索引需要独立获准的 Daemon 根目录和本地 Git Worktree 资源")


def scope(config):
    return {"liveScope": True, "workspaceRef": "live-" + digest([config["server"], config["workspace"]])[:25],
            "projectRef": config["project"]}


def approval(path, config, operation):
    require(path, "permission_denied", "真实写入须提供批次授权文件")
    source = Path(path).expanduser()
    require(source.is_file() and not source.is_symlink() and source.stat().st_uid == os.getuid()
            and not stat.S_IMODE(source.stat().st_mode) & 0o077 and source.stat().st_size <= 65536,
            "permission_denied", "批次授权文件须由操作员持有且权限为 0600")
    data = json.loads(source.read_text())
    expires = datetime.fromisoformat(data["expiresAt"])
    uuid(data.get("operatorId"))
    limits = data["limits"]
    spending = data.get("spendingPolicy", "capped")
    expected_boundaries = BOUNDARIES
    if spending == "unlimited":
        require("costCents" in limits and limits["costCents"] is None and data.get("modelRunConfirmed") is True,
                "permission_denied", "不限额必须经用户明确批准，并显式记录费用上限为空")
        expected_boundaries = BOUNDARIES - {"spend-limit"}
    else:
        require(spending == "capped" and type(limits.get("costCents")) is int and limits["costCents"] >= 0,
                "permission_denied", "限额批次须明确费用上限")
    project_intake = data.get("projectAssignmentIntake", False)
    require(type(project_intake) is bool and (not project_intake or config.get("assignmentIntake")),
            "permission_denied", "项目级原生分配须单独授权")
    allowed_issues = data.get("parentIssues", [])
    require(isinstance(allowed_issues, list) and len(allowed_issues) <= 20,
            "permission_denied", "批次允许的父 Issue 必须是有限列表")
    for issue_id in allowed_issues:
        uuid(issue_id)
    recoveries = data.get("assignmentRecoveries", {})
    require(isinstance(recoveries, dict) and set(recoveries) <= set(allowed_issues),
            "permission_denied", "旧 Run 恢复必须逐 Issue 批准")
    for item in recoveries.values():
        require(isinstance(item, dict) and set(item) == {"runId", "requirementDigest", "baselineSha", "evidenceRef"}
                and isinstance(item["requirementDigest"], str) and re.fullmatch(r"[a-f0-9]{64}", item["requirementDigest"])
                and isinstance(item["baselineSha"], str) and SHA.fullmatch(item["baselineSha"])
                and isinstance(item["evidenceRef"], str) and item["evidenceRef"].strip(),
                "permission_denied", "旧 Run 对账证据不完整")
        uuid(item["runId"])
    require(expires.tzinfo and expires > datetime.now(timezone.utc)
            and data.get("configDigest") == digest(config) and data.get("approvalRef")
            and operation in data.get("operations", []) and set(data["operations"]) <= OPERATIONS
            and set(data.get("isolationEvidence", {})) >= expected_boundaries
            and all(data["isolationEvidence"].get(key) for key in expected_boundaries)
            and all(type(limits.get(key)) is int and limits[key] >= 0
                    for key in ("issues", "agents", "squads", "skills"))
            and data.get("networkRef") and data.get("accountRef"),
            "permission_denied", "批次授权失效、作用域不符或隔离/预算证据不全")
    return data
