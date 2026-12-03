"""经逐项授权的原生装配写入与反向计划。"""
import hashlib
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from .assembly_inventory import read_workspace
from .assembly_lifecycle import (VERSION, agent_guard, busy, fingerprint, indexed, member_role_matches,
                                operation, runtime_online, skill_users)
from .contract import digest, require, safe_path
from .live_policy import uuid
from .storage import lock
from .transport import choose_unique, write_once

KINDS = {"agent-instructions", "skill-import", "skill-content", "skill-binding",
         "squad-create", "squad-instructions", "squad-member", "skill-remove-owned", "squad-archive-owned"}
CREATES = {"skill-import": "skill", "squad-create": "squad"}


def action_key(plan, action):
    return digest([plan["scope"], plan["planDigest"], action["actionId"]])


def validate_plan(plan):
    require(plan.get("version") in {"2.1.0-rc.1", "2.1.0-rc.2", VERSION}
            and plan.get("planDigest") == digest({k: v for k, v in plan.items() if k != "planDigest"}),
            "plan_changed", "计划内容与摘要不一致")
    actions = plan["actions"]
    require(len({row["actionId"] for row in actions}) == len(actions)
            and all(row["kind"] in KINDS
                    and row["actionId"] == digest({k: v for k, v in row.items() if k != "actionId"}) for row in actions),
            "plan_changed", "操作类型或动作摘要不一致")


def approved_actions(plan, grant, binary_digest):
    validate_plan(plan)
    expiry = datetime.fromisoformat(grant["expiresAt"].replace("Z", "+00:00"))
    require(expiry.tzinfo is not None and expiry > datetime.now(timezone.utc),
            "permission_denied", "迁移授权已过期")
    require(grant.get("scope") == plan["scope"] and grant.get("planDigest") == plan["planDigest"]
            and grant.get("cliSha256") == plan["cliSha256"] == binary_digest,
            "permission_denied", "迁移授权与工作区、计划或 CLI 摘要不匹配")
    approved = grant.get("actionIds")
    require(isinstance(approved, list) and approved and len(set(approved)) == len(approved)
            and set(approved) <= {row["actionId"] for row in plan["actions"]},
            "permission_denied", "请逐项指定已批准动作")
    actions = [row for row in plan["actions"] if row["actionId"] in approved]
    # 指令及公司 Skill 流向真实 Workspace 前还要明确确认私有资产范围。
    private = any(row["kind"].endswith("instructions") or row["guard"].get("origin") == "company-local"
                  or row["guard"].get("privateContent") is True
                  for row in actions)
    require(not private or grant.get("privateAssetsApproved") is True,
            "permission_denied", "授权未覆盖向目标 Workspace 装配公司私有内容")
    return actions


def check_agent(snapshot, rid, guard):
    agent = snapshot["agents"].get(rid)
    require(agent and not agent.get("archived_at") and not busy(snapshot, rid)
            and agent_guard(agent) == guard["agent"], "plan_changed", "Agent 归属、绑定或运行状态已变化")
    if guard.get("runtimeOnline") and not guard.get("originKey"):
        require(runtime_online(snapshot, agent), "plan_changed", "Agent Runtime 不再在线")
    shared = any(member["member_id"] == rid for sid, squad in snapshot["squads"].items()
                 if sid != guard.get("allowedSquad") and not squad.get("archived_at") for member in squad["members"])
    require(not shared, "plan_changed", "Agent 当前由其他小队共享")
    return agent


def current_state(snapshot, action):
    kind, rid, guard = action["kind"], action["target"], action["guard"]
    if kind in {"agent-instructions", "skill-binding"}:
        agent = check_agent(snapshot, rid, guard)
        require(kind != "agent-instructions" or isinstance(guard.get("requiredSkills"), dict),
                "plan_changed", "Agent 指令更新缺少所需 Skill 的预演记录")
        required = guard.get("requiredSkills", {})
        incoming = guard.get("skillDigests", {})
        require(all(key in snapshot["skills"] and fingerprint("skill", snapshot["skills"][key]) == expected
                    for key, expected in {**required, **incoming}.items())
                and all(agent["bindings"].get(key) is True for key in required),
                "plan_changed", "必需 Skill 内容或挂载发生变化")
        if kind == "agent-instructions":
            return agent["instructions"], {"resourceId": rid}
        require(all(x is True for x in agent["bindings"].values())
                and all(i in snapshot["skills"] for i in action["after"]),
                "plan_changed", "Skill 关联发生变化或含停用项")
        return sorted(agent["bindings"]), {"resourceId": rid}
    if kind == "skill-import":
        row = choose_unique(indexed(snapshot["skills"], rid))
        if not row:
            return None, {}
        return {"content": row["content"], "files": row["files"]}, {"resourceId": row["id"], "revision": row["revision"]}
    if kind in {"skill-content", "skill-remove-owned"}:
        row = snapshot["skills"].get(rid)
        if kind == "skill-remove-owned" and not row:
            return None, {}
        require(row and not skill_users(snapshot, rid), "plan_changed", "Skill 当前有用户或未能完整回读")
        if kind == "skill-content":
            require(digest(row["files"]) == guard["filesDigest"], "plan_changed", "Skill 支持文件已经变化")
            return row["content"], {"resourceId": rid, "revision": row["revision"]}
        return fingerprint("skill", row), {"resourceId": rid, "revision": row["revision"]}
    if kind == "squad-create":
        leader = snapshot["agents"].get(action["after"])
        require(leader and leader["runtime_bound"] and not busy(snapshot, leader["id"]),
                "plan_changed", "新小队 Leader 当前不可用")
        row = choose_unique([row for row in indexed(snapshot["squads"], rid) if not row["archived_at"]])
        return (row["leader_id"], {"resourceId": row["id"]}) if row else (None, {})
    return current_squad(snapshot, action)


def current_squad(snapshot, action):
    kind, rid, guard = action["kind"], action["target"], action["guard"]
    squad = snapshot["squads"].get(rid)
    if kind == "squad-archive-owned" and (not squad or squad.get("archived_at")):
        return None, {}
    require(squad and not squad.get("archived_at") and not busy(snapshot, rid)
            and not busy(snapshot, squad["leader_id"]), "plan_changed", "小队或 Leader 有活动任务或当前不可用")
    members = {x["member_id"]: x["role"] for x in squad["members"] if x["member_type"] == "agent"}
    if kind == "squad-instructions":
        require(squad["leader_id"] == guard["leader"] and squad["handoff_mode"] == guard["handoff"]
                and members == guard["members"], "plan_changed", "小队配置或成员已经变化")
        return squad["instructions"], {"resourceId": rid}
    if kind == "squad-archive-owned":
        require(not any(row.get("assignee_id") == rid for row in snapshot["issues"].values())
                and set(members) <= {squad["leader_id"]} and not any(m["member_type"] != "agent" for m in squad["members"])
                and not (squad["instructions"] or "").strip(), "plan_changed", "小队已有配置、其他成员或任务，保留")
        return squad["leader_id"], {"resourceId": rid}
    actor = guard["agent"]
    agent = snapshot["agents"].get(actor)
    require(squad["leader_id"] == guard["leader"] and agent and agent["runtime_bound"]
            and not busy(snapshot, actor), "plan_changed", "小队 Leader 或新增成员绑定与状态变化")
    if guard.get("runtimeOnline") and not guard.get("originKey"):
        require(runtime_online(snapshot, agent), "plan_changed", "新增 Squad 成员 Runtime 不再在线")
    new_role = action["after"] or action["before"]
    require(not guard.get("exclusiveRole", True) or all(key == actor or not member_role_matches(
        value, guard.get("roleAlias", new_role), new_role) for key, value in members.items()),
            "plan_changed", "小队已有该角色")
    return members.get(actor), {"resourceId": rid}


def same_value(action, a, b):
    if isinstance(a, str) and isinstance(b, str):
        if action["kind"] == "squad-member":
            return member_role_matches(a, action["guard"].get("roleAlias", b), b)
        return a.strip() == b.strip()
    if action["kind"] == "skill-import" and isinstance(a, dict) and isinstance(b, dict):
        return fingerprint("skill", a) == fingerprint("skill", b)
    return a == b


def import_skill(remote, action):
    bundle = action["after"]
    with tempfile.TemporaryDirectory(prefix="multica-private-skill-") as folder:
        archive = Path(folder) / "skill.zip"
        with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_DEFLATED) as output:
            output.writestr("SKILL.md", bundle["content"])
            for name, text in bundle["files"].items():
                safe_path(name)
                require(name.casefold() != "skill.md", "invalid_source", "Skill 支持文件与主文件同名")
                output.writestr(name, text)
        return remote.call("skill", "import", "--file", str(archive), "--on-conflict", "fail", write=True)


def send_action(remote, action):
    kind, rid, after, guard = (action[k] for k in ("kind", "target", "after", "guard"))
    if kind == "skill-import":
        return import_skill(remote, action)
    if kind == "skill-content":
        return remote.call("skill", "update", rid, "--base-revision", str(guard["revision"]),
                           "--content-stdin", stdin=after, write=True)
    if kind == "agent-instructions":
        return remote.call("agent", "update", rid, "--instructions", after, write=True)
    if kind == "skill-binding":
        additions = sorted(set(after) - set(action["before"]))
        command = ("add", additions) if additions else ("set", after)
        args = ("--skill-ids", ",".join(command[1])) if command[1] else ()
        return remote.call("agent", "skills", command[0], rid, *args, write=True)
    if kind == "squad-create":
        return remote.call("squad", "create", "--name", rid, "--leader", after, write=True)
    if kind == "squad-instructions":
        return remote.call("squad", "update", rid, "--instructions", after, write=True)
    if kind == "squad-member":
        role = ("--role", after) if after is not None else ()
        return remote.call("squad", "member", "add" if role else "remove", rid,
                           "--member-id", guard["agent"], "--type", "agent", *role, write=True)
    if kind == "skill-remove-owned":
        return remote.call("skill", "delete", rid, "--yes", write=True, json_output=False)
    return remote.call("squad", "delete", rid, write=True)


def created_id(response, kind):
    require(isinstance(response, dict), "unknown_outcome", "平台创建回执格式不可用")
    nested = response.get(kind)
    found = {item for item in (response.get("id"), response.get(kind + "_id"),
                               nested.get("id") if isinstance(nested, dict) else None) if isinstance(item, str)}
    require(len(found) == 1, "unknown_outcome", "缺少可验证的原生创建身份")
    return uuid(found.pop())


def execute_plan(remote, store, plan, load_grant, read=read_workspace):
    binary = hashlib.sha256(Path(remote.binary).read_bytes()).hexdigest()
    grant = load_grant()
    actions = approved_actions(plan, grant, binary)
    scope = plan["scope"]
    require(remote.config["workspace"] == scope["workspace"] and remote.config["profile"] == scope["profile"],
            "scope_denied", "平台连接与批准作用域不一致")
    completed = []
    with lock(store.path / ".initializer-apply.lock", blocking=False):
        for action in actions:
            key = action_key(plan, action)
            entries = store.read().get("liveActions", {})
            if action["guard"].get("originKey"):
                original = entries.get(action["guard"]["originKey"], {})
                require(original.get("phase") == "confirmed"
                        and original["receipt"].get("resourceId") == action["target"],
                        "scope_denied", "回滚动作缺少对应装配记录")

            def observe():
                snapshot = read(remote, scope["project"], platform=False)
                require(snapshot["scope"] == scope and snapshot["allIssueRunsRead"],
                        "scope_denied", "装配前后任务或作用域回读不完整")
                return current_state(snapshot, action)

            def lookup():
                value, receipt = observe()
                if same_value(action, value, action["after"]):
                    if action["kind"] in CREATES:
                        created = store.read().get("initializerCreated", {}).get(key)
                        require(created and created == receipt["resourceId"], "unknown_outcome",
                                "发现同名同内容资源，但缺少本次创建身份凭证")
                    if action["kind"] == "skill-content":
                        require(receipt["revision"] == action["guard"]["revision"] + 1,
                                "plan_changed", "Skill 保存版本与预期不一致")
                    return {"outcome": "confirmed", **receipt}
                return None

            def send():
                value, receipt = observe()
                check_before(value, receipt)
                require(load_grant() == grant, "permission_denied", "操作期间迁移授权发生变化")
                approved_actions(plan, grant, binary)
                result = send_action(remote, action)
                if action["kind"] in CREATES:
                    expected = created_id(result, CREATES[action["kind"]])
                    with store.transaction() as data:
                        data.setdefault("initializerCreated", {})[key] = expected

            def check_before(value, receipt):
                require(same_value(action, value, action["before"]), "plan_changed", "实际资产与预演值不一致")
                if action["kind"] in {"skill-content", "skill-remove-owned"}:
                    require(receipt["revision"] == action["guard"]["revision"], "plan_changed", "Skill 版本已变化")

            phase = entries.get(key, {}).get("phase")
            if phase == "confirmed":
                require(lookup() is not None, "plan_changed", "已确认动作后发生了其他变更")
            elif phase != "sent":
                check_before(*observe())
            request = {"operation": action["kind"], "actionId": action["actionId"], "planDigest": plan["planDigest"]}
            receipt = write_once(store, key, request, send, lookup)
            completed.append({"actionId": action["actionId"], **receipt})
    return {"planDigest": plan["planDigest"], "scope": scope, "verifiedChanges": completed,
            "configurationReadback": "confirmed", "runtimeValidation": "not-run"}


def rollback_plan(plan, store, mode="rollback"):
    validate_plan(plan)
    require(mode in {"rollback", "uninstall"} and plan["operation"] in {"install", "upgrade", "repair"},
            "invalid_config", "请选择原始安装、升级或修复记录")
    actions = []
    entries = store.read().get("liveActions", {})
    for source in reversed(plan["actions"]):
        key = action_key(plan, source)
        entry = entries.get(key, {})
        require(entry.get("phase") != "sent", "unknown_outcome", "存在未回读写入，请先恢复原装配对账")
        if entry.get("phase") != "confirmed":
            continue
        receipt = entry["receipt"]
        kind = source["kind"]
        guard = {**source["guard"], "originKey": key}
        before, after = source["after"], source["before"]
        if kind == "skill-import":
            kind, before, after = "skill-remove-owned", fingerprint("skill", before), None
            guard["revision"] = receipt["revision"]
        elif kind == "squad-create":
            kind = "squad-archive-owned"
        elif kind == "skill-content":
            guard["revision"] = receipt["revision"]
        row = operation(kind, receipt["resourceId"], before, after, **guard)
        actions.append({**row, "actionId": digest(row)})
    content = {key: plan[key] for key in ("version", "scope", "starter", "cliSha256")}
    content.update(operation=mode, actions=actions, originPlanDigest=plan["planDigest"])
    return {**content, "planDigest": digest(content)}
