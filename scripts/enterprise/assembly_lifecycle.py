"""公司初始化的资产匹配、变化计划与所有权约束。"""
from collections import Counter
from pathlib import Path

from .assembly_inventory import SNAPSHOT_VERSION
from .company_assembly import (MANIFEST, asset, content_digest, git, json_file, merged_instructions, preview, role_instructions,
                               supporting_files, text_digest)
from .contract import ROOT, digest, require
from .live_policy import uuid
from .live_runtime import instruction_block
from .transport import PENDING

VERSION = json_file(ROOT / "package/initializer/manifest.json")["version"]


def skill_payload(repo, tracked, row):
    directory = Path(row["source"])
    company = row["origin"] == "company-local"
    base = repo if company else ROOT
    source = asset(base, tracked, directory / "SKILL.md") if company else base / directory / "SKILL.md"
    body = source.read_text(encoding="utf-8")
    files, skipped = supporting_files(repo, tracked, directory) if company else ({}, {})
    return {"content": body, "files": files, "complete": "native-import-unsupported" not in skipped.values()}


def fingerprint(kind, resource):
    if kind == "skill":
        return digest([resource["content"].strip(), resource["files"]])
    return text_digest((resource.get("instructions") or "").strip())


def indexed(resources, name):
    return [row for row in resources.values() if row.get("name", "").casefold() == name.casefold()]


def match(resources, pin, expected, candidates, kind):
    if pin:
        pinned = resources.get(uuid(pin))
        return (pinned, None) if pinned else (None, "mapped-id-missing")
    exact = [row for row in resources.values() if fingerprint(kind, row) == expected]
    matches = sorted({row["id"] for row in exact + candidates})
    if len(matches) > 1:
        return None, "ambiguous-existing-assets"
    if exact:
        return exact[0], None
    return None, "unconfirmed-identity" if candidates else None


def check_mapping(mapping, roles, skills, starter, conflicts):
    require(isinstance(mapping, dict) and set(mapping) <= {"agents", "skills", "squad", "squadName", "preserveInstructions",
                                                           "acceptInstructionDiff", "acceptSquadDiff", "conflictDecisions"},
            "invalid_config", "装配映射含未知字段")
    for key, allowed in (("agents", roles), ("skills", skills)):
        values = mapping.get(key, {})
        require(isinstance(values, dict) and values.keys() <= allowed
                and len(set(values.values())) == len(values), "invalid_config", "资源映射重复或逻辑角色不适用")
        for value in values.values():
            uuid(value)
    name = mapping.get("squadName")
    require(name is None or isinstance(name, str) and 0 < len(name.strip()) <= 100,
            "invalid_config", "新小队名称无效")
    if "squad" in mapping:
        uuid(mapping["squad"])
    if "acceptSquadDiff" in mapping:
        require(type(mapping["acceptSquadDiff"]) is bool and mapping.get("squad"), "invalid_config", "请确认 Squad ID")
    require(starter or not {"squad", "squadName", "acceptSquadDiff"} & mapping.keys(),
            "invalid_config", "资源池装配无需指定 Squad")
    for field in ("preserveInstructions", "acceptInstructionDiff"):
        value = mapping.get(field, [])
        allowed = roles if field == "preserveInstructions" else mapping.get("agents", {}).keys()
        require(isinstance(value, list) and all(k in allowed for k in value),
                "invalid_config", "指令变更决定必须对应本计划的角色及已确认 ID")
    decisions = mapping.get("conflictDecisions", {})
    require(isinstance(decisions, dict) and decisions.keys() <= {row["key"] for row in conflicts}
            and all(value == "enterprise-native" for value in decisions.values()),
            "invalid_config", "Native 合成指令的冲突决定必须对应当前源码及适用范围")


def apply_decisions(prompt, conflicts, role):
    applicable = [row for row in conflicts if role == "squad" or role in row["roles"]]
    if not applicable:
        return prompt
    lines = [row["decision"] if row["status"] == "accepted" else "待用户裁决。" + row["impact"] for row in applicable]
    return prompt.rstrip() + "\n\n# Enterprise Native 协作决定\n\n" + "\n".join(lines)


def busy(snapshot, rid):
    if rid in snapshot["agents"] and snapshot["agents"][rid]["status"] != "idle":
        return True
    if any(run["agent_id"] == rid and run["status"] in PENDING
           for rows in snapshot["runs"].values() for run in rows):
        return True
    return any(row.get("assignee_id") == rid and row.get("status_category", row.get("status"))
               not in {"done", "cancelled", "canceled", "in_review"} for row in snapshot["issues"].values())


def agent_guard(row):
    return {key: row.get(key) for key in ("runtime_id", "runtime_bound", "model", "owner_id", "permission_mode")}


def runtime_online(snapshot, agent):
    runtime = snapshot.get("runtimes", {}).get(agent.get("runtime_id"), {})
    return agent.get("runtime_bound") is True and runtime.get("status") == "online"


def skill_users(snapshot, skill):
    return sorted(rid for rid, agent in snapshot["agents"].items() if skill in agent["bindings"])


def operation(kind, target, before, after, **guard):
    return {"kind": kind, "target": target, "before": before, "after": after, "guard": guard}


def choice(kind, key, current, desired, status, reason=None, **extra):
    return {"kind": kind, "key": key, "id": current["id"] if current else None,
            "currentDigest": fingerprint(kind, current) if current else None,
            "desiredDigest": fingerprint(kind, desired), "state": status, "reason": reason, **extra}


def plan_agents(snapshot, repo, target, mapping, manifest, skill_ids):
    choices, actions, selected, prompts = [], [], {}, {}
    inventory = {rid: row for rid, row in snapshot["agents"].items() if not row.get("archived_at")}
    for spec in target["roles"]:
        role = spec["role"]
        source = repo / spec["source"]
        prompt = role_instructions(source, role, manifest)
        require(text_digest(prompt) == spec["enterpriseInstructionsSha256"], "plan_changed", "预演期间角色指令发生变化")
        prompt = apply_decisions(prompt, target["contractConflicts"], role)
        desired = {"instructions": prompt}
        expected = fingerprint("agent", desired)
        names = {role, spec["displayName"]}
        fallback = manifest["roles"].get(role, {}).get("name")
        if fallback:
            names.add(fallback)
        if role in {"leader", "reviewer"}:
            names.add("Enterprise " + role.title())
        aliases = {name.casefold() for name in names}
        company_prefix = spec["displayName"].casefold() + "-"
        candidates = [row for row in inventory.values() if row["name"].casefold() in aliases
                      or row["name"].casefold().startswith(company_prefix)]
        current, conflict = match(inventory, mapping.get("agents", {}).get(role), expected, candidates, "agent")
        state = "needs-confirmation" if conflict else "add"
        if not current and not conflict:
            prompts[role] = {"instructions": prompt, "source": spec["source"], "sha256": expected,
                             "displayName": fallback or spec["displayName"], "description": spec["description"],
                             "starters": spec["starters"], "environmentKeys": spec["environmentKeys"],
                             "referencedSkills": spec["referencedSkills"], "skills": spec["skills"],
                             "addons": spec["enterpriseAdditions"], "optionalSkills": spec.get("optionalSkills", []),
                             "binding": "operator-selects-runtime-model-account"}
        if current:
            rid = current["id"]
            selected[role] = rid
            state = "reuse"
            if not current.get("runtime_bound"):
                state, conflict = "needs-confirmation", "manual-runtime-binding"
            elif expected != fingerprint("agent", current):
                state = "upgrade"
                shared = any(member.get("member_id") == rid for sid, squad in snapshot["squads"].items()
                             if sid != mapping.get("squad") and not squad.get("archived_at")
                             for member in squad["members"])
                protected = role in mapping.get("preserveInstructions", [])
                if protected or shared or busy(snapshot, rid):
                    state, conflict = "needs-confirmation", "preserved-shared-or-assigned-instructions"
                elif role == "leader" and target["completionPending"]:
                    state, conflict = "needs-confirmation", "completion-wakeup-conflict"
                elif not all(current["bindings"].get(skill_ids.get(name)) is True
                             for name in spec["skills"] + spec["enterpriseAdditions"]):
                    conflict = "waiting-required-skill-bindings"
                elif (fingerprint("agent", current) != spec["sha256"]
                      and role not in mapping.get("acceptInstructionDiff", [])):
                    state, conflict = "needs-confirmation", "existing-instructions-differ"
                else:
                    required = {key: fingerprint("skill", snapshot["skills"][key]) for name in
                                spec["skills"] + spec["enterpriseAdditions"] if (key := skill_ids.get(name))}
                    actions.append(operation("agent-instructions", rid, current["instructions"], prompt,
                                             agent=agent_guard(current), allowedSquad=mapping.get("squad"),
                                             requiredSkills=required))
        choices.append(choice("agent", role, current, desired, state, conflict,
                              source=spec["source"], companyDigest=spec["sha256"],
                              companyRole=spec["companyRole"], starters=spec["starters"],
                              candidateIds=sorted({row["id"] for row in candidates}),
                              modelBinding="preserve" if current and current.get("runtime_bound") else "manual",
                              requiredSkills=spec["skills"], enterpriseSkills=spec["enterpriseAdditions"],
                              optionalSkills=spec.get("optionalSkills", [])))
    require(len(set(selected.values())) == len(selected), "state_conflict", "同一 Agent 命中多个角色")
    return choices, actions, selected, prompts


def plan_skills(snapshot, repo, target, mapping):
    choices, actions, selected = [], [], {}
    tracked = set(git(repo, "ls-tree", "-r", "--name-only", "-z", target["companyRevision"], "--",
                      "templates/" + target["language"]).rstrip("\0").split("\0"))
    for spec in target["skills"]:
        name = spec["skill"]
        desired = skill_payload(repo, tracked, spec)
        if spec["origin"] == "company-local":
            require(content_digest(repo, tracked, Path(spec["source"])) == spec["sha256"],
                    "plan_changed", "预演期间公司 Skill 文件发生变化")
        candidates = indexed(snapshot["skills"], name)
        current, conflict = match({row["id"]: row for row in candidates}, mapping.get("skills", {}).get(name),
                                  fingerprint("skill", desired), candidates, "skill")
        state = "needs-confirmation" if conflict else "add"
        if not desired["complete"]:
            state, conflict = "needs-confirmation", "supporting-files-not-complete"
        elif current:
            rid = current["id"]
            if fingerprint("skill", current) == fingerprint("skill", desired):
                selected[name] = rid
                state = "reuse"
            elif current["files"] == desired["files"] and not skill_users(snapshot, rid):
                state = "upgrade"
                actions.append(operation("skill-content", rid, current["content"], desired["content"],
                                         filesDigest=digest(current["files"]), revision=current["revision"]))
            else:
                state, conflict = "needs-confirmation", "shared-or-supporting-file-replacement"
        elif not conflict:
            actions.append(operation("skill-import", name, None,
                                     {key: desired[key] for key in ("content", "files")}, origin=spec["origin"]))
        choices.append(choice("skill", name, current, desired, state, conflict, source=spec["source"],
                              origin=spec["origin"], candidateIds=[row["id"] for row in candidates],
                              currentRevision=current["revision"] if current else None,
                              supportingFiles=len(desired["files"]), excludedFiles=spec.get("excludedFiles", {}),
                              dependencies=spec.get("requiredDependencies", [])))
    return choices, actions, selected


def plan_squad(snapshot, repo, target, mapping, manifest, selected, roles_ready):
    desired = {"instructions": merged_instructions(repo / target["squad"]["source"], "squad", manifest)}
    require(text_digest(desired["instructions"]) == target["squad"]["enterpriseInstructionsSha256"],
            "plan_changed", "预演期间 Squad 指令发生变化")
    desired["instructions"] = apply_decisions(desired["instructions"], target["contractConflicts"], "squad")
    name = mapping.get("squadName") or target["starter"]
    squads = {rid: row for rid, row in snapshot["squads"].items() if not row.get("archived_at")}
    current, conflict = match(squads, mapping.get("squad"), fingerprint("squad", desired),
                              indexed(squads, name), "squad")
    actions = []
    state = "needs-confirmation" if conflict else "add"
    members = {}
    if current:
        sid = current["id"]
        members = {row["member_id"]: row["role"] for row in current["members"] if row["member_type"] == "agent"}
        if current["leader_id"] != selected.get("leader"):
            state, conflict = "conflict", "squad-leader-mapping-mismatch"
        elif busy(snapshot, sid) or busy(snapshot, current["leader_id"]):
            state, conflict = "needs-confirmation", "squad-or-leader-has-open-work"
        elif target["completionPending"]:
            state, conflict = "needs-confirmation", "completion-wakeup-conflict"
        elif not roles_ready:
            state, conflict = "needs-confirmation", "waiting-for-target-role-configuration"
        elif fingerprint("squad", current) == fingerprint("squad", desired):
            state = "reuse"
        elif ((current["instructions"] or "").strip() and fingerprint("squad", current) != target["squad"]["sha256"]
              and not mapping.get("acceptSquadDiff")):
            state, conflict = "needs-confirmation", "existing-squad-instructions-differ"
        else:
            state = "upgrade"
            actions.append(operation("squad-instructions", sid, current["instructions"], desired["instructions"],
                                     leader=current["leader_id"], handoff=current["handoff_mode"], members=members))
    elif not conflict and target["completionPending"]:
        state, conflict = "needs-confirmation", "completion-wakeup-conflict"
    elif not conflict:
        bound = all(runtime_online(snapshot, snapshot["agents"][rid]) for rid in selected.values())
        if len(selected) == len(target["roles"]) and bound:
            actions.append(operation("squad-create", name, None, selected["leader"]))
        else:
            state, conflict = "needs-confirmation", "create-required-agents-and-bind-runtime"
    result = choice("squad", target["starter"], current, desired, state, conflict, displayName=name,
                    actualMembers=members)
    return result, actions


def member_role_matches(observed, role, company_role):
    return isinstance(observed, str) and observed.casefold() in {role.casefold(), company_role.casefold()}


def plan_edges(snapshot, target, squad, agents, skills):
    actions, deferred = [], []
    sid = squad["id"] if squad else None
    company_skills = {row["skill"] for row in target["skills"] if row["origin"] == "company-local"}
    for spec in target["roles"]:
        role = spec["role"]
        rid = agents.get(role)
        if not rid:
            continue
        agent = snapshot["agents"][rid]
        online = runtime_online(snapshot, agent)
        is_shared = any(row.get("member_id") == rid for oid, other in snapshot["squads"].items()
                        if oid != sid and not other.get("archived_at") for row in other["members"])
        add = set()
        optional = [name for name in spec.get("optionalSkills", []) if name in skills]
        for name in [*spec["skills"], *spec["enterpriseAdditions"], *optional]:
            skill = skills.get(name)
            if agent["bindings"].get(skill) is True:
                continue
            if not online or not skill or busy(snapshot, rid) or is_shared or any(value is not True for value in agent["bindings"].values()):
                deferred.append({"role": role, "skill": name, "reason": "reuse-review-or-provision-first" if online
                                 else "runtime-unbound-or-offline"})
            else:
                add.add(skill)
        if add:
            before = sorted(agent["bindings"])
            actions.append(operation("skill-binding", rid, before, sorted(set(before) | add),
                                     agent=agent_guard(agent), allowedSquad=sid, runtimeOnline=True,
                                     privateContent=any(skills.get(name) in add for name in company_skills),
                                     skillDigests={key: fingerprint("skill", snapshot["skills"][key]) for key in add}))
        if not sid or squad["state"] in {"needs-confirmation", "conflict"}:
            continue
        actual = squad["actualMembers"].get(rid)
        company_role = spec["companyRole"]
        # 专业 Starter 的多个审查角色在平台均使用 Reviewer 标签，身份以实际 Agent ID 区分。
        exclusive = not role.endswith("-reviewer")
        occupied = exclusive and any(key != rid and member_role_matches(value, role, company_role)
                                    for key, value in squad["actualMembers"].items())
        if (actual is not None and not member_role_matches(actual, role, company_role)) or occupied:
            deferred.append({"role": role, "squad": sid, "reason": "squad-membership-conflict"})
        elif rid not in squad["actualMembers"] and online and not busy(snapshot, rid):
            actions.append(operation("squad-member", sid, None, company_role, agent=rid, leader=agents.get("leader"),
                                     roleAlias=role, exclusiveRole=exclusive, privateContent=True, runtimeOnline=True))
    return actions, deferred


def build_plan(snapshot, repository, starter, language, roles, revision, mapping, mode):
    require(snapshot.get("schemaVersion") == SNAPSHOT_VERSION, "invalid_inventory", "工作区快照版本不兼容")
    require(mode in {"install", "upgrade", "repair"}, "invalid_config", "安装计划类型无效")
    repo = Path(repository).expanduser().resolve()
    target = preview(repo, starter, language, roles, revision=revision)
    conflicts = target["contractConflicts"]
    check_mapping(mapping, {row["role"] for row in target["roles"]}, {row["skill"] for row in target["skills"]}, starter, conflicts)
    for row in conflicts:
        row["status"] = "accepted" if row["key"] in mapping.get("conflictDecisions", {}) else "pending"
    target["completionPending"] = any(row["key"] == "completion-wakeup" and row["status"] == "pending" for row in conflicts)
    manifest = json_file(MANIFEST)
    skills, skill_actions, skill_ids = plan_skills(snapshot, repo, target, mapping)
    agents, agent_actions, agent_ids, prompts = plan_agents(snapshot, repo, target, mapping, manifest, skill_ids)
    roles_ready = all(row["state"] == "reuse" and all(
        snapshot["agents"][row["id"]]["bindings"].get(skill_ids.get(name)) is True
        for name in row["requiredSkills"] + row["enterpriseSkills"]) for row in agents)
    squad, squad_actions = (plan_squad(snapshot, repo, target, mapping, manifest, agent_ids, roles_ready)
                            if starter else (None, []))
    edges, deferred = plan_edges(snapshot, target, squad, agent_ids, skill_ids)
    actions = [*skill_actions, *agent_actions, *squad_actions, *edges]
    if mode == "install":
        actions = [row for row in actions if row["kind"] not in {"agent-instructions", "squad-instructions", "skill-content"}]
    if not snapshot["allIssueRunsRead"]:
        actions = []
        deferred.append({"reason": "workspace-run-inventory-incomplete"})
    for row in actions:
        row["actionId"] = digest(row)
    choices = [*agents, *skills, *([squad] if squad else [])]
    required = {name for row in agents for name in row["requiredSkills"] + row["enterpriseSkills"]}
    for row in skills:
        row["required"] = row["key"] in required or (starter is None and not roles)
    unused = []
    for kind in ("agent", "skill", "squad"):
        in_plan = {row["id"] for row in choices if row["kind"] == kind}
        in_plan.update(rid for row in choices if row["kind"] == kind for rid in row.get("candidateIds", []))
        unused.extend({"kind": kind, "id": row["id"], "name": row["name"], "state": "not-needed"}
                      for row in snapshot[kind + "s"].values() if row["id"] not in in_plan)
    plan = {"version": VERSION, "operation": mode, "scope": snapshot["scope"], "starter": starter,
            "assembly": "starter" if starter else "custom" if roles else "resource-pool",
            "starterSources": target["starterSources"], "starterCatalog": target["starterCatalog"],
            "language": language, "companyRevision": target["companyRevision"], "choices": choices,
            "contractConflicts": conflicts,
            "manualAgents": prompts, "actions": actions, "deferred": deferred, "unused": unused,
            "inventoryDigest": digest(snapshot), "cliSha256": snapshot["platform"].get("setupClientSha256"),
            "selectedAgents": agent_ids, "squadId": squad["id"] if squad else None,
            "newAgentCreation": "operator-selects-runtime-model-account-and-daemon"}
    return {**plan, "planDigest": digest(plan)}


def plan_summary(plan):
    return {"planDigest": plan["planDigest"], "workspace": plan["scope"]["workspace"],
            "starter": plan["starter"], "assembly": plan.get("assembly", "starter"),
            "scopeStatus": dict(Counter(row["state"] for row in plan["choices"])),
            "proposedActions": dict(Counter(row["kind"] for row in plan["actions"])),
            "manualRoles": sorted(plan["manualAgents"]), "deferred": len(plan["deferred"])}


def health_report(snapshot, plan):
    require(snapshot["scope"] == plan["scope"], "scope_denied", "健康检查须使用计划作用域")
    assets, by_key = [], {}
    for spec in plan["choices"]:
        kind = spec["kind"]
        inventory = snapshot[kind + "s"]
        pool = ([inventory[spec["id"]]] if spec["id"] in inventory else
                list(inventory.values()) if spec["id"] is None else [])
        candidates = [row for row in pool if not row.get("archived_at")
                      and fingerprint(kind, row) == spec["desiredDigest"]]
        result = {"kind": kind, "key": spec["key"], "ok": len(candidates) == 1,
                  "required": spec.get("required", True)}
        if len(candidates) == 1:
            result["id"] = candidates[0]["id"]
            by_key[(kind, spec["key"])] = candidates[0]
            if kind == "agent":
                result["runtimeOnline"] = runtime_online(snapshot, candidates[0])
                result["ok"] = result["runtimeOnline"]
        assets.append(result)
    squad = by_key.get(("squad", plan["starter"]))
    members = {x["member_id"]: x["role"] for x in squad["members"] if x["member_type"] == "agent"} if squad else {}
    for result in [row for row in assets if row["kind"] == "agent" and row["ok"]]:
        role = result["key"]
        current = by_key[("agent", role)]
        spec = next(x for x in plan["choices"] if x["kind"] == "agent" and x["key"] == role)
        required = [v for key in spec["requiredSkills"] + spec["enterpriseSkills"]
                    if (v := by_key.get(("skill", key))) is not None]
        result["bindingsOk"] = (len(required) == len(spec["requiredSkills"] + spec["enterpriseSkills"])
                                and all(current["bindings"].get(skill["id"]) is True for skill in required))
        result["membershipOk"] = (not plan["starter"] or member_role_matches(
            members.get(current["id"]), role, spec.get("companyRole", role)))
        result["ok"] = result["bindingsOk"] and result["membershipOk"]
    linked = bool(snapshot["projectResources"])
    return {"healthy": (linked or not plan["starter"]) and all(row["ok"] for row in assets if row["required"]),
            "projectLinked": linked, "assets": assets,
            "configurationReadback": "observed", "runtimeValidation": "not-run"}


def dispatch_report(snapshot, plan, workflow, squad_id=None):
    """匹配已有阶段和实际角色，返回只读建议供原生防重入口使用。"""
    health = health_report(snapshot, plan)
    require(snapshot["allIssueRunsRead"] and health["projectLinked"], "incomplete_inventory", "派发需要完整 Run 回读和项目资源")
    require(not plan["starter"] or plan["starter"] == workflow["starter"],
            "scope_denied", "Native 阶段所需 Starter 与已装配 Starter 不一致")
    pinned = plan["squadId"]
    require(not (squad_id and pinned and squad_id != pinned), "scope_denied", "Squad 与装配计划不一致")
    squad_id = uuid(squad_id or pinned)
    squad = snapshot["squads"].get(squad_id)
    require(squad and not squad.get("archived_at"), "scope_denied", "指定 Squad 无法回读")
    parents = [row for row in snapshot["issues"].values() if workflow["issueRef"] in {row["id"], row.get("identifier")}]
    require(len(parents) == 1 and parents[0].get("project_id") == plan["scope"]["project"]
            and not parents[0].get("parent_issue_id")
            and parents[0].get("assignee_id") in {squad_id, squad["leader_id"]}
            and parents[0].get("status_category", parents[0].get("status")) not in {"done", "cancelled", "canceled"},
            "scope_denied", "父任务项目、归属或状态与 Squad 不匹配")
    members = {row["member_id"]: row["role"] for row in squad["members"] if row["member_type"] == "agent"}
    verified = {row["key"]: row for row in health["assets"] if row["kind"] == "agent" and row["ok"]}
    roles = {row["key"]: row for row in plan["choices"] if row["kind"] == "agent"}
    pending = {row["key"] for row in plan.get("contractConflicts", []) if row["status"] == "pending"}
    stages = []
    for step in workflow["stages"]:
        role = step["role"]
        rid = verified.get(role, {}).get("id")
        row = dict(step)
        if "completion-wakeup" in pending or (workflow.get("designHandoff") and "figma-provider" in pending):
            row.update(state="blocked", reason="workflow-conflict-awaits-decision")
        elif not rid:
            row.update(state="blocked", reason="professional-role-or-dependencies-unverified")
        elif not member_role_matches(members.get(rid), role, roles[role].get("companyRole", role)):
            row.update(state="blocked", reason="professional-role-outside-confirmed-squad")
        elif role == "leader" and rid != squad["leader_id"]:
            row.update(state="blocked", reason="squad-leader-mismatch")
        else:
            row.update(state="verified", expectedActorId=rid)
        stages.append(row)
    return {**workflow, "squadId": squad_id, "scope": plan["scope"], "parentId": parents[0]["id"],
            "stages": stages, "runtimeValidation": "not-run"}
