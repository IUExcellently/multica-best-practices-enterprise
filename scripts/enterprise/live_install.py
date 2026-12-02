"""真实装配计划和所有权回读。正式环境无隐式确认或覆盖。"""
import hashlib
import zipfile
from pathlib import Path

from .contract import ROOT, digest, require
from .live_binding import approved_binding, assembly_mode, binding_report, role_name
from .live_policy import uuid
from .live_runtime import configured_model, instructions, matches_instructions, native_binding
from .transport import choose_unique, object_rows, write_once

SKILL = "multica-enterprise"
ROLES = ("leader", "developer", "reviewer")


def selectors(config):
    prefix = config["prefix"]
    return [("skill", SKILL, None), *[("agent", role_name(r), r) for r in ROLES],
            ("squad", prefix + "-squad", None)]


def own_record(store, key):
    return store.read().get("liveInstall", {}).get(key) if store else None


def installation_plan(transport, config, store=None, unbound_supported=False):
    transport.project()
    if "projectResource" in config:
        transport.project_context()
    inventory = {kind: transport.inventory(kind) for kind in ("skill", "agent", "squad")}
    records = store.read().get("liveInstall", {}) if store else {}
    mode = assembly_mode(config, unbound_supported)
    bindings = binding_report(transport, config, records, unbound_supported) if mode != "automatic" else None
    entries = []
    for kind, name, role in selectors(config):
        if role and bindings:
            matched = bindings["roles"][role]
            action = {"bound": "reuse", "conflict": "conflict", "not_created":
                      "create-unbound" if mode == "semi-automatic" else "manual",
                      "waiting_for_binding": "waiting", "runtime_offline": "waiting"}[matched["status"]]
            entries.append({"kind": kind, "name": name, "role": role, "action": action, "id": matched["agentId"]})
            continue
        existing = config["roles"][role].get("agentId") if role else config.get(kind + "Id")
        local = own_record(store, role or kind)
        known = existing or (local and local["id"])
        matches = [v for v in inventory[kind] if v.get("id") == known] if known else [
            v for v in inventory[kind] if v.get("name") == name]
        row = choose_unique(matches)
        pending = (store.read().get("liveActions", {}).get(action_key(config, role or kind))
                   if store else None)
        if known:
            change = "reuse" if row else "missing"
        elif pending and pending["phase"] == "sent":
            change = "reconcile"
        elif row:
            change = "conflict"
        else:
            change = "create"
        entries.append({"kind": kind, "name": name, "role": role, "action": change,
                        "id": uuid(row["id"]) if row else None})
    plan = {"configDigest": digest(config), "resources": entries, "dryRun": True,
            "requestedMode": config.get("assemblyMode", "semi-automatic"), "mode": mode,
            "binding": bindings, "stage": bindings["stage"] if bindings else "ready"}
    return {**plan, "planDigest": digest(plan)}


def action_key(config, name):
    return digest(["install", digest(config), name])


def check_archive(archive, expected):
    source = Path(archive)
    require(source.is_file() and not source.is_symlink() and source.stat().st_size <= 100000,
            "scope_denied", "仅允许完整性已验证的小型 Skill ZIP")
    require(hashlib.sha256(source.read_bytes()).hexdigest() == expected, "scope_denied", "Skill 包与授权摘要不一致")
    with zipfile.ZipFile(source) as content:
        require(content.namelist() == ["SKILL.md"] and
                content.getinfo("SKILL.md").file_size <= 32000 and
                content.read("SKILL.md") == (ROOT / "package/enterprise/SKILL.md").read_bytes(),
                "scope_denied", "Skill 不得携带未经批准的文件")


def create_args(entry, config, ids, archive):
    kind, name, role = entry["kind"], entry["name"], entry["role"]
    if kind == "skill":
        return ["skill", "import", "--file", str(archive), "--on-conflict", "fail"]
    if kind == "agent":
        spec = config["roles"][role]
        return ["agent", "create", "--name", name, "--description", "Enterprise pilot " + name,
                "--runtime-id", spec["runtimeId"], "--model", spec["model"],
                "--permission-mode", "private", "--max-concurrent-tasks", "1",
                "--instructions", instructions(role)]
    return ["squad", "create", "--name", name, "--description", "Enterprise pilot " + name,
            "--leader", ids["leader"]]


def verify_resource(row, entry, config, ids):
    kind, role = entry["kind"], entry["role"]
    if kind != "skill":
        require(row.get("workspace_id") == config["workspace"], "scope_denied", "装配回读跨工作区")
    if role:
        spec = config["roles"][role]
        require(row.get("runtime_id") == spec["runtimeId"] and row.get("permission_mode") == "private"
                and matches_instructions(row.get("instructions"), role, allow_setup=bool(spec.get("agentId")))
                and configured_model(row) == spec["model"],
                "scope_denied", "Agent 的 Runtime/模型/指令/权限与批准不符")
    if kind == "squad":
        require(row.get("leader_id") == ids["leader"], "scope_denied", "试点 Squad Leader 不匹配")
    return {"id": uuid(row.get("id")), "type": kind}


def bind_once(store, remote, config, args, lookup, label):
    if lookup():
        return
    write_once(store, action_key(config, label), {"operation": "bind", "label": label},
               lambda: remote.call(*args, write=True), lookup)


def install(transport, config, store, grant, approved_plan, archive=None, unbound_supported=False):
    plan = installation_plan(transport, config, store, unbound_supported)
    require(approved_plan and approved_plan == plan["planDigest"], "plan_changed", "先重新预演并批准当前计划摘要")
    require(not any(r["action"] in {"conflict", "missing"} for r in plan["resources"]),
            "install_conflict", "有外部同名对象或已授权资源缺失")
    requested_config = config
    installation = grant.get("capabilities", {}).get("installation", {})
    if plan["stage"] == "waiting_for_user":
        with store.transaction() as data:
            data["liveInitProgress"] = {"stage": "waiting_for_user", "mode": plan["mode"], "planDigest": approved_plan}
        if plan["mode"] == "semi-automatic":
            evidence = grant.get("capabilities", {}).get("agent.create-unbound", {})
            require(evidence.get("state") == "verified" and evidence.get("evidenceRef"),
                    "capability_unverified", "未取得当前作用域可创建未绑定 Agent 的实测")
            for entry in plan["resources"]:
                if entry["action"] != "create-unbound":
                    continue
                role, name = entry["role"], entry["name"]
                def lookup():
                    matches = [r for r in transport.inventory("agent") if r.get("name") == name
                               and r.get("workspace_id") == config["workspace"]
                               and (r.get("instructions") or "").strip() == instructions(role)
                               and not r.get("runtime_id") and not r.get("model")
                               and r.get("permission_mode") == "private"]
                    row = choose_unique(matches)
                    return {"id": uuid(row["id"]), "type": "agent"} if row else None
                result = write_once(store, action_key(config, "unbound-" + role),
                                    {"operation": "agent", "role": role, "unbound": True},
                                    lambda: transport.call("agent", "create", "--name", name,
                                                           "--permission-mode", "private",
                                                           "--instructions", instructions(role), write=True),
                                    lookup, limit=grant["limits"]["agents"])
                with store.transaction() as data:
                    data.setdefault("liveInstall", {})[role] = {**result, "ownership": "managed"}
        binding = binding_report(transport, config, store.read().get("liveInstall", {}), unbound_supported)
        return {"stage": "waiting_for_user", "healthy": False, "mode": plan["mode"], "binding": binding}

    require(installation.get("state") in {"verified", "canary_authorized"} and installation.get("evidenceRef"),
            "capability_unverified", "真实装配接口需先有目标试点行为证据")
    skill_plan = next(entry for entry in plan["resources"] if entry["kind"] == "skill")
    if skill_plan["action"] != "reuse":
        require(archive, "invalid_config", "首次导入要求显式指定获准 Skill ZIP")
        check_archive(archive, grant.get("skillArchiveSha256"))
    elif "projectResource" in config:
        row = transport.call("skill", "get", uuid(skill_plan["id"]), "--with-content")
        expected = grant.get("verifiedSkillContentSha256")
        content = row.get("content") if isinstance(row, dict) else None
        require(isinstance(content, str) and row.get("id") == skill_plan["id"]
                and row.get("workspace_id") == config["workspace"]
                and hashlib.sha256(content.strip().encode()).hexdigest() == expected,
                "permission_denied", "现有 Skill 内容未匹配独立批准摘要")
    if plan["binding"]:
        roles = {role: approved_binding(grant, role, row) for role, row in plan["binding"]["roles"].items()}
        config = {**config, "roles": roles}
    else:
        require(grant.get("bindingMode") == "automatic", "permission_denied", "Automatic 需要单独明确授权")
        for role, spec in config["roles"].items():
            approved_binding(grant, role, spec)
            authorization = grant["roleAuthorizations"][role]
            require(all(spec.get(k) == authorization.get(k) for k in ("accountRef", "daemonRef", "provider")),
                    "permission_denied", "自动配置与用户授权不符")
    for role in ROLES:
        native_binding(transport, config["roles"][role])
    ids = {}
    for entry in plan["resources"]:
        kind, role = entry["kind"], entry["role"]
        logical = role or kind

        def lookup():
            rows = transport.inventory(kind)
            row = choose_unique([r for r in rows if
                                 (r.get("id") == entry["id"] if entry["id"] else r.get("name") == entry["name"])])
            return verify_resource(row, entry, config, ids) if row else None

        if entry["action"] == "reuse":
            record = lookup()
            if kind == "skill":
                require(entry["id"] == grant.get("verifiedSkillId") or own_record(store, logical),
                        "permission_denied", "复用 Skill 需已审计的内容及版本证明")
            require(record, "state_conflict", "计划资源已消失")
        else:
            args = create_args(entry, config, ids, archive)
            record = write_once(
                store, action_key(requested_config, logical), {"operation": kind, "name": entry["name"], "role": role},
                lambda: transport.call(*args, write=True), lookup,
                limit=grant["limits"][{"agent": "agents", "skill": "skills", "squad": "squads"}[kind]])
        ids[logical] = record["id"]
        with store.transaction() as data:
            data.setdefault("liveInstall", {})[logical] = {**record, "configDigest": digest(requested_config),
                "ownership": "approved-reuse" if entry["action"] == "reuse" and not own_record(store, logical)
                else (own_record(store, logical) or {}).get("ownership", "managed")}

    for role in ROLES:
        def skill_bound(role=role):
            rows = object_rows(transport.call("agent", "skills", "list", ids[role]))
            return {"id": ids["skill"]} if any(r.get("id") == ids["skill"] for r in rows) else None
        bind_once(store, transport, config, ["agent", "skills", "add", ids[role],
                  "--skill-ids", ids["skill"]], skill_bound, "skill-" + role)
    for role in ("developer", "reviewer"):
        def member_bound(role=role):
            rows = object_rows(transport.call("squad", "member", "list", ids["squad"]))
            return {"id": ids[role]} if any(r.get("member_id") == ids[role] and
                                            r.get("member_type") == "agent" for r in rows) else None
        bind_once(store, transport, config, ["squad", "member", "add", ids["squad"],
                  "--member-id", ids[role], "--type", "agent", "--role", role], member_bound, "squad-" + role)
    require(len({ids[r] for r in ROLES}) == len(ROLES), "scope_denied", "角色必须绑定独立 Agent")
    with store.transaction() as data:
        data["liveInstallHealthy"] = digest(requested_config)
        data["liveBindings"] = {role: {k: config["roles"][role][k] for k in ("runtimeId", "runtime", "model")}
                                for role in ROLES}
        data["liveInitProgress"] = {"stage": "installed", "mode": plan["mode"], "planDigest": approved_plan}
    return {"stage": "installed", "healthy": True, "resources": {k: digest(v)[:12] for k, v in ids.items()}}
