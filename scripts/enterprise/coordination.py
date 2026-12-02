"""最小协调入口：先原子预留，有限观察，按权威回执推进。"""
import re
import time
from pathlib import Path

from .contract import EnterpriseError, digest, require, validate_file
from .pilot import ACCEPTANCE, DEVELOPER, REVIEWER, TARGET, check_candidate, git, prepare, run_role
from .providers import LocalTransport, synthetic_registry
from .runtimes import assert_result, compare_project_rules, envelope, load_synthetic_standard
from .storage import lock

TERMINAL = {"ACCEPTED", "FAILED", "BLOCKED", "CANCELLED"}
ROLES = {"developer": DEVELOPER, "reviewer": REVIEWER}


def route(requirement):
    if requirement.get("risk") in {"high", "critical"}:
        return "full-lifecycle"
    if requirement.get("risk") == "low" and requirement.get("change") == "form-layout-validation":
        return "fast-track"
    return "standard"


def plan_requirement(requirement):
    mode = route(requirement)
    designs = {
        "fast-track": [("develop", "developer", []), ("verify", "reviewer", ["develop"])],
        "standard": [("design", "architect", []), ("frontend", "developer", ["design"]),
                     ("backend", "developer", ["design"]), ("verify", "reviewer", ["frontend", "backend"])],
        "full-lifecycle": [("risk-review", "security-reviewer", []), ("design", "architect", ["risk-review"]),
                           ("develop", "developer", ["design"]), ("verify", "reviewer", ["develop"]),
                           ("release-approval", "human-approver", ["verify"])],
    }
    rules = compare_project_rules("unchanged", "unchanged", requirement.get("ruleConflict"))
    return {"mode": mode, "executable": mode == "fast-track" and rules["status"] == "unchanged",
            "rules": rules, "objective": requirement.get("objective"),
            "acceptance": requirement.get("acceptance", []),
            "steps": [{"id": name, "role": role, "dependsOn": deps} for name, role, deps in designs[mode]]}


def assert_permission(operation):
    require(operation in {"synthetic-work", "synthetic-install", "read-only"},
            "permission_denied", "操作超出本地合成授权")


def reserve_action(state, key, message):
    actions = state["actions"]
    hashed = digest(message)
    if key not in actions:
        actions[key] = {"phase": "reserved", "digest": hashed, "request": message}
    require(actions[key]["digest"] == hashed, "action_conflict", "同一动作键参数不同")
    return actions[key]


def transition(package, expected, status, **fields):
    require(package["stateVersion"] == expected, "conflict", "工作包版本已变化")
    package.update(status=status, stateVersion=expected + 1, **fields)
    validate_file({k: v for k, v in package.items() if k not in INTERNAL}, "work-package-v1.json")


INTERNAL = {"requirementDigest", "deadline", "polls", "candidate", "reason", "reworks",
            "redispatches", "lastError", "observations", "dependencyProof", "standardsRef"}


class Coordinator:
    def __init__(self, store, config, transport=None, clock=time.time):
        self.store = store
        self.config = config
        self.transport = transport or LocalTransport(store.path)
        self.clock = clock

    def workspace(self, package_id, attempt):
        return self.store.path / f"fixture-{package_id}-{attempt}"

    def submit(self, requirement):
        assert_permission("synthetic-work")
        require(self.config["runtime"] == "local",
                "runtime_unavailable", "真实 Runtime 尚未获得执行授权与隔离验证")
        plan = plan_requirement(requirement)
        mode = plan["mode"]
        require(plan["rules"]["status"] == "unchanged", "standards_conflict", "项目规则冲突需先明确取舍")
        require(plan["executable"], "mode_deferred", f"{mode} 契约已提供，执行安排在 V2")
        external = requirement.get("issueRef", "")
        require(isinstance(external, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", external),
                "schema_invalid", "Issue 标识无效")
        require(isinstance(requirement.get("objective"), str) and 0 < len(requirement["objective"]) <= 500
                and isinstance(requirement.get("acceptance"), list)
                and all(isinstance(x, str) for x in requirement["acceptance"])
                and set(requirement["acceptance"]) == set(ACCEPTANCE), "schema_invalid", "合成任务验收项不符")
        require(TARGET in self.config["allowedPaths"], "path_denied", "合成任务目标不在授权范围")
        package_id = digest([*self.store.scope, external])[:24]
        bindings = synthetic_registry(self.config)
        with self.store.transaction() as data:
            existing = data["packages"].get(package_id)
            if existing:
                require(existing["requirementDigest"] == digest(requirement), "revision_conflict", "现有工作包需求不同")
                return existing
            self._allowed(data)
            standards = load_synthetic_standard(self.config)
            _, base = prepare(self.workspace(package_id, 1))
            package = {
                "schemaVersion": 1, "packageId": package_id, "workspaceRef": self.store.scope[0],
                "projectRef": self.store.scope[1], "issueRef": external, "revision": 1, "stateVersion": 0,
                "mode": mode, "baseSha": base, "objective": requirement["objective"],
                "acceptance": requirement["acceptance"], "allowedPaths": [TARGET],
                "steps": plan["steps"],
                "runtime": "local", "providerBindings": {k: v["selectedProvider"] for k, v in bindings.items()},
                "attempt": 1, "budget": self.config["budget"], "status": "READY", "evidence": None,
            }
            validate_file(package, "work-package-v1.json")
            package.update(requirementDigest=digest(requirement), deadline=self.clock() + package["budget"]["seconds"],
                           polls=0, reworks=0, redispatches=0, observations=0, standardsRef=standards)
            data["packages"][package_id] = package
            return package

    def _allowed(self, data):
        require(not data["stop"] and not self.store.globally_stopped(), "stopped", "自动执行已暂停")
        require(self.config["budget"]["tokenLimit"] is None,
                "budget_unverified", "本地合成执行无法核算 Token 硬预算")

    def _action(self, package, role):
        key = digest([*self.store.scope, package["packageId"], package["revision"], package["attempt"], role])
        return key, envelope(package, role, key)

    def _reserve(self, package_id):
        with self.store.transaction() as data:
            package = data["packages"][package_id]
            if package["status"] in TERMINAL:
                return None
            if data["stop"] or self.store.globally_stopped():
                return None
            if self.clock() >= package["deadline"] or package["observations"] >= package["budget"]["pollLimit"]:
                transition(package, package["stateVersion"], "BLOCKED", reason="observation_budget_exhausted")
                return None
            role = "reviewer" if package["status"] == "VERIFYING" else "developer"
            if role == "reviewer":
                proof = package.get("dependencyProof")
                require(proof and proof["revision"] == package["revision"] and proof["attempt"] == package["attempt"]
                        and proof["sha"] == package["candidate"],
                        "dependency_unmet", "前置成功证据无法关联")
            key, request = self._action(package, role)
            action = reserve_action(data, key, request)
            if package["status"] == "READY":
                transition(package, package["stateVersion"], "DEVELOPING")
            return key, request, action["phase"], package.get("candidate")

    def _send_or_lookup(self, package_id, key, request, transport):
        with self.store.transaction() as data:
            package = data["packages"][package_id]
            if package["status"] in TERMINAL or data["stop"] or self.store.globally_stopped():
                return None
            action = data["actions"][key]
            package["observations"] += 1
            try:
                if request["role"] == "reviewer" and package["providerBindings"]["dependency.wait"] == "hybrid":
                    previous, _ = self._action(package, "developer")
                    if not transport.native_released(previous):
                        return None
                existing = transport.lookup(key)
                if existing is not None:
                    action.update(phase="acknowledged", runId=existing["runId"])
                    return existing
                if action["phase"] != "reserved":
                    transition(package, package["stateVersion"], "BLOCKED", reason="unknown_outcome")
                    return None
                # 意图已在上一事务落盘；传输自身另有权威账本，崩溃时先回读。
                record = transport.dispatch(request)
                action.update(phase="acknowledged", runId=record["runId"])
                return record
            except EnterpriseError as error:
                if error.code == "unknown_outcome":
                    action["phase"] = "unknown"
                package["lastError"] = error.code
                return None

    def _consume(self, package_id, key, request, record):
        result = record.get("result")
        if not result:
            return False
        with self.store.transaction() as data:
            package = data["packages"][package_id]
            if package["status"] in TERMINAL or data["stop"] or self.store.globally_stopped():
                return False
            event = digest([key, record["runId"], result])
            if event in data["events"]:
                return False
            assert_result(result, request, ROLES[request["role"]])
            require((package["revision"], package["attempt"]) == (request["revision"], request["attempt"]),
                    "stale_result", "结果不是当前修订或尝试")
            data["events"][event] = {"packageId": package_id, "actionKey": key}
            state_version = package["stateVersion"]
            if request["role"] == "developer":
                if result["outcome"] != "passed" or not result.get("sha"):
                    transition(package, state_version, "FAILED", reason="dependency_not_successful")
                else:
                    repo = self.workspace(package_id, package["attempt"])
                    require(git(repo, "rev-parse", "HEAD") == result["sha"]
                            and not git(repo, "status", "--porcelain"),
                            "stale_evidence", "前置 Git 证据找不到或过期")
                    transition(package, state_version, "VERIFYING", candidate=result["sha"],
                               dependencyProof={"sha": result["sha"], "revision": package["revision"],
                                                "attempt": package["attempt"], "runId": record["runId"],
                                                "basis": "independent-git-readback"})
            elif result["outcome"] == "passed":
                repo = self.workspace(package_id, package["attempt"])
                require(result.get("sha") == package.get("candidate") == git(repo, "rev-parse", "HEAD")
                        and result.get("checks") == dict.fromkeys(package["acceptance"], True)
                        and result.get("digest") == digest({"request": request, "sha": result["sha"],
                                                            "checks": result["checks"]}),
                        "stale_evidence", "独立回证必须绑定当前 SHA、判据和签发摘要")
                check_candidate(repo, request, result["sha"])
                transition(package, state_version, "ACCEPTED",
                           evidence={**result, "runId": record["runId"], "environment": "local-synthetic",
                                     "workspaceRef": package["workspaceRef"], "projectRef": package["projectRef"],
                                     "issueRef": package["issueRef"], "baseSha": package["baseSha"],
                                     "runtime": package["runtime"], "acceptanceDigest": digest(package["acceptance"])})
            elif (package["attempt"] < package["budget"]["attempts"]
                  and package["reworks"] < package["budget"]["reworks"]
                  and package["redispatches"] < package["budget"]["redispatches"]):
                transition(package, state_version, "READY", attempt=package["attempt"] + 1,
                           reworks=package["reworks"] + 1, redispatches=package["redispatches"] + 1,
                           candidate=None, dependencyProof=None)
            else:
                transition(package, state_version, "FAILED", reason="review_budget_exhausted")
            return True

    def tick(self, package_id, execute=True, defect=False):
        reserved = self._reserve(package_id)
        if not reserved:
            return False
        key, request, _, candidate = reserved
        record = self._send_or_lookup(package_id, key, request, self.transport)
        if record is None:
            return False
        if record["status"] == "queued" and execute:
            record = self.execute_queued(package_id, request["role"], defect)
        return self._consume(package_id, key, request, record) if record else False

    def execute_queued(self, package_id, role, defect=False):
        # 运行槽与状态锁分开，取消可提交，已开始角色只触碰合成工作区。
        with lock(self.store.path / ".worker.lock"):
            with self.store.transaction() as data:
                package = data["packages"][package_id]
                expected = {"developer": "DEVELOPING", "reviewer": "VERIFYING"}[role]
                if (package["status"] != expected or data["stop"] or self.store.globally_stopped()
                        or self.clock() >= package["deadline"]):
                    return None
                key, request = self._action(package, role)
                record = self.transport.lookup(key)
                if not record or record["status"] != "queued":
                    return record
                candidate = package.get("candidate")
            require(load_synthetic_standard(self.config) == request.get("standardsRef"),
                    "skill_digest_mismatch", "执行时发现的规范与已固定工作包不符")
            repo, _ = prepare(self.workspace(package_id, request["attempt"]))
            result = run_role(repo, request, candidate, inject_defect=defect and request["attempt"] == 1)
            return self.transport.finish(key, result)

    def observe(self, package_id, *, execute=True, once=False, defect=False, sleep=time.sleep):
        # 同一项目只运行一个观察者；它不持有多轮状态锁，停止/取消可独立提交。
        try:
            with lock(self.store.path / ".observer.lock", blocking=False):
                return self._observe(package_id, execute, once, defect, sleep)
        except BlockingIOError as error:
            raise EnterpriseError("observer_busy", "项目已有观察者") from error

    def _observe(self, package_id, execute, once, defect, sleep):
        delay_count = 0
        while True:
            try:
                progress = self.tick(package_id, execute, defect)
            except EnterpriseError as error:
                if error.code not in {"dependency_unmet", "stale_result", "stale_evidence",
                                      "evidence_denied", "action_conflict", "state_conflict",
                                      "skill_digest_mismatch", "skill_runtime_pending", "skill_missing"}:
                    raise
                with self.store.transaction() as data:
                    package = data["packages"][package_id]
                    if package["status"] not in TERMINAL:
                        transition(package, package["stateVersion"], "BLOCKED", reason=error.code)
                return package
            with self.store.transaction() as data:
                package = data["packages"][package_id]
                if once or package["status"] in TERMINAL or data["stop"] or self.store.globally_stopped():
                    return package
                if not progress:
                    package["polls"] += 1
                else:
                    delay_count = 0
            if not progress:
                delay_count += 1
                delay = package["budget"]["pollSeconds"] * (2 ** min(delay_count - 1, 6))
                sleep(max(0, min(60, delay, package["deadline"] - self.clock())))

    def cancel(self, package_id, expected=None):
        with self.store.transaction() as data:
            package = data["packages"][package_id]
            if package["status"] not in TERMINAL:
                transition(package, package["stateVersion"] if expected is None else expected, "CANCELLED")
            return package
