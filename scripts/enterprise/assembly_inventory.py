"""初始化器的只读平台快照，以及私有计划的文件边界。"""
import hashlib
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from .contract import EnterpriseError, ROOT, digest, require
from .live_policy import uuid
from .platform import find_cli, inspect_platform
from .storage import atomic_write, lock
from .transport import MulticaTransport, PENDING, TERMINAL, object_rows

MAX_ISSUES = 1000
MAX_RUN_READS = 60
SNAPSHOT_VERSION = 1


def private_path(path):
    raw = Path(path).expanduser().absolute()
    directory = raw.parent.resolve()
    require(directory.is_dir() and directory.stat().st_uid == os.getuid() and not directory.stat().st_mode & 0o077,
            "path_denied", "请使用由当前用户拥有的仓外 0700 目录")
    require(not directory.is_relative_to(ROOT) and not any((p / ".git").exists()
            for p in (directory, *directory.parents)), "path_denied", "私有装配文件须位于 Git 工作树之外")
    resolved = directory / raw.name
    require(not resolved.is_symlink(), "path_denied", "私有装配文件不能为符号链接")
    return resolved


def write_private(path, value):
    target = private_path(path)
    with lock(target.parent / ".initializer.lock"):
        require(not target.exists(), "path_denied", "请指定新的私有装配文件")
        atomic_write(target, value)
    return target


def read_private(path):
    target = private_path(path)
    require(target.is_file() and target.stat().st_uid == os.getuid()
            and not target.stat().st_mode & 0o077 and target.stat().st_size <= 40_000_000,
            "path_denied", "私有装配文件需为当前用户拥有的 0600 文件")
    return json.loads(target.read_text(encoding="utf-8"))


def select_workspace(cli, profile, workspace=None):
    if profile is None:
        profiles = sorted(p.name for p in (Path.home() / ".multica" / "profiles").glob("desktop-*")
                          if p.is_dir() and (p / "config.json").is_file())
        require(len(profiles) <= 1, "ambiguous_profile", "存在多个 Desktop profile，请明确选择")
        profile = next(iter(profiles), "default")
    require(isinstance(profile, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,120}", profile),
            "invalid_config", "Multica profile 名无效")
    binary = find_cli(cli)
    require(binary, "temporarily_unavailable", "找不到 Multica CLI")
    remote = MulticaTransport(binary, {"profile": profile})
    if workspace:
        remote.config["workspace"] = uuid(workspace)
        return remote
    # 有多个工作区时，先使用已配置的环境选择，否则由用户指定准确 ID。
    configured = os.environ.get("MULTICA_WORKSPACE_ID")
    rows = object_rows(remote.call("workspace", "list"))
    matches = [row["id"] for row in rows if not configured or row.get("id") == configured]
    require(len(matches) == 1, "ambiguous_workspace", "当前 profile 有多个或没有工作区，请提供 Workspace ID")
    remote.config["workspace"] = uuid(matches[0])
    return remote


def scoped(rows, workspace):
    index = {}
    for row in object_rows(rows):
        identity = uuid(row.get("id"))
        require(row.get("workspace_id") == workspace and identity not in index, "scope_denied", "工作区回读越界或有重复 ID")
        index[identity] = row
    return index


def read_issues(remote):
    workspace = remote.config["workspace"]
    result = {}
    fields = "id,workspace_id,identifier,status,status_category,assignee_type,assignee_id,project_id,parent_issue_id"
    while len(result) < MAX_ISSUES:
        page = remote.call("issue", "list", "--fields", fields, "--limit", "100", "--offset", str(len(result)))
        require(isinstance(page, dict) and type(page.get("has_more")) is bool, "unknown_interface", "任务分页证据不可用")
        rows = scoped(page.get("issues"), workspace)
        require(not result.keys() & rows.keys(), "state_conflict", "任务分页内容变化，重新回读")
        result.update(rows)
        if not page["has_more"]:
            return result
        require(rows, "unknown_interface", "任务分页未推进")
    raise EnterpriseError("incomplete_inventory", "工作区任务超过单次回读上限")


def select_project(remote, projects, project_id):
    if project_id:
        project_id = uuid(project_id)
        require(project_id in projects, "scope_denied", "指定 Project 不在活动工作区清单")
    else:
        require(len(projects) <= 1, "ambiguous_project", "当前 Workspace 有多个 Project，请提供准确 ID")
        project_id = next(iter(projects), None)
    remote.config["project"] = project_id
    return project_id


def read_workspace(remote, project=None, platform=True):
    workspace = remote.config["workspace"]
    identity = remote.call("workspace", "get", workspace)
    require(isinstance(identity, dict) and identity.get("id") == workspace, "scope_denied", "Workspace ID 回读不符")
    with ThreadPoolExecutor(max_workers=6) as pool:
        kinds = ("agent", "skill", "squad", "runtime")
        inventories = {kind: pool.submit(remote.inventory, kind) for kind in kinds}
        projects_call = pool.submit(remote.call, "project", "list")
        issues_call = pool.submit(read_issues, remote)
        rows = {k: scoped(v.result(), workspace) for k, v in inventories.items()}
        projects = scoped(projects_call.result(), workspace)
        issues = issues_call.result()
        project_id = select_project(remote, projects, project)
        project_resources = pool.submit(remote.call, "project", "resource", "list", project_id) if project_id else None
        details = {}
        for kind, command in (
                ("skill", lambda rid: remote.call("skill", "get", rid, "--with-content")),
                ("bindings", lambda rid: remote.call("agent", "skills", "list", rid)),
                ("members", lambda rid: remote.call("squad", "member", "list", rid))):
            key = {"skill": "skill", "bindings": "agent", "members": "squad"}[kind]
            details[kind] = {rid: pool.submit(command, rid) for rid in rows[key]}
        active_issues = [row["id"] for row in issues.values()
                         if row.get("status_category", row.get("status")) not in {"done", "cancelled", "canceled"}]
        inspected = list(issues) if len(issues) <= MAX_RUN_READS else active_issues
        require(len(inspected) <= MAX_RUN_READS, "incomplete_inventory", "活动任务超出 Run 回读上限")
        runs = {rid: pool.submit(remote.call, "issue", "runs", rid) for rid in inspected}
        return workspace_snapshot(remote, identity, rows, projects, issues, details, runs, project_resources, platform)


def workspace_snapshot(remote, identity, rows, projects, issues, details, runs, project_resources, platform):
    workspace, project = remote.config["workspace"], remote.config["project"]
    agents = {}
    for rid, raw in rows["agent"].items():
        agent = {key: raw.get(key) for key in ("id", "name", "instructions", "runtime_id", "runtime_bound",
                                               "model", "status", "permission_mode", "owner_id", "archived_at")}
        bindings = scoped(details["bindings"][rid].result(), workspace)
        agent["bindings"] = {key: item.get("enabled") for key, item in bindings.items()}
        agents[rid] = agent
    skills = {}
    for rid, task in details["skill"].items():
        row = task.result()
        require(isinstance(row, dict) and row.get("id") == rid and row.get("workspace_id") == workspace
                and isinstance(row.get("content"), str) and type(row.get("revision")) is int,
                "unknown_interface", "Skill 内容与版本未完整回读")
        files = {value["path"]: value["content"] for value in object_rows(row.get("files", []))}
        require(len(files) == len(row.get("files", [])) and all(isinstance(v, str) for v in files.values()),
                "unknown_interface", "Skill 支持文件不能完整回读")
        skills[rid] = {**{key: row.get(key) for key in ("id", "name", "description", "content", "revision")},
                       "files": files, "contentDigest": digest([row["content"].strip(), files])}
    squads = {}
    for rid, raw in rows["squad"].items():
        members = object_rows(details["members"][rid].result())
        require(all(item.get("squad_id") == rid for item in members), "scope_denied", "小队成员回读越界")
        squads[rid] = {**{k: raw.get(k) for k in ("id", "name", "leader_id", "instructions", "handoff_mode",
                                                 "archived_at")},
                       "members": [{k: item.get(k) for k in ("id", "member_id", "member_type", "role")} for item in members]}
    run_data = {}
    for rid, task in runs.items():
        verified = scoped(task.result(), workspace)
        require(all(value.get("issue_id") == rid and value.get("status") in PENDING | TERMINAL
                    for value in verified.values()), "unknown_interface", "Run 归属或状态未知")
        run_data[rid] = [{k: value.get(k) for k in ("id", "agent_id", "runtime_id", "status", "kind")} for value in verified.values()]
    resources = []
    if project_resources:
        raw = project_resources.result()
        entries = scoped(raw.get("resources") if isinstance(raw, dict) else raw, workspace)
        require(all(item.get("project_id") == project for item in entries.values()), "scope_denied", "项目资源回读越界")
        # 安装仅校验关联身份，不持久化本地路径和仓库连接信息。
        resources = [{k: item.get(k) for k in ("id", "resource_type", "project_id")} for item in entries.values()]
    runtimes = {rid: {k: item.get(k) for k in ("id", "provider", "daemon_id", "status", "runtime_mode")}
                for rid, item in rows["runtime"].items()}
    meta = platform_metadata(remote) if platform else {}
    return {"schemaVersion": SNAPSHOT_VERSION, "capturedAt": datetime.now(timezone.utc).isoformat(),
            "scope": {"profile": remote.config["profile"], "workspace": workspace, "project": project},
            "workspace": {key: identity.get(key) for key in ("id", "name", "slug")},
            "projects": {rid: {key: p.get(key) for key in ("id", "title", "status", "issue_count")}
                         for rid, p in projects.items()}, "projectResources": resources,
            "agents": agents, "skills": skills, "squads": squads, "runtimes": runtimes, "issues": issues,
            "runs": run_data, "allIssueRunsRead": len(run_data) == len(issues), "platform": meta}


def platform_metadata(remote):
    workspace, project = remote.config["workspace"], remote.config["project"]
    report = inspect_platform({"workspaceRef": workspace, "projectRef": project,
                               "standards": {"source": None, "sha256": None}}, cli=remote.binary)
    daemon = remote.call("daemon", "status")
    require(isinstance(daemon, dict), "unknown_interface", "Daemon 状态格式不可用")
    report["daemon"] = {key: daemon.get(key) for key in
                        ("status", "cli_version", "daemon_id", "active_task_count", "running_task_count")}
    report["serverReachable"] = True
    report["profile"] = remote.config["profile"]
    report["authorizedScope"] = "workspace-read-only"
    report["actualMulticaScope"] = "verified-workspace-read"
    # CLI 帮助只证明接口形态，目标工作区写入仍取实时回读。
    report["setupClientSha256"] = hashlib.sha256(Path(remote.binary).read_bytes()).hexdigest()
    return report
