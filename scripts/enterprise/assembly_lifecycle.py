"""公司初始化的资产匹配、变化计划与所有权约束。"""
from collections import Counter
from pathlib import Path

from .assembly_inventory import SNAPSHOT_VERSION
from .company_assembly import MANIFEST, asset, git, json_file, merged_instructions, preview, text_digest
from .contract import ROOT, digest, require
from .figma_workflow import role_instruction
from .live_policy import uuid
from .live_runtime import instruction_block
from .transport import PENDING

VERSION = json_file(ROOT / "package/initializer/manifest.json")["version"]
SKIP_FILES = {".DS_Store", ".env", "config.local.json"}


def skill_payload(repo, tracked, row):
    directory = Path(row["source"])
    company = row["origin"] == "company-local"
    base = repo if company else ROOT
    source = asset(base, tracked, directory / "SKILL.md") if company else base / directory / "SKILL.md"
    body = source.read_text(encoding="utf-8")
    files = {}
    if company:
        for name in sorted(tracked):
            relative = Path(name)
            if not relative.is_relative_to(directory):
                continue
            path = relative.relative_to(directory)
            if path.name.lower() in {"skill.md", "license", "license.md", "license.txt"} or path.name in SKIP_FILES:
                continue
            if any(part.startswith(".") for part in path.parts) or path.suffix == ".pyc":
                continue
            try:
                files[path.as_posix()] = asset(base, tracked, relative).read_text(encoding="utf-8")
            except UnicodeDecodeError:
                return {"content": body, "files": files, "complete": False}
    return {"content": body, "files": files, "complete": True}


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


def check_mapping(mapping, roles, skills):
    require(isinstance(mapping, dict) and set(mapping) <= {"agents", "skills", "squad", "squadName", "preserveInstructions"},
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
    preserve = mapping.get("preserveInstructions", [])
    require(isinstance(preserve, list) and all(k in roles for k in preserve), "invalid_config", "保留指令列表无效")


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
        prompt = (merged_instructions(source, "leader", manifest) if role == "leader" else
                  instruction_block(source.read_text(encoding="utf-8")) +
                  "\n\nEnterprise V2 补充：先核对父子 Issue、Project、Git 基线及路径授权。"
                  "使用项目规则和实际加载的 himate-development-standards。"
                  "交付时回传产物、实际候选、验证结果与交接对象。重大冲突交由 Leader 和用户裁决。")
        if optional := role_instruction(role):
            prompt += "\n\n" + optional
        desired = {"instructions": prompt}
        expected = fingerprint("agent", desired)
        names = {role, spec["companyRole"]}
        fallback = manifest["roles"].get(role, {}).get("name")
        if fallback:
            names.add(fallback)
        if role in {"leader", "reviewer"}:
            names.add("Enterprise " + role.title())
        candidates = [row for name in names for row in indexed(inventory, name)]
        current, conflict = match(inventory, mapping.get("agents", {}).get(role), expected, candidates, "agent")
        state = "needs-confirmation" if conflict else "add"
        if not current and not conflict:
            prompts[role] = {"instructions": prompt, "source": spec["source"],
                             "displayName": fallback or spec["companyRole"], "skills": spec["skills"],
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
                elif not all(current["bindings"].get(skill_ids.get(name)) is True
                             for name in spec["skills"] + spec["enterpriseAdditions"]):
                    conflict = "waiting-required-skill-bindings"
                else:
                    required = {key: fingerprint("skill", snapshot["skills"][key]) for name in
                                spec["skills"] + spec["enterpriseAdditions"] if (key := skill_ids.get(name))}
                    actions.append(operation("agent-instructions", rid, current["instructions"], prompt,
                                             agent=agent_guard(current), allowedSquad=mapping.get("squad"),
                                             requiredSkills=required))
        choices.append(choice("agent", role, current, desired, state, conflict,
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
                              supportingFiles=len(desired["files"])))
    return choices, actions, selected


def plan_squad(snapshot, repo, target, mapping, manifest, selected, roles_ready):
    desired = {"instructions": merged_instructions(repo / target["squad"]["source"], "squad", manifest)}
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
        elif not roles_ready:
            state, conflict = "needs-confirmation", "waiting-for-target-role-configuration"
        elif fingerprint("squad", current) == fingerprint("squad", desired):
            state = "reuse"
        else:
            state = "upgrade"
            actions.append(operation("squad-instructions", sid, current["instructions"], desired["instructions"],
                                     leader=current["leader_id"], handoff=current["handoff_mode"], members=members))
    elif not conflict:
        bound = all(snapshot["agents"][rid].get("runtime_bound") for rid in selected.values())
        if len(selected) == len(target["roles"]) and bound:
            actions.append(operation("squad-create", name, None, selected["leader"]))
        else:
            state, conflict = "needs-confirmation", "create-required-agents-and-bind-runtime"
    result = choice("squad", target["starter"], current, desired, state, conflict, displayName=name,
                    actualMembers=members)
    return result, actions


def plan_edges(snapshot, target, squad, agents, skills):
    actions, deferred = [], []
    sid = squad["id"]
    for spec in target["roles"]:
        role = spec["role"]
        rid = agents.get(role)
        if not rid:
            continue
        agent = snapshot["agents"][rid]
        is_shared = any(row.get("member_id") == rid for oid, other in snapshot["squads"].items()
                        if oid != sid and not other.get("archived_at") for row in other["members"])
        add = set()
        optional = [name for name in spec.get("optionalSkills", []) if name in skills]
        for name in [*spec["skills"], *spec["enterpriseAdditions"], *optional]:
            skill = skills.get(name)
            if agent["bindings"].get(skill) is True:
                continue
            if not skill or busy(snapshot, rid) or is_shared or any(value is not True for value in agent["bindings"].values()):
                deferred.append({"role": role, "skill": name, "reason": "reuse-review-or-provision-first"})
            else:
                add.add(skill)
        if add:
            before = sorted(agent["bindings"])
            actions.append(operation("skill-binding", rid, before, sorted(set(before) | add),
                                     agent=agent_guard(agent), allowedSquad=sid,
                                     skillDigests={key: fingerprint("skill", snapshot["skills"][key]) for key in add}))
        if not sid or squad["state"] in {"needs-confirmation", "conflict"}:
            continue
        actual = squad["actualMembers"].get(rid)
        role_is_occupied = any(key != rid and value == role for key, value in squad["actualMembers"].items())
        if (actual is not None and actual != role) or role_is_occupied:
            deferred.append({"role": role, "squad": sid, "reason": "squad-membership-conflict"})
        elif rid not in squad["actualMembers"] and agent.get("runtime_bound") and not busy(snapshot, rid):
            actions.append(operation("squad-member", sid, None, role, agent=rid, leader=agents.get("leader")))
    return actions, deferred


def build_plan(snapshot, repository, starter, language, roles, revision, mapping, mode):
    require(snapshot.get("schemaVersion") == SNAPSHOT_VERSION, "invalid_inventory", "工作区快照版本不兼容")
    require(mode in {"install", "upgrade", "repair"}, "invalid_config", "安装计划类型无效")
    repo = Path(repository).expanduser().resolve()
    target = preview(repo, starter, language, roles, revision=revision)
    check_mapping(mapping, {row["role"] for row in target["roles"]}, {row["skill"] for row in target["skills"]})
    manifest = json_file(MANIFEST)
    skills, skill_actions, skill_ids = plan_skills(snapshot, repo, target, mapping)
    agents, agent_actions, agent_ids, prompts = plan_agents(snapshot, repo, target, mapping, manifest, skill_ids)
    roles_ready = all(row["state"] == "reuse" and all(
        snapshot["agents"][row["id"]]["bindings"].get(skill_ids.get(name)) is True
        for name in row["requiredSkills"] + row["enterpriseSkills"]) for row in agents)
    squad, squad_actions = plan_squad(snapshot, repo, target, mapping, manifest, agent_ids, roles_ready)
    edges, deferred = plan_edges(snapshot, target, squad, agent_ids, skill_ids)
    actions = [*skill_actions, *agent_actions, *squad_actions, *edges]
    if mode == "install":
        actions = [row for row in actions if row["kind"] not in {"agent-instructions", "squad-instructions", "skill-content"}]
    if not snapshot["allIssueRunsRead"]:
        actions = []
        deferred.append({"reason": "workspace-run-inventory-incomplete"})
    for row in actions:
        row["actionId"] = digest(row)
    choices = [*agents, *skills, squad]
    unused = []
    for kind in ("agent", "skill", "squad"):
        in_plan = {row["id"] for row in choices if row["kind"] == kind}
        in_plan.update(rid for row in choices if row["kind"] == kind for rid in row.get("candidateIds", []))
        unused.extend({"kind": kind, "id": row["id"], "name": row["name"], "state": "not-needed"}
                      for row in snapshot[kind + "s"].values() if row["id"] not in in_plan)
    plan = {"version": VERSION, "operation": mode, "scope": snapshot["scope"], "starter": starter,
            "language": language, "companyRevision": target["companyRevision"], "choices": choices,
            "manualAgents": prompts, "actions": actions, "deferred": deferred, "unused": unused,
            "inventoryDigest": digest(snapshot), "cliSha256": snapshot["platform"].get("setupClientSha256"),
            "selectedAgents": agent_ids, "squadId": squad["id"]}
    return {**plan, "planDigest": digest(plan)}


def plan_summary(plan):
    return {"planDigest": plan["planDigest"], "workspace": plan["scope"]["workspace"],
            "starter": plan["starter"], "scopeStatus": dict(Counter(row["state"] for row in plan["choices"])),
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
        result = {"kind": kind, "key": spec["key"], "ok": len(candidates) == 1}
        if len(candidates) == 1:
            result["id"] = candidates[0]["id"]
            by_key[(kind, spec["key"])] = candidates[0]
            if kind == "agent":
                result["ok"] = candidates[0].get("runtime_bound") is True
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
        result["membershipOk"] = members.get(current["id"]) == role
        result["ok"] = result["bindingsOk"] and result["membershipOk"]
    linked = bool(snapshot["projectResources"])
    return {"healthy": linked and all(row["ok"] for row in assets), "projectLinked": linked, "assets": assets,
            "configurationReadback": "observed", "runtimeValidation": "not-run"}
