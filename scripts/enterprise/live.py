"""真实 Fast Track 协调。复用 Store、动作账本以及平台原生调度。"""
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from .contract import EnterpriseError, digest, require
from .live_binding import approved_binding
from .live_delivery import DOCUMENT_FIELDS, PLAN_FIELDS, document, lifecycle_plan, markdown, observations, verify_execution
from .live_install import ROLES, verify_resource
from .live_intake import assignment_source, is_native_requirement
from .live_policy import BUDGET, uuid
from .live_project import native_candidate_config
from .live_runtime import binding, candidate_sha, native_binding, validate_plan, verified_result
from .live_verify import begin_tree, candidate_tree, verify
from .providers import registry
from .storage import lock
from .transport import TERMINAL, choose_unique, read_envelope, write_once

DONE = {"ACCEPTED", "FAILED", "BLOCKED", "CANCELLED"}
RECOVERABLE = {"unknown_outcome", "temporarily_unavailable"}


def capability_registry(config, grant, interface):
    supplied = (grant or {}).get("capabilities", {})
    data = {}
    for key in ("issue.dispatch", "event.consume", "dependency.wait", "event.wakeup", "quality.verify"):
        evidence = supplied.get(key, {})
        state = evidence.get("state")
        known = bool(evidence.get("evidenceRef") and interface.get(key))
        verified = {}
        reason = "unknown"
        if key == "quality.verify" and interface.get(key):
            verified = {"autonomous_fallback": True}
            reason = None
        elif known and state == "verified":
            verified = {"hybrid": True} if key == "dependency.wait" else {"native": True}
            reason = "partial" if key == "dependency.wait" else None
        elif (key == "dependency.wait" and known and state == "unsupported"
              and supplied.get("issue.dispatch", {}).get("state") == "verified"
              and supplied.get("event.consume", {}).get("state") == "verified"
              and interface.get("issue.dispatch") and interface.get("event.consume")):
            verified, reason = {"autonomous_fallback": True}, "unsupported"
        elif known and state in {"permission_denied", "temporarily_unavailable", "unsupported"}:
            reason = state
        data[key] = {"verified": verified, "reason": reason, "source": evidence.get("evidenceRef") or "unknown",
                     "nativeSupported": True if known and state == "verified" else False if reason == "unsupported" else "unknown"}
    return registry(data, {"kind": "multica", "scopeDigest": digest(config)})


class LiveCoordinator:
    def __init__(self, store, config, remote, grant, capabilities, clock=time.time):
        self.store, self.config, self.remote = store, config, remote
        self.grant, self.capabilities, self.clock = grant, capabilities, clock
        self.budget = {**BUDGET, **config.get("budget", {})}
        self.config_digest = digest(config)

    def ensure_permission(self, operation):
        require(operation in self.grant["operations"] and
                datetime.fromisoformat(self.grant["expiresAt"]) > datetime.now(timezone.utc),
                "permission_denied", "试点操作不在有效批次授权")

    def ensure_project_execution(self):
        if "projectResource" not in self.config:
            return
        approved = self.grant.get("capabilities", {})
        require(self.config.get("trustedVerifier"), "capability_unverified", "真实生命周期缺独立动态验收入口")
        required = ("project.execution", "runtime.isolation", "quality.independent-runner")
        if self.grant.get("spendingPolicy", "capped") != "unlimited":
            required += ("cost.limit",)
        for key in required:
            proof = approved.get(key, {})
            require(proof.get("state") == "verified" and proof.get("evidenceRef"),
                    "capability_unverified", f"真实 Project 缺当前执行环境证据：{key}")

    def resources(self):
        data = self.store.read()
        require(data.get("liveInstallHealthy") == self.config_digest, "install_incomplete", "试点未完成装配回读")
        records = data["liveInstall"]
        agents = {role: records[role]["id"] for role in ROLES}
        require(len(set(agents.values())) == len(ROLES), "scope_denied", "独立角色身份不符")
        return agents

    def parent_allowed(self, issue_id, ingress=None):
        return (issue_id in self.grant.get("parentIssues", []) or (
            ingress == "assignment" and self.config.get("assignmentIntake") is not None
            and self.grant.get("projectAssignmentIntake") is True))

    def submit(self, issue_id, case, ingress=None):
        self.ensure_permission("dispatch")
        self.ensure_permission("delivery")
        require(self.parent_allowed(issue_id, ingress), "permission_denied", "父 Issue 未列入批次授权")
        self.remote.project()
        issue = self.remote.issue(uuid(issue_id))
        require(case in self.config["checks"], "scope_denied", "用例未获准")
        requirement = issue.get("description")
        require(not is_native_requirement(requirement), "scope_denied", "原生研发任务由 Multica 原生入口处理")
        require(isinstance(requirement, str) and 1 <= len(requirement) <= 8000 and not issue.get("parent_issue_id")
                and issue.get("status") not in {"done", "cancelled"},
                "invalid_requirement", "需要包含自然语言需求的试点父 Issue")
        selected = {key: self.capabilities[key]["selectedProvider"] for key in self.capabilities}
        require(selected.get("issue.dispatch") == "native" and selected.get("event.consume") == "native"
                and selected.get("dependency.wait") in {"hybrid", "autonomous_fallback"}
                and selected.get("quality.verify") == "autonomous_fallback",
                "capability_unverified", "目标作用域缺已验证的基础接口或依赖执行路径")
        require(self.grant.get("modelRunConfirmed") is True, "permission_denied",
                "用户尚未确认模型账户和预算可用于真实试点")
        self.ensure_project_execution()
        agents = self.resources()
        verified = self.store.read().get("liveBindings", {})
        require(set(verified) == set(ROLES), "install_incomplete", "三个角色均须重新验证实际绑定")
        mode = self.store.read().get("liveInitProgress", {}).get("mode")
        for role, observed in verified.items():
            approved_binding(self.grant, role, {**observed, "agentId": agents[role] if mode != "automatic" else None})
        context = self.remote.project_context() if "projectResource" in self.config else None
        key = digest([self.config_digest, issue_id])[:24]
        data = self.store.read()
        previous = data.get("livePackages", {}).get(key)
        if previous:
            require(previous["requirementDigest"] == digest(requirement) and previous["case"] == case,
                    "revision_conflict", "在途需求或验收用例已变化")
            return previous
        base_sha = (data.get("assignmentBaseline") if ingress == "assignment" else None) or self.config["baseSha"]
        if ingress == "assignment":
            status, source = assignment_source(self.remote, issue, agents["leader"], verified["leader"]["runtimeId"],
                                               base_sha, self.grant.get("assignmentRecoveries", {}).get(issue_id))
            require(source is not None and not self.remote.has_children(issue_id), "state_conflict",
                    "原始需求尚未完成交接，或已有子任务需要对账")
        else:
            source = None
        baseline = begin_tree({**self.config, "baseSha": base_sha})
        with self.store.transaction() as data:
            self._active(data)
            packages = data.setdefault("livePackages", {})
            require(key not in packages and (ingress != "assignment" or
                    (data.get("assignmentBaseline") or self.config["baseSha"]) == base_sha),
                    "state_conflict", "分配已接管或基线已更新")
            require(not any(p["status"] not in DONE for p in packages.values()),
                    "observer_busy", "同一隔离试点仓仅允许一个活动工作包")
            package = {"id": key, "issue": issue_id, "case": case, "requirement": requirement,
                       "requirementDigest": digest(requirement), "revision": 1, "stateVersion": 0,
                       "ingress": ingress, "baseSha": base_sha, "assignmentSource": source,
                       "attempt": 1, "status": "LEADER", "checks": self.config["checks"][case],
                       "bindings": selected, "capabilityFingerprint": self.capabilities["issue.dispatch"]["fingerprint"],
                       "configDigest": self.config_digest, "agents": agents, "roleBindings": verified, "roles": {}, "observations": 0,
                       "projectContext": context, "directoryBaseline": baseline,
                       "started": self.clock(), "stageStarted": self.clock(), "budget": self.budget}
            packages[key] = package
            return package

    def _active(self, data):
        require(not data["stop"] and not self.store.globally_stopped(), "stopped", "真实编排已停止")

    def _update(self, package, status=None, **fields):
        with self.store.transaction() as data:
            current = data["livePackages"][package["id"]]
            require(current["stateVersion"] == package["stateVersion"], "state_conflict", "工作包 CAS 冲突")
            if status != "CANCELLED":
                self._active(data)
            if status is not None and status != current["status"]:
                current.update(status=status, stageStarted=self.clock())
            current.update(stateVersion=current["stateVersion"] + 1, **fields)
            if status == "ACCEPTED" and current.get("ingress") == "assignment":
                data["assignmentBaseline"] = current["candidateSha"]
            return current

    def get(self, package_id):
        package = self.store.read().get("livePackages", {}).get(package_id)
        require(not package or self.parent_allowed(package["issue"], package.get("ingress")),
                "permission_denied", "不能接管授权外的父 Issue")
        require(package and package["configDigest"] == self.config_digest, "not_found", "试点工作包不存在或配置已变化")
        return package

    def _role_request(self, package, stage):
        role = {"delivery_draft": "leader", "delivery_review": "reviewer"}.get(stage, stage)
        spec = package["roleBindings"][role]
        agent_id = package["agents"][role]
        identity = [package["id"], package["revision"], package["attempt"], stage]
        if stage in {"delivery_draft", "delivery_review"}:
            identity.append(package.get("documentAttempt", 1))
        key = digest(identity)
        action = self.store.read().get("liveActions", {}).get(key, {})
        if action.get("phase") in {"sent", "confirmed"}:
            # 平台在途 Run 已绑定旧 Runtime，回读时不使用 Agent 后续选择。
            runtime = {"id": spec["runtimeId"], "type": spec["runtime"], "configuredModel": spec["model"]}
        else:
            runtime = native_binding(self.remote, spec)
            current_agent = self.remote.call("agent", "get", uuid(agent_id))
            require(isinstance(current_agent, dict) and current_agent.get("id") == agent_id,
                    "scope_denied", "角色 Agent 读取失败")
            pinned = dict(package["roleBindings"])
            if self.store.read().get("liveInitProgress", {}).get("mode") != "automatic":
                pinned[role] = {**spec, "agentId": agent_id}
            pinned_config = {**self.config, "roles": pinned}
            verify_resource(current_agent, {"kind": "agent", "role": role}, pinned_config, package["agents"])
        expected = binding(self.config, package, role, runtime, key)
        payload = {"binding": expected, "requirement": package["requirement"],
                   "approvedPaths": self.config["allowedPaths"], "checkIds": package["checks"],
                   "workPackage": package.get("plan"), "candidateSha": package.get("candidateSha"),
                   "priorReview": package.get("priorReview"), "stage": stage}
        if stage == "leader":
            payload["designFields"] = list(PLAN_FIELDS)
        if stage == "reviewer":
            payload["verificationIds"] = self.config.get("verificationIds", package["checks"])
        if stage in {"delivery_draft", "delivery_review"}:
            payload["verification"] = package["verification"]
            payload["evidenceDigest"] = digest([package["evidence"], package["verification"]])
            payload["documentFields"] = list(DOCUMENT_FIELDS)
            payload["deliveryDocument"] = package.get("deliveryDocument")
            payload["documentDigest"] = digest(package["deliveryDocument"]) if package.get("deliveryDocument") else None
            payload["priorDocumentReview"] = package.get("priorDocumentReview")
        if package.get("projectContext"):
            context = package["projectContext"]
            local_changes = role == "developer"
            payload["projectContext"] = {**context, "permissions": {
                "writeProjectFiles": local_changes, "localGitBranch": local_changes and bool(context["git"]),
                "localGitCommit": local_changes and bool(context["git"]), "gitPush": False, "changeGitRemote": False,
            }}
        if role == "reviewer" and self.config.get("nativeWorktree"):
            payload["candidateInspection"] = {
                "mode": "git-object", "baseSha": package.get("baseSha", self.config["baseSha"]), "sha": package["candidateSha"],
                "instructions": "使用 git diff 和 git show 只读检查指定提交。Reviewer 的 HEAD 可以是独立检出，无需切换分支。",
            }
        request = {"operation": "issue", "parent": package["issue"], "title": "Enterprise-" + key[:32],
                   "agent": package["agents"][role], "envelope": payload}
        if stage == "reviewer" and package["bindings"]["dependency.wait"] == "hybrid":
            request["blocker"] = package["roles"]["developer"]["issueId"]
        return key, runtime, expected, request

    def _role(self, package, role):
        key, runtime, expected, request = self._role_request(package, role)
        receipt = write_once(self.store, key, request, lambda: self.remote.dispatch(request),
                             lambda: self.remote.lookup(request), limit=self.grant["limits"]["issues"])
        # 每次推进重新读取 scoped Issue。缓存的已确认动作只提供稳定 ID。
        child = self.remote.issue(receipt["id"])
        require(child.get("title") == request["title"] and child.get("assignee_id") == request["agent"]
                and child.get("parent_issue_id") == request["parent"] and
                digest(read_envelope(child)) == digest(request["envelope"]),
                "state_conflict", "角色 Issue 的工作包或派发身份已变化")
        run = self.remote.read_run(child["id"], request["agent"])
        if not run or run.status not in TERMINAL:
            if run and run.runtime_id:
                require(run.runtime_id == runtime["id"], "scope_denied", "运行中的 Runtime 与授权不一致")
            return None
        require(run.status == "completed", "run_failed", "前置角色失败或取消")
        return verified_result(self.remote.comments(child["id"]), run, expected, runtime)

    def _complete_child(self, child_id, role_key):
        def lookup():
            row = self.remote.issue(child_id)
            return {"id": row["id"]} if row.get("status") == "done" else None
        if lookup():
            return
        write_once(self.store, digest([role_key, "done"]), {"operation": "child-done", "child": child_id},
                   lambda: self.remote.call("issue", "update", child_id, "--status", "done", write=True), lookup)

    def acceptance_config(self, package):
        config = {**self.config, "baseSha": package.get("baseSha", self.config["baseSha"])}
        if not config.get("nativeWorktree"):
            return config
        proof = package["dependencyProof"]
        runtime_config = native_candidate_config(config, proof["runId"])
        require(proof["directory"] == runtime_config["repo"], "stale_evidence", "候选 Run 的 Worktree 已变化")
        return runtime_config

    def _advance(self, package, role, result, receipt):
        roles = {**package["roles"], role: receipt}
        if role == "leader":
            plan = validate_plan(result, self.config["allowedPaths"], package["checks"])
            return self._update(package, "DEVELOPER", plan={**plan, "design": lifecycle_plan(result)}, roles=roles)
        if role == "delivery_draft":
            proof_digest = digest([package["evidence"], package["verification"]])
            content = document(result, package["candidateSha"], proof_digest)
            bundle = {"sha": package["candidateSha"], "evidenceDigest": proof_digest, "sections": content}
            return self._update(package, "DELIVERY_REVIEW", deliveryDocument=bundle, roles=roles)
        if role == "delivery_review":
            require(candidate_sha(result) == package["candidateSha"]
                    and result.get("documentDigest") == digest(package["deliveryDocument"]),
                    "stale_evidence", "Reviewer 回证必须绑定同一份成品文档及候选提交")
            if result["outcome"] != "passed":
                turn = package.get("documentAttempt", 1)
                reworks_used = (package["attempt"] - 1) + (turn - 1)
                if reworks_used < self.budget["reworks"]:
                    return self._update(package, "DELIVERY_DRAFT", documentAttempt=turn + 1,
                                        priorDocumentReview=str(result.get("summary", ""))[:750], roles=roles)
                return self._update(package, "FAILED", reason="delivery_document_rejected", roles=roles)
            return self._update(package, "DELIVERY", roles=roles)
        if role == "developer":
            require(result["outcome"] == "passed", "dependency_unmet", "Developer 未提供成功回证")
            sha = candidate_sha(result)
            config = native_candidate_config({**self.config, "baseSha": package.get("baseSha", self.config["baseSha"])},
                                             receipt["runId"])
            _, paths = candidate_tree(config, sha, package["plan"]["allowedPaths"], package.get("directoryBaseline"))
            if package["bindings"]["dependency.wait"] == "hybrid":
                self._complete_child(receipt["issueId"], receipt["binding"]["actionKey"])
            return self._update(package, "REVIEWER", roles=roles, candidateSha=sha,
                                dependencyProof={"sha": sha, "paths": paths, "runId": receipt["runId"],
                                                 "directory": config["repo"],
                                                 "revision": package["revision"], "attempt": package["attempt"]})
        sha = candidate_sha(result)
        require(sha == package["candidateSha"], "stale_evidence", "Reviewer 检查的提交不是当前候选")
        proof = verify(self.acceptance_config(package), package, sha)
        require(proof["acceptanceDigest"] == receipt["binding"]["acceptanceDigest"],
                "stale_evidence", "独立验收判据与当前 Run 不匹配")
        checks = observations(result.get("verification"), self.config.get("verificationIds", package["checks"]))
        independent = (verify_execution(self.config, package, Path(self.acceptance_config(package)["repo"]), sha)
                       if self.config.get("trustedVerifier") else checks)
        require(verify(self.acceptance_config(package), package, sha) == proof,
                "stale_evidence", "动态验收后候选提交或路径发生变化")
        if (result["outcome"] != "passed" or not proof["passed"]
                or any(row["status"] != "passed" for row in [*checks.values(), *independent.values()])
                or result.get("checks") != dict.fromkeys(package["checks"], True)):
            if package["attempt"] <= self.budget["reworks"]:
                return self._update(package, "DEVELOPER", attempt=package["attempt"] + 1,
                                    priorReview={"summary": str(result.get("summary", ""))[:600],
                                                 "failedChecks": sorted({k for k, ok in proof["checks"].items() if not ok}
                                                                        | {k for k, row in [*checks.items(), *independent.items()]
                                                                           if row["status"] != "passed"})},
                                    roles={"leader": roles["leader"]}, candidateSha=None, dependencyProof=None)
            return self._update(package, "FAILED", reason="review_budget_exhausted", roles=roles)
        return self._update(package, "DELIVERY_DRAFT", roles=roles, evidence=proof, verification=independent,
                            reviewerVerification=checks)

    def _deliver(self, package):
        self.ensure_permission("delivery")
        current = verify(self.acceptance_config(package), package, package["candidateSha"])
        require(current == package["evidence"] and current["passed"], "stale_evidence", "交付前代码或验收已变化")
        key = digest([package["id"], package["revision"], package["attempt"], "delivery"])
        refs = {role: {k: row[k] for k in ("runId", "issueId", "agentId")} for role, row in package["roles"].items()}
        require("delivery_review" in refs and package.get("deliveryDocument", {}).get("sha") == current["sha"],
                "evidence_denied", "最终成品文档缺独立校对回证")
        summary = ("Enterprise delivery " + key + "\n" + markdown(package)
                   + "\n" + json.dumps({"proof": current, "ref": refs}, ensure_ascii=False))

        def lookup():
            row = choose_unique([c for c in self.remote.comments(package["issue"])
                                 if c.get("content") == summary and not c.get("deleted_at")
                                 and c.get("author_type") == "member"
                                 and c.get("author_id") == self.grant.get("operatorId")])
            return {"id": uuid(row["id"])} if row else None
        def publish():
            require(verify(self.acceptance_config(package), package, package["candidateSha"]) == current,
                    "stale_evidence", "发送边界前工作区或判据已变化")
            return self.remote.comment(package["issue"], summary, key)
        receipt = write_once(self.store, key, {"operation": "delivery", "summaryDigest": digest(summary)},
                             publish, lookup)
        return self._update(package, "ACCEPTED", delivery=receipt)

    def tick(self, package):
        self.ensure_permission("dispatch")
        require(self.grant.get("modelRunConfirmed") is True, "permission_denied", "真实模型运行未获确认")
        self.ensure_project_execution()
        require(set(package.get("roleBindings", {})) == set(ROLES), "install_incomplete", "在途包缺固定绑定")
        parent = self.remote.issue(package["issue"])
        require(digest(parent.get("description")) == package["requirementDigest"] and
                parent.get("status") not in {"cancelled", "done"}, "revision_conflict", "父 Issue 已变更或终止")
        if package.get("ingress") == "assignment":
            _, source = assignment_source(self.remote, parent, package["agents"]["leader"],
                                          package["roleBindings"]["leader"]["runtimeId"], package["baseSha"],
                                          self.grant.get("assignmentRecoveries", {}).get(package["issue"]))
            prior = package.get("assignmentSource") or {"mode": "backlog"}
            require(source == prior, "state_conflict", "父任务负责人或原生 Run 接管证据已变化")
        if "projectResource" in self.config:
            require(package.get("projectContext") == self.remote.project_context(),
                    "scope_denied", "在途工作包的项目目录、远端配置或平台资源已变化")
        if package["status"] == "DELIVERY":
            return self._deliver(package)
        current_bindings = {key: row["selectedProvider"] for key, row in self.capabilities.items()}
        for capability in ("issue.dispatch", "event.consume", "dependency.wait", "quality.verify"):
            require(current_bindings.get(capability) == package["bindings"][capability],
                    "capability_unverified", "在途包能力变化，须对账后再迁移")
        role = package["status"].lower()
        if role == "reviewer":
            proof = package["dependencyProof"]
            require(proof["sha"] == package["candidateSha"] and proof["revision"] == package["revision"]
                    and proof["attempt"] == package["attempt"], "dependency_unmet", "开发证据失效")
            candidate_tree(self.acceptance_config(package), proof["sha"], package["plan"]["allowedPaths"], package.get("directoryBaseline"))
        if role in {"delivery_draft", "delivery_review"}:
            require(verify(self.acceptance_config(package), package, package["candidateSha"]) == package["evidence"],
                    "stale_evidence", "撰写或复核成品文档时的代码与验收已变化")
        result = self._role(package, role)
        return self._advance(package, role, *result) if result else package

    def observe(self, package_id, continuous=False, sleep=time.sleep):
        with lock(self.store.path / ".live-observer.lock", blocking=False):
            return self._observe(package_id, continuous, sleep)

    def _observe(self, package_id, continuous, sleep):
        start = self.clock()
        deadline = start + (self.budget["maxWaitSeconds"] if continuous else self.budget["observeSeconds"])
        self.remote.remaining = lambda: deadline - self.clock()
        errors = 0
        try:
            while self.clock() < deadline:
                p = self.get(package_id)
                if p["status"] in DONE or self.store.read()["stop"] or self.store.globally_stopped():
                    return p
                limit = min(self.budget["runtimeSeconds"], self.budget.get(p["status"].lower() + "Seconds",
                                                                        self.budget["runtimeSeconds"]))
                if (p["observations"] >= self.budget["observations"] or
                        self.clock() - p["started"] >= self.budget["packageSeconds"] or
                        self.clock() - p["stageStarted"] >= limit):
                    return self._update(p, "BLOCKED", reason="execution_or_observation_budget_exhausted")
                p = self._update(p, observations=p["observations"] + 1)
                try:
                    current = self.tick(p)
                    errors = 0
                except EnterpriseError as error:
                    if error.code == "stopped":
                        return self.get(package_id)
                    if error.code not in RECOVERABLE:
                        return self._update(self.get(package_id), "BLOCKED", reason=error.code)
                    current = self._update(self.get(package_id), lastError=error.code)
                    errors += 1
                    if errors > self.budget["apiRetries"]:
                        return current
                if current["status"] == p["status"]:
                    sleep(max(0, min(deadline - self.clock(), 60, self.budget["pollSeconds"] * 2 ** min(errors, 5))))
            return self.get(package_id)
        finally:
            self.remote.remaining = None

    def cancel(self, package_id):
        self.ensure_permission("cancel")
        with lock(self.store.path / ".live-observer.lock", blocking=False):
            package = self.get(package_id)
            if package["status"] in {"ACCEPTED", "FAILED"}:
                return package
            if package["status"] != "CANCELLED":
                package = self._update(package, "CANCELLED", reason="cancel_admitted")
            all_results = []
            for action in self.store.read().get("liveActions", {}).values():
                request = action["request"]
                if (request.get("operation") != "issue" or request.get("parent") != package["issue"]
                        or action["phase"] == "reserved"):
                    continue
                child = self.remote.lookup(request)
                if not child:
                    all_results.append("unknown_issue")
                    continue
                run = self.remote.read_run(child["id"], request["agent"])
                if not run:
                    all_results.append("unknown_run")
                    continue
                if run.status in TERMINAL:
                    all_results.append(run.status)
                    continue
                def lookup():
                    observed = self.remote.read_run(child["id"], request["agent"])
                    require(not observed or observed.run_id == run.run_id, "state_conflict", "取消目标 Run 已改变")
                    return {"status": observed.status} if observed and observed.status in TERMINAL else None
                try:
                    receipt = write_once(self.store, digest(["cancel", run.run_id]),
                        {"operation": "cancel", "run": run.run_id}, lambda: self.remote.cancel(run),
                        lookup, allow_stopped=True)
                    all_results.append(receipt["status"])
                except EnterpriseError as error:
                    if error.code not in RECOVERABLE:
                        raise
                    all_results.append(error.code)
            return self._update(package, "CANCELLED", remoteCancellation=all_results)
