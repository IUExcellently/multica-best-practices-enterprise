"""用户掌握 Runtime 与模型选择，装配只消费明确的绑定。"""
from .contract import require
from .live_policy import RUNTIMES, uuid
from .live_runtime import configured_model, matches_instructions, runtime_family
from .transport import choose_unique

MODES = {"manual", "semi-automatic", "automatic"}
ROLES = ("leader", "developer", "reviewer")


def assembly_mode(config, unbound_supported=False):
    requested = config.get("assemblyMode", "semi-automatic")
    require(requested in MODES, "invalid_config", "未知装配模式")
    return "manual" if requested == "semi-automatic" and not unbound_supported else requested


def role_name(role):
    return "Enterprise " + role.capitalize()


def binding_report(transport, config, records, unbound_supported=False):
    mode = assembly_mode(config, unbound_supported)
    agents = transport.inventory("agent")
    runtimes = {item["id"]: item for item in transport.inventory("runtime") if item.get("id")}
    rows = {}
    for role in ROLES:
        spec = config["roles"][role]
        pinned = spec.get("agentId") or records.get(role, {}).get("id")
        matches = [item for item in agents if item.get("workspace_id") == config["workspace"]
                   and (item.get("id") == pinned if pinned else
                        matches_instructions(item.get("instructions"), role))]
        row = choose_unique(matches)
        if row and pinned:
            row = transport.call("agent", "get", uuid(pinned))
            require(row.get("id") == pinned and row.get("workspace_id") == config["workspace"],
                    "scope_denied", "指定 Agent 与当前工作区不符")
        runtime = runtimes.get(row.get("runtime_id"), {}) if row else {}
        kind = runtime_family(runtime)
        model = configured_model(row) if row else None
        status = "not_created"
        if row:
            status = "waiting_for_binding"
            if not matches_instructions(row.get("instructions"), role, allow_setup=bool(pinned)) or row.get("permission_mode") != "private":
                status = "conflict"
            elif row.get("runtime_id") and model and kind in RUNTIMES:
                status = "bound" if runtime.get("status") == "online" else "runtime_offline"
        elif pinned or any(item.get("name") == role_name(role) for item in agents):
            status = "conflict"
        rows[role] = {"name": role_name(role), "status": status,
                      "agentId": uuid(row["id"]) if row else None,
                      "runtimeId": row.get("runtime_id") or None if row else None,
                      "runtime": kind, "model": model, "daemonId": runtime.get("daemon_id")}
    return {"requestedMode": config.get("assemblyMode", "semi-automatic"), "mode": mode, "roles": rows,
            "stage": "bindings_found" if all(row["status"] == "bound" for row in rows.values())
            else "waiting_for_user"}


def approved_binding(grant, role, observed):
    config = grant.get("roleAuthorizations", {}).get(role, {})
    keys = ("runtimeId", "runtime", "model")
    require(all(config.get(k) and config[k] == observed.get(k) for k in keys)
            and all(config.get(k) for k in ("accountRef", "daemonRef", "provider")),
            "permission_denied", f"{role} 的 Runtime/模型或账户和环境未获明确授权")
    if observed.get("agentId"):
        require(config.get("agentId") == observed["agentId"], "permission_denied",
                f"{role} 的具体 Agent 尚未获准")
    binding = {k: observed[k] for k in keys}
    if observed.get("agentId"):
        binding["agentId"] = observed["agentId"]
    return binding
