"""项目资源装配只写合成账本。"""
import json

from .contract import ROOT, digest, require
from .coordination import assert_permission

PACKAGE = ROOT / "package" / "enterprise"


def manifest():
    definition = json.loads((PACKAGE / "manifest.json").read_text())
    require(definition["scope"] == "synthetic-local", "scope_denied", "包只允许合成装配")
    return definition


def make_plan(config, ledger, operation="initialize", inventory=None):
    definition = manifest()
    owner = [config["workspaceRef"], config["projectRef"], definition["packageId"]]
    existing = inventory or {}
    resources = []
    for spec in definition["resources"]:
        key = spec["id"]
        record = ledger.get(key) or existing.get(key)
        if record and record.get("phase") == "unknown":
            action = "reconcile"
        elif record and record.get("owner") != owner:
            action = "conflict"
        elif operation == "uninstall":
            action = "remove-owned" if record else "absent"
        elif (record and record.get("version") == definition["version"]
              and record.get("manifestDigest") == digest(definition)):
            action = "reuse"
        else:
            action = "update-owned" if record else "create"
        resources.append({**spec, "action": action, "resourceId": digest([*owner, key])[:24]})
    plan = {"operation": operation, "owner": owner, "source": "package/enterprise/manifest.json",
            "version": definition["version"], "manifestDigest": digest(definition), "resources": resources}
    return {**plan, "planDigest": digest(plan)}


def apply_plan(store, config, approved, fault=None):
    assert_permission("synthetic-install")
    with store.transaction() as data:
        current = make_plan(config, data["install"], approved["operation"])
        require(current == approved, "plan_changed", "资源差异计划已变化，重新预演")
        require(not any(r["action"] in {"conflict", "reconcile"} for r in current["resources"]),
                "install_conflict", "资源归属或结果未知，须先对账")
        require(current["operation"] in {"install", "initialize"}, "scope_denied", "本阶段只应用合成安装")
    for resource in current["resources"]:
        if resource["action"] not in {"create", "update-owned"}:
            continue
        with store.transaction() as data:
            old = data["install"].get(resource["id"])
            if (old and old.get("owner") == current["owner"] and old.get("version") == current["version"]
                    and old.get("manifestDigest") == current["manifestDigest"]):
                require(old.get("phase") == "confirmed", "install_conflict", "装配状态未知")
                continue
            require(not old or old.get("owner") == current["owner"], "install_conflict", "归属已变化")
            data["install"][resource["id"]] = {
                "owner": current["owner"], "resourceId": resource["resourceId"],
                "version": current["version"], "phase": "unknown" if fault == resource["id"] else "confirmed",
                "manifestDigest": current["manifestDigest"],
            }
        if fault == resource["id"]:
            break
    after = store.read()["install"]
    return {"plan": current, "readback": after,
            "healthy": all(after.get(r["id"], {}).get("phase") == "confirmed" for r in current["resources"])}
