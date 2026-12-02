"""本地开发与合成试点命令。"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

from .contract import ROOT, EnterpriseError, project_config, require
from .coordination import Coordinator, assert_permission, plan_requirement
from .installation import apply_plan, make_plan
from .native import reconcile_step, workflow_plan
from .platform import inspect_platform
from .providers import synthetic_registry
from .storage import Store


def parser():
    root = argparse.ArgumentParser(description="Multica Enterprise 本地 V1")
    root.add_argument("--config", default=str(ROOT / "config/project.example.json"))
    root.add_argument("--state-dir", default=str(ROOT / ".enterprise-local"))
    sub = root.add_subparsers(dest="command", required=True)
    for operation in ("install", "initialize", "update", "repair", "uninstall"):
        cmd = sub.add_parser(operation)
        if operation in {"initialize", "install"}:
            cmd.add_argument("--apply", action="store_true", help="仅应用到本地合成账本")
            cmd.add_argument("--approve-plan", help="需要绑定先前预演时填写 planDigest")
    for name in ("diagnose", "validate"):
        sub.add_parser(name)
    for name in ("deploy", "migrate", "publish"):
        sub.add_parser(name)
    for name in ("plan", "submit", "run"):
        sub.add_parser(name).add_argument("requirement")
    for name in ("native-plan", "native-reconcile", "figma-delivery"):
        sub.add_parser(name).add_argument("requirement", help="Leader 已核验的本地事实或平台回读 JSON")
    recover = sub.add_parser("native-recover", help="在原子任务范围内恢复获准的 Native Run")
    recover.add_argument("checkpoint")
    recover.add_argument("--approval", required=True)
    recover.add_argument("--profile")
    recover.add_argument("--cli")
    for name in ("observe", "status", "cancel"):
        cmd = sub.add_parser(name)
        cmd.add_argument("package")
        if name == "observe":
            cmd.add_argument("--once", action="store_true")
            cmd.add_argument("--external-worker", action="store_true", help="观察并可派发合成 Run，角色由独立载体执行")
        if name == "cancel":
            cmd.add_argument("--state-version", type=int)
    worker = sub.add_parser("synthetic-worker", help="执行已派发的本地固定角色")
    worker.add_argument("package")
    worker.add_argument("role", choices=("developer", "reviewer"))
    for name in ("stop", "resume"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--global", dest="global_scope", action="store_true")
    return root


def open_store(args, config, create=False, optional=False):
    try:
        return Store(args.state_dir, config, create=create)
    except EnterpriseError as error:
        if optional and (not Path(args.state_dir).exists() or error.code == "not_initialized"):
            return None
        raise


def read_requirement(path):
    raw = Path(path)
    require(raw.is_file() and raw.stat().st_size <= 65536, "schema_invalid", "需求文件缺失或超限")
    requirement = json.loads(raw.read_text())
    require(isinstance(requirement, dict), "schema_invalid", "需求须是 JSON 对象")
    return requirement


def execute(args):
    command = args.command
    if command == "figma-delivery":
        from .figma_workflow import delivery_visual

        data = read_requirement(args.requirement)
        design = workflow_plan(data["facts"]).get("designHandoff")
        require(design and design["state"] == "selected" and data.get("actorId")
                and data["actorId"] not in data.get("developerActorIds", []) and data.get("developerActorIds"),
                "evidence_denied", "缺独立 QA 身份或设计交接")
        return {"section": delivery_visual(design, data["visualEvidence"], data["candidateSha"], data["actorId"],
                                           require_inspection=True)}
    if command in {"native-plan", "native-reconcile"}:
        operation = workflow_plan if command == "native-plan" else reconcile_step
        return operation(read_requirement(args.requirement))
    if command == "native-recover":
        from .assembly_inventory import private_path, read_private, select_workspace
        from .native_recovery import resume
        from .live_policy import uuid

        grant = read_private(args.approval)
        checkpoint = read_private(args.checkpoint)
        remote = select_workspace(args.cli, args.profile or grant["profile"], grant["workspace"])
        require(remote.config["profile"] == grant["profile"]
                and hashlib.sha256(Path(remote.binary).read_bytes()).hexdigest() == grant["cliSha256"],
                "permission_denied", "续跑授权与 CLI 或 profile 不符")
        remote.config["project"] = uuid(grant["project"])
        state = private_path(Path(args.state_dir) / "native-state").parent
        store = Store(state, {"workspaceRef": remote.config["workspace"],
                              "projectRef": remote.config["project"], "liveScope": True}, create=True)
        return resume(remote, store, checkpoint, grant)
    config = project_config(args.config)
    if command in {"deploy", "migrate", "publish"}:
        assert_permission(command)
    if command == "diagnose":
        return {"platform": inspect_platform(config), "syntheticRegistry": synthetic_registry(config),
                "compatibility": {"synthetic": "local-test", "realMultica": "unverified"}}
    if command in {"install", "initialize", "update", "repair", "uninstall", "validate"}:
        apply = getattr(args, "apply", False)
        store = open_store(args, config, create=apply, optional=not apply)
        installed = store.read()["install"] if store else {}
        plan = make_plan(config, installed, command)
        expected = getattr(args, "approve_plan", None)
        require(not expected or apply and plan["planDigest"] == expected, "plan_changed", "预演摘要不符")
        if apply:
            return {"platform": inspect_platform(config), **apply_plan(store, config, plan)}
        if command == "validate":
            return {"healthy": all(r["action"] == "reuse" for r in plan["resources"]), "plan": plan,
                    "syntheticRegistry": synthetic_registry(config)}
        return {"dryRun": True, "plan": plan, "platform": inspect_platform(config)}

    if command == "plan":
        return plan_requirement(read_requirement(args.requirement))
    store = open_store(args, config)
    coord = Coordinator(store, config)
    if command in {"submit", "run", "observe", "synthetic-worker"}:
        installed = make_plan(config, store.read()["install"], "validate")
        require(all(item["action"] == "reuse" for item in installed["resources"]),
                "install_incomplete", "请先完成合成安装与健康检查")
    if command in {"stop", "resume"}:
        active = command == "stop"
        if args.global_scope:
            store.set_global(active)
        else:
            with store.transaction() as state:
                state["stop"] = active
        return {"stopped": active, "scope": "state-root" if args.global_scope else "project"}
    if command in {"submit", "run"}:
        package = coord.submit(read_requirement(args.requirement))
        return coord.observe(package["packageId"]) if command == "run" else package
    require(args.package in store.read()["packages"], "not_found", "工作包不存在")
    if command == "synthetic-worker":
        record = coord.execute_queued(args.package, args.role)
        require(record is not None, "run_unavailable", "没有允许执行的已派发角色")
        return record
    if command == "observe":
        return coord.observe(args.package, execute=not args.external_worker, once=args.once)
    if command == "cancel":
        return coord.cancel(args.package, args.state_version)
    return store.read()["packages"][args.package]


def main():
    args = parser().parse_args()
    try:
        result = execute(args)
        phase = {"ACCEPTED": "accepted", "FAILED": "failed", "BLOCKED": "blocked",
                 "CANCELLED": "cancelled"}.get(result.get("status"), "running")
        outcome = ("submitted" if args.command == "submit" else
                   phase if args.command in {"run", "observe", "status", "cancel"} else "completed")
        if result.get("healthy") is False:
            outcome = "blocked"
        print(json.dumps({"ok": True, "operation": args.command, "outcome": outcome, "result": result}, ensure_ascii=False, indent=2))
        if (args.command in {"run", "observe"} and result.get("status") in {"FAILED", "BLOCKED", "CANCELLED"}
                or args.command in {"install", "initialize", "validate"} and result.get("healthy") is False):
            return 2
        return 0
    except EnterpriseError as error:
        message = {"code": error.code, "message": str(error)}
    except (OSError, ValueError, KeyError):
        message = {"code": "invalid_input_or_storage", "message": "输入、配置或状态无法读取"}
    outcome = {"permission_denied": "denied", "unknown_outcome": "unknown"}.get(message["code"], "blocked")
    print(json.dumps({"ok": False, "operation": args.command, "outcome": outcome, "error": message}, ensure_ascii=False), file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
