"""原生分配与自然语言需求接入。定时服务调用一次即退出。"""
import json
import plistlib
import sys
from pathlib import Path

from .contract import ROOT, digest, require
from .storage import lock


NATIVE_MODE = "<!-- enterprise-workflow:native -->"
INTAKE = "ENTERPRISE_INTAKE:"
INTAKE_MESSAGE = "需求已接收，正在初始化 Enterprise 工作包。"
RESULT = "ENTERPRISE_RESULT:"


def is_native_requirement(description):
    return isinstance(description, str) and description.splitlines()[:1] == [NATIVE_MODE]


def assigned_requirement(row, leader):
    description = row.get("description")
    if not isinstance(description, str) or not description.strip() or is_native_requirement(description):
        return False
    try:
        parsed = json.loads(description)
    except ValueError:
        parsed = None
    structured = isinstance(parsed, dict) and bool({"binding", "actionKey", "packageId"} & parsed.keys())
    return (not structured and row.get("status") not in {"done", "cancelled"}
            and row.get("assignee_id") == leader and row.get("assignee_type") == "agent"
            and not row.get("parent_issue_id") and not row.get("blocked_by")
            and row.get("blocked_count", 0) == 0)


def assignment_source(remote, issue, leader, runtime_id, base_sha, recovery=None):
    if not assigned_requirement(issue, leader):
        return "AWAITING_ASSIGNMENT", None
    rows = remote.runs(issue["id"])
    if not rows and issue.get("status") == "backlog":
        return "READY", {"mode": "backlog"}
    if not rows or any(row.get("status") not in {"completed", "failed", "cancelled"} for row in rows):
        return "AWAITING_NATIVE_HANDOFF", None
    if len(rows) != 1:
        return "RECOVERY_REVIEW_REQUIRED", None
    run = rows[0]
    config = getattr(remote, "config", {})
    resource = config.get("projectResource", {})
    if resource.get("executionMode") == "in_place" and run.get("work_dir") != config["repo"]:
        return "RECOVERY_REVIEW_REQUIRED", None
    if (run.get("status") != "completed" or run.get("kind") != "direct"
            or (run.get("attribution") or {}).get("source") != "direct_human"
            or run.get("workspace_id") != issue.get("workspace_id") or run.get("issue_id") != issue["id"]
            or run.get("agent_id") != leader or run.get("runtime_id") != runtime_id
            or run.get("delivered_comment_ids") or (run.get("result") or {}).get("pr_url")):
        return "RECOVERY_REVIEW_REQUIRED", None
    comments = [row for row in remote.comments(issue["id"]) if row.get("source_task_id") == run["id"]
                and row.get("issue_id") == issue["id"] and row.get("author_id") == leader
                and row.get("author_type") == "agent" and not row.get("deleted_at")]
    if len(comments) != 1:
        return "RECOVERY_REVIEW_REQUIRED", None
    receipt = comments[0]
    body = receipt.get("content")
    if not isinstance(body, str) or len(body) > 4000:
        return "RECOVERY_REVIEW_REQUIRED", None
    payload_text = body.removeprefix(INTAKE_MESSAGE + "\n")
    marker, _, payload = payload_text.partition(":")
    try:
        value = json.loads(payload)
    except ValueError:
        return "RECOVERY_REVIEW_REQUIRED", None
    if body.startswith(INTAKE_MESSAGE + "\n" + INTAKE) and value == {"outcome": "awaiting_initialization"}:
        mode = "native-intake"
    elif (marker + ":" == RESULT and isinstance(value, dict) and value.get("binding") is None
          and value.get("outcome") == "blocked" and isinstance(value.get("missingFields"), list)
          and "binding" in value["missingFields"] and recovery and recovery.get("runId") == run["id"]
          and recovery.get("requirementDigest") == digest(issue["description"])
          and recovery.get("baselineSha") == base_sha and recovery.get("evidenceRef")):
        mode = "approved-recovery"
    else:
        return "RECOVERY_REVIEW_REQUIRED", None
    return "READY", {"mode": mode, "runId": run["id"], "receiptDigest": digest(body)}


def poll_assignments(controller):
    from .live import DONE

    settings = controller.config.get("assignmentIntake")
    require(settings, "invalid_config", "该 Project 未启用原生分配入口")
    with lock(controller.store.path / ".assignment-intake.lock", blocking=False):
        state = controller.store.read()
        if state["stop"] or controller.store.globally_stopped():
            return {"status": "STOPPED"}
        controller.ensure_permission("dispatch")
        controller.ensure_permission("delivery")
        controller.ensure_project_execution()
        leader = controller.resources()["leader"]
        runtime_id = state["liveBindings"]["leader"]["runtimeId"]
        base = state.get("assignmentBaseline") or controller.config["baseSha"]
        packages = state.get("livePackages", {}).values()
        active = next((package for package in packages if package["status"] not in DONE), None)
        if active:
            return controller.observe(active["id"])
        known = {package["issue"] for package in packages}
        waiting = "AWAITING_ASSIGNMENT"
        for row in controller.remote.assigned_requirements(leader):
            issue_id = row["id"]
            if issue_id in known or not controller.parent_allowed(issue_id, "assignment"):
                continue
            current = controller.remote.issue(issue_id)
            status, source = assignment_source(controller.remote, current, leader, runtime_id, base,
                                               controller.grant.get("assignmentRecoveries", {}).get(issue_id))
            if source is None:
                if status != "AWAITING_ASSIGNMENT":
                    waiting = status
                continue
            package = controller.submit(issue_id, settings["case"], ingress="assignment")
            return controller.observe(package["id"])
        return {"status": waiting}


def launch_plan(config, config_path, approval_path, state_dir):
    require(config.get("assignmentIntake") and approval_path, "invalid_config", "启动计划需配置原生分配入口及批准文件")
    paths = [Path(item).expanduser().resolve() for item in (config_path, approval_path, state_dir)]
    repo = Path(config["repo"]).resolve()
    require(all(not item.is_relative_to(repo) for item in paths), "scope_denied", "服务配置和权威状态须在项目外")
    label = "com.multica.enterprise.intake." + digest([config["server"], config["workspace"], config["project"]])[:16]
    args = [str(Path(sys.executable).resolve()), "-B", "-m", "scripts.enterprise.live_cli",
            "--config", str(paths[0]), "--approval", str(paths[1]), "--state-dir", str(paths[2]), "poll-assignments", "--standby-if-unapproved"]
    return {"Label": label, "ProgramArguments": args, "WorkingDirectory": str(ROOT),
            "StartInterval": 15, "RunAtLoad": True, "StandardErrorPath": str(paths[2] / "intake.stderr"),
            "StandardOutPath": str(paths[2] / "intake.stdout")}


def write_launch_plan(path, plan):
    target = Path(path).expanduser()
    with target.open("xb") as output:
        plistlib.dump(plan, output)
    return target
