"""Company Starter 原生初始化入口。发现、预演和应用分别执行。"""
import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

from .assembly_inventory import private_path, read_private, read_workspace, select_workspace, write_private
from .contract import EnterpriseError, require
from .storage import Store


def parser():
    root = argparse.ArgumentParser(description="Multica Enterprise V2 统一初始化")
    cmds = root.add_subparsers(dest="command", required=True)
    discover = cmds.add_parser("discover", help="只读回读当前工作区")
    discover.add_argument("--profile")
    discover.add_argument("--workspace")
    discover.add_argument("--project")
    discover.add_argument("--cli")
    discover.add_argument("--snapshot", required=True)
    preview = cmds.add_parser("preview", help="从公司快照生成装配差异")
    preview.add_argument("--snapshot", required=True)
    preview.add_argument("--company-repo", required=True)
    preview.add_argument("--company-revision")
    scope = preview.add_mutually_exclusive_group()
    scope.add_argument("--starter", default="software-development")
    scope.add_argument("--resource-pool", action="store_true")
    preview.add_argument("--language", choices=("zh_CN", "en_US"), default="zh_CN")
    preview.add_argument("--role", action="append", default=[])
    preview.add_argument("--mapping")
    preview.add_argument("--operation", choices=("install", "upgrade", "repair"), default="upgrade")
    preview.add_argument("--plan", required=True)
    catalog = cmds.add_parser("catalog", help="盘点公司 Agent、Skill、支持文件和 Starter")
    catalog.add_argument("--company-repo", required=True)
    catalog.add_argument("--company-revision")
    catalog.add_argument("--language", choices=("zh_CN", "en_US"), default="zh_CN")
    catalog.add_argument("--output", required=True)
    materials = cmds.add_parser("materials", help="导出待用户创建的私有角色 Prompt")
    materials.add_argument("--plan", required=True)
    materials.add_argument("--directory", required=True)
    health = cmds.add_parser("health", help="核对配置回读和初始化状态")
    health.add_argument("--snapshot", required=True)
    health.add_argument("--plan", required=True)
    dispatch = cmds.add_parser("dispatch", help="从最新回读匹配 Native 阶段的专业角色")
    dispatch.add_argument("--snapshot", required=True)
    dispatch.add_argument("--plan", required=True)
    dispatch.add_argument("--facts", required=True)
    dispatch.add_argument("--squad")
    figma = cmds.add_parser("figma", help="预演实际前端 Run 的可选 Figma 专业能力")
    figma.add_argument("--snapshot", required=True)
    figma.add_argument("--agent", required=True)
    figma.add_argument("--evidence")
    figma.add_argument("--design")
    figma.add_argument("--skill-source")
    figma.add_argument("--approval")
    figma.add_argument("--runtime-directory", type=Path, default=Path.cwd())
    feishu = cmds.add_parser("feishu", help="只读核对可选飞书装配与通知助手")
    feishu.add_argument("--snapshot", required=True)
    feishu.add_argument("--agent")
    feishu.add_argument("--plan")
    apply = cmds.add_parser("apply", help="逐项应用明确批准的计划")
    apply.add_argument("--plan", required=True)
    apply.add_argument("--approval", required=True)
    apply.add_argument("--state-dir", required=True)
    apply.add_argument("--cli")
    for name in ("rollback-plan", "uninstall-plan"):
        reverse = cmds.add_parser(name, help="仅根据实际装配记录生成反向计划")
        reverse.add_argument("--plan", required=True)
        reverse.add_argument("--state-dir", required=True)
        reverse.add_argument("--output", required=True)
    return root


def open_store(state_dir, plan, create=False):
    directory = private_path(Path(state_dir) / "state-boundary").parent
    # 同一工作区内的小队与 Agent 可跨 Project 复用，装配写入共用锁。
    scope = {"workspaceRef": plan["scope"]["workspace"], "projectRef": "initializer-workspace", "liveScope": True}
    return Store(directory, scope, create=create)


def write_materials(plan, directory):
    from .assembly_apply import validate_plan
    from .company_assembly import SLUG

    validate_plan(plan)
    output = {}
    for role, spec in plan["manualAgents"].items():
        require(SLUG.fullmatch(role), "invalid_config", "角色文件名无效")
        target = private_path(Path(directory) / (role + ".md"))
        with os.fdopen(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600),
                       "w", encoding="utf-8") as file:
            file.write(f"# {spec['displayName']}\n\n来源：{spec['source']}\n\n")
            if spec.get("description"):
                file.write(f"{spec['description']}\n\n")
            if "starters" in spec:
                file.write("所属 Starter：" + ("、".join(spec["starters"]) or "按需资源池") + "\n\n")
            file.write("在获准 Workspace 创建 Agent，粘贴完整 Instructions。用户手动选择 Runtime、模型、账户及 "
                       "Daemon，并按职责和项目授权核对工具。保存实际 Agent ID 后重新回读、预演并装配 Skill。\n\n")
            file.write("所需 Skill：" + "、".join(spec["skills"] + spec["addons"]) + "\n\n")
            if optional := spec.get("optionalSkills"):
                file.write("专项可选 Skill：" + "、".join(optional) + "\n\n")
            if keys := spec.get("environmentKeys"):
                file.write("原指令引用的环境变量或标识：" + "、".join(keys) + "\n\n")
            file.write("## 完整 Instructions\n\n")
            file.write(spec["instructions"] + "\n")
        output[role] = str(target)
    return {"manualAgents": output}


def execute(args):
    if args.command == "feishu":
        from .feishu.provision import setup_report

        result = setup_report(read_private(args.snapshot), args.agent)
        if args.plan:
            result["planPath"] = str(write_private(args.plan, result["plan"]))
        return result
    if args.command == "catalog":
        from .company_assembly import preview

        result = preview(args.company_repo, None, args.language, revision=args.company_revision)
        output = write_private(args.output, result)
        return {"catalog": str(output), "companyRevision": result["companyRevision"],
                "roles": len(result["roles"]), "skills": sum(row["origin"] == "company-local" for row in result["skills"]),
                "starters": len(result["starterCatalog"])}
    if args.command == "discover":
        remote = select_workspace(args.cli, args.profile, args.workspace)
        snapshot = read_workspace(remote, args.project)
        output = write_private(args.snapshot, snapshot)
        return {"snapshot": str(output), "scope": snapshot["scope"],
                "counts": {k: len(snapshot[k]) for k in ("projects", "agents", "skills", "squads", "runtimes", "issues")}}
    if args.command == "figma":
        from .figma_runtime import apply_setup, host_fingerprint, setup_plan
        from .figma_workflow import design_task

        snapshot = read_private(args.snapshot)
        evidence = read_private(args.evidence) if args.evidence else None
        design = design_task(read_private(args.design), frontend=True) if args.design else None
        require(not design or design["state"] == "selected", "invalid_input", "先确认完整 Figma 文件和节点引用")
        plan = setup_plan(snapshot, args.agent, evidence, args.skill_source, design)
        if args.approval:
            plan["execution"] = apply_setup(plan, evidence or {}, args.skill_source, read_private(args.approval),
                                            args.runtime_directory.resolve())
        plan["currentHostFingerprint"] = host_fingerprint(plan["runtime"], args.runtime_directory)
        return plan
    if args.command != "preview":
        from .assembly_apply import execute_plan, rollback_plan, validate_plan
        from .assembly_lifecycle import dispatch_report, health_report

        plan = read_private(args.plan)
        validate_plan(plan)
        if args.command == "materials":
            return write_materials(plan, args.directory)
        if args.command == "health":
            return health_report(read_private(args.snapshot), plan)
        if args.command == "dispatch":
            from .native import workflow_plan

            return dispatch_report(read_private(args.snapshot), plan, workflow_plan(read_private(args.facts)), args.squad)
        if args.command == "apply":
            scope = plan["scope"]
            remote = select_workspace(args.cli, scope["profile"], scope["workspace"])
            from .assembly_apply import approved_actions
            def loader():
                return read_private(args.approval)

            approved_actions(plan, loader(), hashlib.sha256(Path(remote.binary).read_bytes()).hexdigest())
            return execute_plan(remote, open_store(args.state_dir, plan, create=True), plan, loader)
        result = rollback_plan(plan, open_store(args.state_dir, plan), args.command.removesuffix("-plan"))
        output = write_private(args.output, result)
        return {"plan": str(output), "planDigest": result["planDigest"], "actions": len(result["actions"])}
    from .assembly_lifecycle import build_plan, plan_summary

    snapshot = read_private(args.snapshot)
    mapping = read_private(args.mapping) if args.mapping else {}
    starter = None if args.resource_pool else args.starter
    plan = build_plan(snapshot, args.company_repo, starter, args.language, args.role,
                      args.company_revision, mapping, args.operation)
    output = write_private(args.plan, plan)
    return {"plan": str(output), **plan_summary(plan)}


def main():
    args = parser().parse_args()
    try:
        result = execute(args)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except EnterpriseError as error:
        message = {"code": error.code, "message": str(error)}
    except (OSError, ValueError, TypeError, KeyError, IndexError, subprocess.TimeoutExpired):
        message = {"code": "invalid_input_or_io", "message": "无法读取平台快照、公司资产或私有装配文件"}
    print(json.dumps({"ok": False, **message}, ensure_ascii=False), file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
