"""显式 V1.5 接入口。无真实试点配置或批准时不写平台。"""
import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

from .contract import ROOT, EnterpriseError, digest, require
from .live_binding import binding_report
from .live import LiveCoordinator, capability_registry
from .live_install import install, installation_plan
from .live_intake import launch_plan, poll_assignments, write_launch_plan
from .live_policy import approval, load_config, scope
from .platform import find_cli, inspect_platform
from .runtimes import probe_command
from .storage import Store
from .transport import MulticaTransport

EXIT = {"submitted": 0, "completed": 0, "accepted": 0, "running": 10, "failed": 20,
        "blocked": 21, "cancelled": 22, "unknown": 23, "denied": 24}
ERRORS = {"permission_denied": "denied", "scope_denied": "denied", "unknown_outcome": "unknown",
          "temporarily_unavailable": "unknown", "stale_evidence": "blocked",
          "state_conflict": "blocked", "plan_changed": "blocked", "capability_unverified": "blocked",
          "install_incomplete": "blocked", "stopped": "blocked"}
COMMANDS = {
    "issue.dispatch": ((("issue", "create"), "--assignee-id"), (("issue", "list"), "--offset")),
    "event.consume": ((("issue", "runs"), "--output"), (("issue", "comment", "list"), "--full")),
    "dependency.wait": ((("issue", "runs"), "--output"),),
    "event.wakeup": (),
}
INSTALL_COMMANDS = (("agent", "create", "--permission-mode"), ("squad", "create", "--leader"),
                    ("squad", "member", "add", "--member-id"), ("skill", "import", "--on-conflict"),
                    ("agent", "skills", "add", "--skill-ids"))


def interface_flags(cli):
    values = {key: bool(checks) and all(flag in (probe_command([cli, *parts, "--help"]) or "")
                                        for parts, flag in checks) for key, checks in COMMANDS.items()}
    issue_list_help = probe_command([cli, "issue", "list", "--help"]) or ""
    values["assignmentIntake"] = all(flag in issue_list_help for flag in ("--assignee-id", "--status", "--offset"))
    values["blockersFlag"] = "--blocked-by" in (probe_command([cli, "issue", "create", "--help"]) or "")
    values["delivery"] = "--idempotency-key" in (probe_command([cli, "issue", "comment", "add", "--help"]) or "")
    values["installation"] = all(flag in (probe_command([cli, *parts, "--help"]) or "")
                                  for *parts, flag in INSTALL_COMMANDS)
    agent_help = probe_command([cli, "agent", "create", "--help"]) or ""
    runtime_help = next((line for line in agent_help.splitlines() if "--runtime-id" in line
                         and line.lstrip().startswith("--runtime-id ")), "")
    values["unboundAgentCreate"] = bool(runtime_help and "required" not in runtime_help.lower())
    values["quality.verify"] = (ROOT / "scripts/enterprise/live_verify.py").is_file()
    return values


def validate_cli(cli, grant):
    path = Path(cli).resolve()
    require(grant.get("cliSha256") == hashlib.sha256(path.read_bytes()).hexdigest(),
            "scope_denied", "真实操作要求 CLI 文件摘要与批次授权一致")
    return cli


def parser():
    p = argparse.ArgumentParser(description="Multica Enterprise V1.5 隔离真实试点")
    p.add_argument("--config", required=True)
    p.add_argument("--state-dir", required=True)
    p.add_argument("--approval")
    commands = p.add_subparsers(dest="command", required=True)
    for command in ("diagnose", "plan-install", "plan-cleanup", "binding-plan"):
        commands.add_parser(command)
    for command in ("stop", "resume"):
        commands.add_parser(command).add_argument("--global", dest="global_scope", action="store_true")
    poll = commands.add_parser("poll-assignments")
    poll.add_argument("--standby-if-unapproved", action="store_true")
    service = commands.add_parser("plan-assignment-service")
    service.add_argument("--output-plist")
    inbox = commands.add_parser("serve-inbox")
    inbox.add_argument("issue")
    inbox.add_argument("--case", choices=("live-01", "live-02"), required=True)
    apply = commands.add_parser("apply-install")
    apply.add_argument("--approve-plan", required=True)
    apply.add_argument("--skill-archive")
    submit = commands.add_parser("submit")
    submit.add_argument("issue")
    submit.add_argument("--case", choices=("live-01", "live-02"), required=True)
    for command in ("observe", "serve", "status", "cancel"):
        commands.add_parser(command).add_argument("package")
    return p


def open_read_store(path, config):
    try:
        return Store(path, scope(config))
    except EnterpriseError as e:
        if e.code == "not_initialized" or not Path(path).exists():
            return None
        raise


def state_outcome(status):
    return {"ACCEPTED": "accepted", "FAILED": "failed", "BLOCKED": "blocked",
            "CANCELLED": "cancelled"}.get(status, "running")


def summary(package):
    # 终端证据不回显需求正文、内部路径、角色或平台对象原始标识。
    return {**{k: package[k] for k in ("id", "status", "revision", "attempt", "stateVersion", "observations", "bindings")},
            "reason": package.get("reason"), "lastError": package.get("lastError"),
            "evidence": package.get("evidence"), "remoteCancellation": package.get("remoteCancellation")}


def execute(args):
    config = load_config(args.config)
    command = args.command
    if command == "plan-assignment-service":
        plan = launch_plan(config, args.config, args.approval, args.state_dir)
        if args.output_plist:
            write_launch_plan(args.output_plist, plan)
        return "completed", {"label": plan["Label"], "registered": False, "intervalSeconds": plan["StartInterval"]}
    if command == "poll-assignments" and args.standby_if_unapproved:
        require(config.get("assignmentIntake") and args.approval,
                "invalid_config", "后台待命需要 Project 分配配置及批准文件路径")
        approval_path = Path(args.approval).expanduser()
        if not approval_path.exists() and not approval_path.is_symlink():
            return "completed", {"status": "AWAITING_APPROVAL"}
    store = open_read_store(args.state_dir, config)
    if command == "plan-cleanup":
        require(store, "not_initialized", "试点尚未初始化")
        state = store.read()
        resources = [{"kind": value["type"], "ownership": value["ownership"], "idDigest": digest(value["id"])[:12]}
                     for value in state.get("liveInstall", {}).values()]
        outstanding = [entry["request"]["operation"] for entry in state.get("liveActions", {}).values()
                       if entry["phase"] == "sent"]
        return "completed", {"dryRun": True, "resources": resources, "unreconciled": outstanding,
                             "action": "review-and-authorize-cleanup-separately"}
    if command in {"stop", "resume", "status"}:
        require(store, "not_initialized", "试点尚未初始化")
        if command == "status":
            p = store.read().get("livePackages", {}).get(args.package)
            require(p, "not_found", "试点工作包不存在")
            return state_outcome(p["status"]), summary(p)
        if args.global_scope:
            store.set_global(command == "stop")
        else:
            with store.transaction() as state:
                state["stop"] = command == "stop"
        return "completed", {"stopped": command == "stop", "scope": "state-root" if args.global_scope else "live-project"}

    cli = find_cli(config.get("cli"))
    require(cli, "temporarily_unavailable", "找不到 Multica CLI")
    remote = MulticaTransport(cli, config)
    flags = interface_flags(cli)
    if command == "diagnose":
        result = inspect_platform({"workspaceRef": "live", "projectRef": "pilot",
                                   "standards": config.get("standards", {"source": None, "sha256": None})}, cli=cli)
        # 标准探测入口是 V1 合成复用件，真实报告替换其作用域和 Registry。
        result.update(authorizedScope="real-pilot-read-only", actualMulticaScope="unknown")
        try:
            remote.project()
            result["actualMulticaScope"] = "configured-project-readable"
            context = remote.project_context()
            if context:
                result["projectResource"] = {k: context[k] for k in ("resourceType", "executionMode", "rules", "gitPush")}
                result["projectResource"]["contextDigest"] = digest(context)
            result["inventory"] = {k: len(remote.inventory(k)) for k in ("agent", "squad", "skill", "runtime")}
        except EnterpriseError as error:
            result["scopeError"] = error.code
        result["capabilities"] = capability_registry(config, None, flags)
        result["interfaceCandidates"] = flags
        return "completed", result
    if command == "binding-plan":
        records = store.read().get("liveInstall", {}) if store else {}
        return "completed", binding_report(remote, config, records, flags["unboundAgentCreate"])
    if command == "plan-install":
        return "completed", installation_plan(remote, config, store, flags["unboundAgentCreate"])

    operation = "install" if command == "apply-install" else "cancel" if command == "cancel" else "dispatch"
    grant = approval(args.approval, config, operation)
    validate_cli(cli, grant)

    def check_write():
        require(digest(approval(args.approval, config, operation)) == digest(grant),
                "permission_denied", "批次授权在执行期间变化")
    remote.before_write = check_write
    if command == "apply-install":
        require(flags["installation"], "capability_unverified", "本机 CLI 的装配候选接口不完整")
        store = store or Store(args.state_dir, scope(config), create=True)
        result = install(remote, config, store, grant, args.approve_plan, args.skill_archive,
                         flags["unboundAgentCreate"])
        return ("running" if result["stage"] == "waiting_for_user" else "completed"), result
    require(store, "not_initialized", "试点尚未初始化")
    if grant.get("capabilities", {}).get("dependency.wait", {}).get("state") == "verified":
        flags["dependency.wait"] = flags["dependency.wait"] and flags["blockersFlag"]
    controller = LiveCoordinator(store, config, remote, grant, capability_registry(config, grant, flags))
    if command == "poll-assignments":
        require(flags["assignmentIntake"] and flags["delivery"], "capability_unverified", "缺分配查询或幂等交付接口")
        result = poll_assignments(controller)
        if result["status"] in {"STOPPED", "AWAITING_ASSIGNMENT", "AWAITING_NATIVE_HANDOFF",
                               "RECOVERY_REVIEW_REQUIRED"}:
            return "completed", result
        return state_outcome(result["status"]), summary(result)
    if command in {"submit", "serve-inbox"}:
        require(flags["delivery"], "capability_unverified", "缺幂等交付评论接口")
        if command == "submit":
            return "submitted", summary(controller.submit(args.issue, args.case))
        return observe_inbox(controller, args.issue, args.case)
    if command == "cancel":
        result = controller.cancel(args.package)
        pending = {"unknown_issue", "unknown_run", "unknown_outcome", "temporarily_unavailable"}
        return ("unknown" if set(result.get("remoteCancellation", [])) & pending else
                state_outcome(result["status"])), summary(result)
    result = controller.observe(args.package, continuous=command == "serve")
    if result["status"] not in {"ACCEPTED", "FAILED", "BLOCKED", "CANCELLED"} and result.get("lastError") == "unknown_outcome":
        return "unknown", summary(result)
    return state_outcome(result["status"]), summary(result)


def observe_inbox(controller, issue_id, case):
    require(issue_id in controller.grant.get("parentIssues", []), "permission_denied", "父 Issue 未获准")
    budget = controller.budget
    until = time.monotonic() + budget["maxWaitSeconds"]
    for _ in range(budget["observations"]):
        if time.monotonic() >= until or controller.store.read()["stop"] or controller.store.globally_stopped():
            break
        controller.ensure_permission("dispatch")
        row = controller.remote.issue(issue_id)
        if row.get("description") and row.get("status") not in {"done", "cancelled", "backlog"}:
            package = controller.submit(issue_id, case)
            result = controller.observe(package["id"], continuous=True)
            return state_outcome(result["status"]), summary(result)
        time.sleep(max(0, min(until - time.monotonic(), budget["pollSeconds"])))
    return "running", {"status": "AWAITING_INTAKE"}


def main():
    args = parser().parse_args()
    try:
        outcome, result = execute(args)
        body = {"operation": args.command, "outcome": outcome, "result": result}
    except EnterpriseError as error:
        outcome = ERRORS.get(error.code, "blocked")
        body = {"operation": args.command, "outcome": outcome, "error": {"code": error.code, "message": str(error)}}
    except BlockingIOError:
        outcome = "blocked"
        body = {"operation": args.command, "outcome": outcome,
                "error": {"code": "observer_busy", "message": "同一项目已有活动观察者"}}
    except (OSError, ValueError, KeyError, TypeError):
        outcome = "blocked"
        body = {"operation": args.command, "outcome": outcome,
                "error": {"code": "invalid_config_or_interface", "message": "配置、状态或平台响应无法验证"}}
    print(json.dumps(body, ensure_ascii=False, indent=2))
    return EXIT[outcome]


if __name__ == "__main__":
    sys.exit(main())
