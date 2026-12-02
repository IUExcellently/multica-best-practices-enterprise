"""把已核验的 Native 恢复决策提交到原子任务，并保留防重回读。"""
from datetime import datetime, timezone

from .contract import digest, require
from .live_intake import is_native_requirement
from .live_policy import uuid
from .native import classify_run, reconcile_step
from .transport import PENDING, choose_unique, write_once


def resume(remote, store, checkpoint, grant):
    decision = reconcile_step(checkpoint)
    require(decision["action"] == "retry-same-child", "state_conflict", "当前阶段不允许原生续跑")
    workspace, project = remote.config["workspace"], remote.config["project"]
    expiry = datetime.fromisoformat(grant["expiresAt"].replace("Z", "+00:00"))
    require(grant.get("workspace") == workspace and grant.get("project") == project
            and grant.get("actionKey") == decision["actionKey"] and grant.get("nativeBehaviorRef")
            and grant.get("checkpointDigest") == digest(checkpoint)
            and grant.get("managedOwnershipChecked") is True
            and expiry.tzinfo is not None and expiry > datetime.now(timezone.utc),
            "permission_denied", "原生恢复授权与目标阶段或作用域不符")
    parent, child, failed = (uuid(grant[key]) for key in ("parent", "child", "sourceRun"))
    actor = uuid(grant["agent"])
    known = {uuid(x) for x in grant["knownRuns"]}
    require(failed in known, "state_conflict", "待恢复 Run 不在批准的完整回读中")
    work = choose_unique([row for row in checkpoint["children"] if row.get("actionKey") == decision["actionKey"]])
    require(work and work.get("childId") == child and work.get("actorId") == actor
            and (work.get("previousRun") or {}).get("id") == failed
            and work.get("recoveryCheckpoint", {}).get("effectsKnown") is True
            and work["recoveryCheckpoint"].get("safeResume") is True,
            "scope_denied", "续跑缺少同一子任务、旧 Run 或已核验工作树")
    require(all(package.get("issue") != parent for package in store.read().get("livePackages", {}).values()),
            "scope_denied", "父任务已保留 Managed 权威")

    def read_runs():
        origin, issue = remote.issue(parent), remote.issue(child)
        native = is_native_requirement(origin.get("description")) or grant.get("nativeOnlyProject") is True
        require(not origin.get("parent_issue_id") and native
                and origin.get("identifier") in (None, checkpoint["facts"]["issueRef"])
                and (origin.get("metadata") or {}).get("enterpriseWorkflow") != "managed"
                and issue.get("parent_issue_id") == parent and issue.get("assignee_id") == actor
                and (issue.get("metadata") or {}).get("enterpriseNativeActionKey") == decision["actionKey"]
                and origin.get("status") not in {"done", "cancelled", "canceled"},
                "scope_denied", "父子归属、原生标记或派发标识变化")
        rows = remote.runs(child)
        require(all(row.get("workspace_id") == workspace and row.get("issue_id") == child
                    and row.get("agent_id") == actor for row in rows), "scope_denied", "Run 归属变化")
        require(len({uuid(row["id"]) for row in rows}) == len(rows), "state_conflict", "重复 Run 记录")
        return rows

    key = digest([workspace, project, child, decision["actionKey"], "native-resume"])
    request = {"operation": "native-resume", "sourceRun": failed, "child": child,
               "actionKey": decision["actionKey"], "knownRuns": sorted(known), "agent": actor}

    def lookup():
        rows = read_runs()
        identities = {row["id"] for row in rows}
        require(known <= identities, "state_conflict", "源 Run 快照已变化")
        extra = choose_unique([row for row in rows if row["id"] not in known])
        if extra:
            expected = store.read().get("nativeRecoveryReceipts", {}).get(key)
            require(expected == extra["id"], "unknown_outcome", "发现新 Run 但无法核对续跑回执")
            return {"runId": extra["id"], "issueId": child, "status": extra["status"]}
        return None

    def send():
        rows = read_runs()
        require(expiry > datetime.now(timezone.utc) and {row["id"] for row in rows} == known
                and not any(row["status"] in PENDING for row in rows)
                and remote.issue(child).get("status") not in {"done", "cancelled", "canceled"},
                "state_conflict", "已有活动 Run、终态任务或旧授权失效")
        source = next(row for row in rows if row["id"] == failed)
        require(classify_run(source, work["recoveryCheckpoint"]) == decision["reason"],
                "state_conflict", "权威 Run 故障与计划不匹配")
        result = remote.call("issue", "rerun-task", failed, "--issue", child, write=True)
        require(isinstance(result, dict), "unknown_outcome", "续跑回执不是有效对象")
        rid = uuid(result.get("id") or result.get("run_id") or result.get("task_id"))
        require(rid not in known, "unknown_outcome", "续跑回执指向旧 Run")
        with store.transaction() as record:
            record.setdefault("nativeRecoveryReceipts", {})[key] = rid

    receipt = write_once(store, key, request, send, lookup)
    return {"outcome": "resumed", "actionKey": decision["actionKey"], **receipt}
