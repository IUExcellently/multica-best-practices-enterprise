"""通过 Multica 原生 Run 适配核心和扩展 Runtime。模型内容不具备审批权。"""
import hashlib
import json

from .contract import ROOT, digest, require, safe_path, validate_file
from .live_policy import INHERITED_MODEL, ROLE_TYPES, RUNTIMES, SHA
from .transport import choose_unique

RESULT = "ENTERPRISE_RESULT:"
LEGACY_PROFESSIONAL_LEADER_DIGESTS = {
    "eecdf1287dd2f1505f7b971f0e12b671448036e82eb94e3d5e3c89293d0b77a9",
    "f3662564cb37e3c8c9142ff350c8e8a123b6125329b8180eb5161b0129adb185",
}
ISSUE_INPUT = ("workspace", "project", "parentIssue", "packageId", "revision",
               "attempt", "actionKey", "role", "runtime", "baseSha", "acceptanceDigest")


def setup_file(role):
    require(role in ROLE_TYPES, "scope_denied", "角色无效")
    return (ROOT / "docs" / "agent-setup" / ("enterprise-" + role + ".md")).read_text().strip()


def instruction_block(document):
    return document.split("```text\n", 1)[1].split("\n```", 1)[0].strip()


def instructions(role):
    return instruction_block(setup_file(role))


def matches_instructions(value, role, allow_setup=False):
    text = (value or "").strip()
    if text == instructions(role):
        return True
    if not allow_setup:
        return False
    if text == setup_file(role):
        return True
    # 专业候选只供已锁定真实 ID 的现有 Leader 使用，自动发现仍匹配原模板。
    if role == "leader":
        candidate = ROOT / "docs/agent-setup/professional-leader.md"
        return (text == instruction_block(candidate.read_text())
                or hashlib.sha256(text.encode()).hexdigest() in LEGACY_PROFESSIONAL_LEADER_DIGESTS)
    return False


def configured_model(row):
    if row.get("model"):
        return row["model"]
    runtime = row.get("runtime_config") or {}
    if not isinstance(runtime, dict) or any("model" in key.lower() for key in runtime):
        return None
    if row.get("custom_args") or row.get("has_custom_env"):
        return None
    return INHERITED_MODEL if row.get("runtime_id") else None


def runtime_family(row):
    family = row.get("provider") or row.get("runtime_type")
    return {"claude-code": "claude", "kiro-cli": "kiro", "qoder-cli": "qoder", "qodercli": "qoder"}.get(family, family)


def native_binding(transport, value):
    require(value["runtime"] in RUNTIMES, "runtime_unavailable", "Runtime 不在试点适配范围")
    row = choose_unique([r for r in transport.inventory("runtime") if r.get("id") == value["runtimeId"]])
    require(row and row.get("status") == "online", "temporarily_unavailable", "获准 Runtime 未在线")
    require(runtime_family(row) == value["runtime"], "runtime_unavailable", "平台 Runtime 类型与批准绑定不一致")
    spec = getattr(transport, "config", {}).get("projectResource")
    if spec:
        require(row.get("daemon_id") == spec["daemonId"], "scope_denied", "Runtime 与已批准项目 Daemon 不符")
    return {"id": row["id"], "type": value["runtime"], "configuredModel": value["model"]}


def binding(config, package, role, runtime, key):
    return {"workspace": config["workspace"], "project": config["project"], "parentIssue": package["issue"],
            "packageId": package["id"], "revision": package["revision"], "attempt": package["attempt"],
            "actionKey": key, "role": role, "runtime": runtime, "baseSha": package.get("baseSha", config["baseSha"]),
            "acceptanceDigest": digest(package.get("plan", {}).get("acceptance", package["checks"]))}


def verified_result(comments, run, expected, runtime):
    require(run.issue_id and run.status == "completed" and run.runtime_id == runtime["id"],
            "evidence_denied", "要求已完成并与获准 Runtime 相符的真实 Run")
    allowed = [c for c in comments if c.get("source_task_id") == run.run_id
               and c.get("author_type") == "agent" and c.get("author_id") == run.agent_id
               and c.get("issue_id") == run.issue_id and not c.get("deleted_at")
               and isinstance(c.get("content"), str) and c["content"].startswith(RESULT)]
    comment = choose_unique(allowed)
    require(comment is not None and len(comment["content"]) <= 18000, "evidence_denied", "缺可信 Run 结果评论")
    try:
        value = json.loads(comment["content"][len(RESULT):])
    except ValueError:
        value = None
    require(isinstance(value, dict) and set(expected) == set(ISSUE_INPUT) and value.get("binding") == expected
            and value.get("outcome") in {"passed", "failed", "blocked"},
            "stale_result", "结果与工作包、修订或执行尝试不匹配")
    return value, {"source": "multica-comment-lineage", "commentId": comment["id"], "issueId": run.issue_id,
                   "runId": run.run_id, "agentId": run.agent_id, "runtime": runtime,
                   "binding": expected, "resultDigest": digest(value)}


def validate_plan(result, approved_paths, approved_checks):
    require(result["outcome"] == "passed" and result.get("mode") == "fast-track" and result.get("risk") == "low",
            "manual_recovery", "Leader 未判定为已获准的低风险 Fast Track")
    paths = result.get("allowedPaths")
    criteria = result.get("acceptance")
    require(isinstance(paths, list) and paths and all(isinstance(p, str) and safe_path(p)
            and p in approved_paths for p in paths), "scope_denied", "Leader 建议路径超出批准范围")
    require(isinstance(criteria, list) and len(criteria) == len(approved_checks)
            and all(isinstance(c, dict) and isinstance(c.get("id"), str)
                    and isinstance(c.get("criterion"), str) and 0 < len(c["criterion"]) <= 600 for c in criteria)
            and set(c["id"] for c in criteria) == set(approved_checks), "evidence_denied", "验收判据不匹配独立检查清单")
    for name in ("objective", "stack"):
        require(isinstance(result.get(name), str) and 0 < len(result[name]) <= 1000,
                "schema_invalid", f"Leader 结果缺 {name}")
    plan = {"objective": result["objective"], "stack": result["stack"], "mode": "fast-track",
            "risk": "low", "allowedPaths": list(dict.fromkeys(paths)), "acceptance": criteria}
    validate_file(plan, "live-plan-v1.json")
    return plan


def candidate_sha(result):
    value = result.get("candidateSha")
    require(isinstance(value, str) and SHA.fullmatch(value), "stale_evidence", "缺实际提交 SHA")
    return value
