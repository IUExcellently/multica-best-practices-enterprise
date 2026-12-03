"""统一初始化器的可选、只读飞书装配入口。"""
from importlib.util import find_spec

from ..assembly_lifecycle import VERSION, agent_guard, busy, fingerprint, operation, runtime_online
from ..contract import ROOT, digest, require
from ..live_policy import uuid
from ..live_runtime import instruction_block
from .supporting import runtime_files

MATERIALS = "docs/agent-setup/notification-assistant.md"
SKILLS = ("enterprise-feishu-notify", "enterprise-human-confirmation")
NAME = "Notification Assistant"


def matches_notification_instructions(value, expected):
    # 允许手动复制时附带一个结尾围栏，仍要求完整正文逐字匹配。
    return (value or "").strip() in (expected, expected + "\n```")


def setup_report(snapshot, pinned=None):
    require(snapshot.get("schemaVersion") == 1, "invalid_inventory", "初始化快照版本不符")
    expected = instruction_block((ROOT / MATERIALS).read_text(encoding="utf-8"))
    expected_hash = fingerprint("agent", {"instructions": expected})
    candidates = [row for row in snapshot["agents"].values()
                  if not row.get("archived_at") and (row["name"].casefold() in {NAME.casefold(), "通知助手"}
                                                     or matches_notification_instructions(row.get("instructions"), expected))]
    matched = [row for row in candidates if row["name"] == NAME
               and matches_notification_instructions(row.get("instructions"), expected)]
    agent = matched[0] if len(matched) == len(candidates) == 1 else None
    if pinned and (not agent or agent["id"] != uuid(pinned)):
        agent = None
    state = "verified" if agent else "needs-confirmation" if candidates or pinned else "manual-creation"
    actions, selected, findings, summary = [], {}, [], []
    for name in SKILLS:
        body = (ROOT / "package/skills" / name / "SKILL.md").read_text(encoding="utf-8")
        desired = {"content": body, "files": runtime_files(name)}
        observed = [row for row in snapshot["skills"].values() if row["name"].casefold() == name]
        if len(observed) == 1 and fingerprint("skill", observed[0]) == fingerprint("skill", desired):
            selected[name] = observed[0]["id"]
        elif not observed and agent:
            actions.append(operation("skill-import", name, None, desired, origin="enterprise"))
        elif observed:
            findings.append({"skill": name, "reason": "同名资源需核对实际内容与消费者"})
        mounted = bool(agent and name in selected and agent["bindings"].get(selected[name]) is True)
        summary.append({"skill": name, "id": selected.get(name), "mounted": mounted, "matches": name in selected})
    if agent:
        rid = agent["id"]
        shared = any(member["member_id"] == rid for squad in snapshot["squads"].values() if not squad.get("archived_at")
                     for member in squad["members"])
        old = set(agent["bindings"])
        add = set(selected.values()) - old
        if add and runtime_online(snapshot, agent) and not busy(snapshot, rid) and not shared and all(agent["bindings"].values()):
            actions.append(operation("skill-binding", rid, sorted(old), sorted(old | add), agent=agent_guard(agent),
                                     allowedSquad=None, runtimeOnline=True,
                                     skillDigests={key: fingerprint("skill", snapshot["skills"][key]) for key in add}))
    if not snapshot["allIssueRunsRead"] or not snapshot["platform"].get("setupClientSha256"):
        actions = []
        findings.append({"reason": "完整 Run 回读或本机 CLI 指纹缺失"})
    actions = [{**item, "actionId": digest(item)} for item in actions]
    plan = {"version": VERSION, "operation": "install", "starter": "feishu-optional", "scope": snapshot["scope"],
            "cliSha256": snapshot["platform"].get("setupClientSha256"), "actions": actions,
            "snapshotDigest": digest(snapshot)}
    plan["planDigest"] = digest(plan)
    return {"agent": {"name": NAME, "id": agent["id"] if agent else None, "state": state,
                      "instructionsSha256": expected_hash, "materials": MATERIALS,
                      "runtimeOnline": bool(agent and runtime_online(snapshot, agent)),
                      "candidateIds": [row["id"] for row in candidates]},
            "skills": summary, "findings": findings, "plan": plan,
            "officialSdkLocal": find_spec("lark_oapi") is not None, "feature": "disabled",
            "credentialStatus": "unavailable", "agentCustomEnvIsSecretBoundary": False,
            "runtimeValidation": "not-run"}
