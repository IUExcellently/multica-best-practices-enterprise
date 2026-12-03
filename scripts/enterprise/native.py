"""经批准的原生指派适配边界，本地入口不会构造真实授权。"""
import json
import re
import subprocess
from dataclasses import dataclass

from .contract import EnterpriseError, digest, require
from .figma_inspection import (development_evidence, inspection_evidence, inspection_incomplete,
                               regression_evidence, repair_findings)
from .figma_workflow import INSPECTION_SKILL, SKILL, design_task, pending_visual_defects, run_capability, visual_evidence
from .platform import MulticaReadProvider
from .providers import resolve

ISSUE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,63}")
UUID = re.compile(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")
SHA = re.compile(r"(?:[a-f0-9]{40}|[a-f0-9]{64})")
DIGEST = re.compile(r"[a-f0-9]{64}")
PLATFORM_VERSION = re.compile(r"\d+\.\d+\.\d+(?:[-+][a-zA-Z0-9.-]+)?")
STARTERS = {"development", "bug-fix", "refactor", "investigate", "knowledge"}
SURFACES = {"frontend", "backend", "interface", "interaction", "docs", "deployment"}
REFERENCES = {"prd", "technicalDesign", "interactionDesign", "interfaceContract"}
AUTH_ERROR = re.compile(r"authentication required|not authenticated|sign[- ]?in required|token (?:has )?expired", re.I)
TEMPORARY_ERROR = re.compile(r"temporary_unavailable|temporarily unavailable|connection reset|worker disconnected", re.I)


@dataclass(frozen=True)
class DispatchGrant:
    issue_ref: str
    assignee_id: str
    workspace_ref: str
    action_key: str
    verification_ref: str
    approval_ref: str


class MulticaNativeProvider(MulticaReadProvider):
    def assign_once(self, grant, request):
        require(grant and grant.approval_ref and grant.verification_ref
                and grant.action_key == request.get("actionKey")
                and grant.issue_ref == request.get("issueRef")
                and grant.workspace_ref == request.get("workspaceRef")
                and ISSUE_ID.fullmatch(grant.issue_ref)
                and UUID.fullmatch(grant.assignee_id)
                and UUID.fullmatch(grant.workspace_ref),
                "permission_denied", "原生指派缺少作用域绑定授权或实测引用")
        command = [self.cli, "--workspace-id", grant.workspace_ref, "issue", "assign", grant.issue_ref,
                   "--to-id", grant.assignee_id, "--output", "json"]
        try:
            result = subprocess.run(command, capture_output=True, text=True, timeout=8, check=False)
            if result.returncode != 0:
                raise EnterpriseError("unknown_outcome", "原生指派退出非零，必须回读")
            if not isinstance(json.loads(result.stdout), dict):
                raise ValueError
        except (subprocess.TimeoutExpired, OSError, ValueError) as error:
            raise EnterpriseError("unknown_outcome", "原生指派终局未知，不得自动重放") from error
        return {"outcome": "accepted", "actionKey": grant.action_key, "authority": "multica-cli"}


def workflow_plan(facts):
    """从已核对的需求事实生成阶段建议，原生派发仍由 Leader 负责。"""
    issue, revision = facts.get("issueRef"), facts.get("revision")
    require(facts.get("ownership") == "native", "scope_denied", "只为确认归属的 Native 父任务分诊")
    require(isinstance(issue, str) and ISSUE_ID.fullmatch(issue) and type(revision) is int and revision >= 1,
            "invalid_input", "Native 父任务或需求版本无效")
    scope = facts.get("scope")
    require(isinstance(scope, list) and scope and all(isinstance(item, str) and item in SURFACES for item in scope),
            "invalid_input", "请填写实际影响面")
    risk, intent = facts.get("risk"), facts.get("intent")
    require(risk in ("low", "medium", "high") and isinstance(intent, str) and intent in STARTERS,
            "invalid_input", "请填写已核对的风险和需求类型")
    references = facts.get("references", {})
    require(isinstance(references, dict) and references.keys() <= REFERENCES
            and all(isinstance(ref, str) and ref.strip() for ref in references.values()),
            "invalid_input", "只登记已读且当前适用的资料引用")
    if intent == "knowledge":
        require(set(scope) == {"docs"} and facts.get("roleProfile", "company") == "company",
                "invalid_input", "知识维护需限定在获准的独立知识仓范围")
        stages = [("knowledge-scope", "leader", [], "knowledge-scope-approval"),
                  ("knowledge-maintenance", "knowledge-admin", ["knowledge-scope"], "knowledge-quality"),
                  ("knowledge-handover", "leader", ["knowledge-maintenance"], "knowledge-evidence")]
        return {"issueRef": issue, "revision": revision, "starter": None, "mode": "on-demand", "references": references,
                "stages": [{"stage": stage, "role": role, "requires": needs, "gate": gate, "candidateEvidence": False}
                           for stage, role, needs, gate in stages]}
    scope = set(scope)
    visual_only = facts.get("visualOnly") is True
    visual = (design_task(facts.get("designSources", []), frontend=True)
              if scope & {"frontend", "interaction"} or visual_only else {"state": "not-requested"})
    figma = visual["state"] != "not-requested"
    visual_only = figma and visual_only
    if figma and intent != "investigate":
        scope.add("frontend")
    combined = {"frontend", "backend"} <= scope
    interface = "interface" in scope or combined
    if risk == "high" or "deployment" in scope:
        mode = "full-lifecycle"
    elif risk == "medium" or interface or "backend" in scope or intent == "refactor" or figma:
        mode = "standard"
    else:
        mode = "fast-track"
    default_starter = {"fast-track": "bug-fix", "standard": "software-development",
                       "full-lifecycle": "software-development-professional"}
    starter = intent if intent != "development" else default_starter[mode]
    if intent == "development" and mode == "fast-track":
        starter = "software-development"
    if intent == "bug-fix" and mode != "fast-track":
        starter = default_starter[mode]
    profile = facts.get("roleProfile", "company")
    require(profile == "company" or profile == "pilot" and mode == "fast-track" and intent != "investigate",
            "invalid_input", "三人试点仅支持非调查类 Fast Track")
    professional = starter == "software-development-professional"
    stages = []

    def add(stage, role, needs=(), gate=None, candidate=False):
        stages.append({"stage": stage, "role": role, "requires": list(needs),
                       "gate": gate, "candidateEvidence": candidate})
        return stage

    def use(stage, key, role, needs):
        return add(stage, "leader" if key in references else role, needs)

    if intent == "investigate":
        investigation = [add("investigate-" + surface, surface + "-developer", gate="read-only")
                         for surface in ("frontend", "backend") if surface in scope]
        add("evidence-report", "leader", investigation or [add("investigate", "tester", gate="read-only")])
        return {"issueRef": issue, "revision": revision, "starter": starter, "mode": mode,
                "references": references, "stages": stages}
    focused_ui = figma and scope <= {"frontend", "interaction", "docs"} and mode != "full-lifecycle"
    needs_pm = not focused_ui and mode != "fast-track" and starter.startswith("software-development")
    prd = use("requirements", "prd", "product-manager" if needs_pm else "leader", ())
    prd_check = add("requirements-review", "product-reviewer", (prd,), "G1") if professional else prd
    kickoff = add("kickoff", "leader", (prd_check,), "G0/E0/G1")
    design = use("technical-design", "technicalDesign",
                 "leader" if mode == "fast-track" or focused_ui else "architect", (kickoff,))
    designs = [add("architecture-review", "arch-reviewer", (design,), "G2") if professional else design]
    if "interaction" in scope and not figma:
        interaction = use("interaction-design", "interactionDesign",
                          "designer" if profile == "company" and starter.startswith("software-development")
                          else "leader", (kickoff,))
        designs.append(add("interaction-review", "design-reviewer", (interaction,), "G2")
                       if professional else interaction)
    design_gate = add("design-ready", "leader", designs, "G2")
    figma_gate = add("figma-readiness", "frontend-developer", (design_gate,)) if figma and not visual_only else None
    implementation_needs = [design_gate]
    if interface or "backend" in scope:
        contract = use("interface-contract", "interfaceContract", "backend-developer", (design_gate,))
        implementation_needs.append(add("interface-ready", "leader", (contract,), "G3"))
    test_design = add("test-design", "tester", (design_gate,), "T1") if mode != "fast-track" else None
    writers = [name + "-developer" for name in ("frontend", "backend") if name in scope]
    if interface and "backend-developer" not in writers:
        writers.append("backend-developer")
    if profile == "pilot":
        writers = ["developer"]
    elif visual_only:
        writers = []
    elif not writers and "docs" in scope:
        writers = ["frontend-developer" if starter == "bug-fix" else "architect"]
    implementations = [add("implement-" + role, role, [*implementation_needs, figma_gate]
                           if figma_gate and role == "frontend-developer" else implementation_needs)
                       for role in writers if role != "leader"]
    candidate_needs = implementations or implementation_needs
    if test_design:
        candidate_needs = [*candidate_needs, test_design]
    ready = add("candidate", "leader", candidate_needs, "G4", candidate=True)
    inspection = add("visual-qa", "tester", (ready,), "G7", True) if figma else None
    reviews = [add("code-review-" + role, role, (ready,), "G4", True)
               for role in ("frontend-reviewer", "backend-reviewer")
               if professional and role.replace("-reviewer", "-developer") in writers]
    document_reviewer = "test-reviewer" if professional else "reviewer"
    if not reviews:
        reviews = [add("independent-review", document_reviewer, (ready,), "G4", True)]
    tests_need = reviews
    if test_design:
        tests_need = [add("coverage", "tester", reviews, "T2", True)]
    if "deployment" in scope:
        merge = add("merge-readback", "leader", tests_need, "G5", True)
        tests_need = [add("deployment-readback", "devops", (merge,), "G6", True)]
    quality_role = "reviewer" if mode == "fast-track" else "tester"
    if interface:
        tests_need = [add("integration", quality_role, tests_need, "T3", True)]
    functional = add("functional-test", quality_role, tests_need, "G7", True)
    regression = add("regression", quality_role, (functional,), "G7", True)
    delivery_needs = [regression, inspection] if inspection else [regression]
    if professional:
        delivery_needs = [add("test-review", "test-reviewer", delivery_needs, "G7", True)]
    document = add("delivery-document", "leader", delivery_needs, candidate=True)
    checked = add("document-review", document_reviewer, (document,), candidate=True)
    add("handover", "leader", (checked,), "G8", True)
    result = {"issueRef": issue, "revision": revision, "starter": starter, "mode": mode,
              "references": references, "stages": stages}
    if figma:
        result["designHandoff"] = visual
        result["visualOnly"] = visual_only
        for row in stages:
            if row["stage"] in {"implement-frontend-developer", "visual-qa"}:
                row["skill"] = SKILL if row["stage"] == "implement-frontend-developer" else INSPECTION_SKILL
    return result


def classify_run(run, checkpoint):
    """根据具体 Run 和可核实工作树状态判定是否继续同一任务。"""
    status = run.get("status")
    if status == "cancelled":
        return "cancelled"
    error = run.get("error")
    message = str(error) if isinstance(error, (str, dict)) else ""
    if status == "failed" and AUTH_ERROR.search(message):
        return "authentication_required"
    if status not in {"completed", "failed"} or checkpoint.get("effectsKnown") is not True:
        return "unknown"
    if checkpoint.get("resultConfirmed") is True:
        return "passed"
    if (checkpoint.get("safeResume") is True and
            (status == "completed" or TEMPORARY_ERROR.search(message))):
        return "temporary_failure"
    return "unknown"


def affected_stages(plan, owner):
    affected = {owner}
    for stage in plan["stages"]:
        if affected.intersection(stage["requires"]):
            affected.add(stage["stage"])
    return [stage["stage"] for stage in plan["stages"] if stage["stage"] in affected]


def visual_gate(plan, data, stage, child, terminal):
    design = plan.get("designHandoff")
    if not design:
        return None
    if stage == "figma-readiness":
        binding = data.get("figmaBinding", {})
        if binding.get("agent") != child.get("actorId"):
            return "figma-run-unverified"
        report = run_capability(binding, child.get("figmaEvidence"), design)
        if report["state"] != "ready":
            return "figma-" + report["state"]
        return None
    candidate = data.get("candidateSha")
    if stage == "implement-frontend-developer" and terminal == "passed":
        if not development_evidence(design, child.get("developmentEvidence"), child.get("candidateSha"),
                                    child.get("actorId"), child.get("terminalRunId")):
            return "figma-development-evidence-unverified"
    if stage == "visual-qa":
        proof = child.get("visualEvidence")
        if not visual_evidence(design, proof, candidate, child.get("actorId")) or not inspection_evidence(design, proof):
            return "visual-evidence-unverified"
        if not plan["visualOnly"] and proof["baselineDigest"] != data["verifiedDevelopment"]["baselineDigest"]:
            return "visual-design-baseline-mismatch"
        if data["attempt"] and not regression_evidence(proof, data.get("previousInspection"), candidate):
            return "visual-regression-evidence-unverified"
        if pending_visual_defects(proof) != (terminal == "defect"):
            return "visual-defect-status-mismatch"
        if terminal == "passed" and inspection_incomplete(proof):
            return "visual-inspection-incomplete"
    if stage in {"delivery-document", "document-review", "handover"}:
        proof, actor = data.get("verifiedVisual"), data.get("visualActorId")
        developers = data.get("developerActorIds")
        if (not actor or not isinstance(developers, list) or not developers or actor in developers
                or not visual_evidence(design, proof, candidate, actor) or not inspection_evidence(design, proof)
                or pending_visual_defects(proof) or inspection_incomplete(proof)
                or (not plan["visualOnly"] and (not development_evidence(
                    design, data.get("verifiedDevelopment"), candidate, data.get("frontendActorId"),
                    data.get("frontendRunId"))
                    or proof["baselineDigest"] != data["verifiedDevelopment"]["baselineDigest"]))
                or (data["attempt"] and not regression_evidence(proof, data.get("previousInspection"), candidate))):
            return "visual-delivery-unverified"
    return None


def completion_channel(scope, observed):
    """同一完成条件只从实际核验的原生能力或现有兼容入口中选择。"""
    if not isinstance(observed, dict):
        return {"channel": "unavailable", "reason": "completion-capability-unverified"}
    version = observed.get("version")
    verified = (isinstance(scope, dict) and observed.get("scope") == scope
                and isinstance(version, str) and PLATFORM_VERSION.fullmatch(version)
                and version == observed.get("verifiedVersion") and observed.get("evidenceRef"))
    pending = observed.get("matchingCompatibilityRules")
    if not verified or type(pending) is not int or pending < 0:
        return {"channel": "unavailable", "reason": "completion-capability-unverified"}
    reason = observed.get("reason")
    native = observed.get("nativeSupported")
    eligible = {"native": native is True and reason is None,
                "autonomous_fallback": observed.get("compatibilityVerified") is True
                and observed.get("compatibilityAuthorized") is True}
    if native is True and reason is None:
        provider = resolve(eligible)
    elif native is False and reason == "unsupported":
        provider = resolve(eligible, reason)
    else:
        provider = "unavailable"
    if pending > 1 or pending and provider == "native":
        return {"channel": "unavailable", "reason": "duplicate-completion-channel"}
    if provider == "native":
        return {"channel": "native", "action": "reuse-native"}
    if provider == "autonomous_fallback":
        return {"channel": "compatible", "action": "reuse-compatible" if pending else "arm-compatible"}
    return {"channel": "unavailable", "reason": "completion-capability-unverified"}


def verified_document(data, candidate, document):
    review = data.get("documentReview")
    author = data.get("documentAuthorId")
    qa = data.get("qaEvidenceDigest")
    return (isinstance(review, dict) and isinstance(qa, str) and DIGEST.fullmatch(qa)
            and isinstance(author, str) and bool(author) and bool(review.get("reviewerId"))
            and review["reviewerId"] == data.get("documentReviewerId") and review["reviewerId"] != author
            and review.get("outcome") == "passed" and review.get("runId") and review.get("evidenceRef")
            and (review.get("candidateSha"), review.get("documentDigest"), review.get("qaEvidenceDigest"))
            == (candidate, document, qa))


def reconcile_step(data):
    """核对当前阶段的完整回读，为同一子任务给出下一步建议。"""
    plan = workflow_plan(data["facts"])
    stage = next((row for row in plan["stages"] if row["stage"] == data.get("stage")), None)
    attempt = data.get("attempt")
    require(stage and type(attempt) is int and 0 <= attempt <= 2,
            "invalid_input", "阶段无效或已超过两轮返工预算")
    names = [plan["issueRef"], plan["revision"], stage["stage"], stage["role"], attempt]
    design = plan.get("designHandoff")
    if design:
        names.append(design["designDigest"])
    legacy_key = digest(names)
    stage_name = stage["stage"]
    candidate, document = data.get("candidateSha"), data.get("documentDigest")
    action_key = legacy_key
    targets = sorted((item["fileKey"], item["nodeId"]) for item in (design or {}).get("resources", []))
    if design and stage_name == "visual-qa":
        # 同一设计节点和候选已走查时，Issue 修订或重试次数变化也不能重复派发。
        action_key = digest([plan["issueRef"], stage_name, candidate, targets])
    prior_key = action_key
    scope = data.get("nativeScope")
    needs_document = stage_name in {"document-review", "handover"}
    if scope is not None:
        require(isinstance(scope, dict) and set(scope) == {"workspace", "project", "parent"}
                and all(isinstance(value, str) and UUID.fullmatch(value) for value in scope.values()),
                "invalid_input", "Native 阶段作用域缺少平台身份")
        if stage["candidateEvidence"]:
            # 候选阶段与业务证据绑定，普通 Issue 修订不会导致重复验收。
            phase = [candidate, targets]
            if needs_document:
                phase.extend((document, data.get("qaEvidenceDigest")))
            if stage_name == "delivery-document":
                revision = data.get("documentRevision", 1)
                require(type(revision) is int and 1 <= revision <= 3, "invalid_input", "文档修订超过两轮")
                phase.append(revision)
        else:
            phase = [plan["revision"], attempt]
        action_key = digest([scope, stage_name, stage["role"], phase])
    result = {"stage": stage_name, "role": stage["role"], "attempt": attempt, "actionKey": action_key}

    def decision(action, reason, **details):
        return {**result, "action": action, "reason": reason, **details}

    if data.get("stop") is True:
        return decision("stop", "cancelled-or-stopped")
    if data.get("readbackComplete") is not True or data.get("unknownWrite") is not False:
        return decision("pause", "uncertain-platform-state")
    if scope is not None:
        ownership = data.get("stageOwnership", {})
        if not isinstance(ownership, dict) or ownership.get("scope") != scope:
            return decision("pause", "stage-owner-unverified")
        advanced = ownership.get("advancedActionKeys")
        if not isinstance(advanced, list) or not all(isinstance(key, str) and DIGEST.fullmatch(key) for key in advanced):
            return decision("pause", "stage-advancement-unverified")
        if action_key in advanced:
            return decision("noop", "stage-already-advanced")
        current = ownership.get("currentRun")
        if (not isinstance(current, str) or not current or not ownership.get("exclusiveWriterEvidence")
                or ownership.get("writerRuns") != [current]):
            return decision("wait", "stage-writer-contention")
        if "completionCapability" in data:
            channel = completion_channel(scope, data["completionCapability"])
            if channel["channel"] == "unavailable":
                return decision("pause", channel["reason"])
            result["completionWakeup"] = channel
    dependencies = data.get("passedDependencies", [])
    require(isinstance(dependencies, list), "invalid_input", "阶段依赖需要已核验清单")
    if not all(dependency in dependencies for dependency in stage["requires"]):
        return decision("wait", "dependency-pending")
    if (design and design["state"] != "selected" and
            stage["stage"] in {"figma-readiness", "implement-frontend-developer", "visual-qa"}):
        return decision("pause", "figma-design-reference-incomplete")
    if stage["candidateEvidence"] and (not isinstance(candidate, str) or not SHA.fullmatch(candidate)):
        return decision("pause", "candidate-not-confirmed")
    if needs_document and (not isinstance(document, str) or not DIGEST.fullmatch(document)):
        return decision("pause", "document-not-confirmed")
    if scope is not None and needs_document:
        qa = data.get("qaEvidenceDigest")
        if not isinstance(qa, str) or not DIGEST.fullmatch(qa):
            return decision("pause", "document-qa-evidence-unverified")
        if stage_name == "handover" and not verified_document(data, candidate, document):
            return decision("pause", "final-document-review-unverified")
    expected_actor = data.get("expectedActorId")
    if (design and stage_name in {"implement-frontend-developer", "visual-qa"}
            and (not isinstance(expected_actor, str) or not expected_actor.strip())):
        return decision("pause", "figma-assignee-unverified")
    if design and stage_name == "visual-qa":
        developer = data.get("frontendActorId")
        if not plan["visualOnly"] and (not development_evidence(
                design, data.get("verifiedDevelopment"), candidate, developer, data.get("frontendRunId"))
                                       or developer == expected_actor):
            return decision("pause", "figma-development-evidence-unverified")
        if attempt and (not isinstance(data.get("previousInspection"), dict)
                        or data["previousInspection"].get("candidateSha") == candidate):
            return decision("pause", "visual-rework-candidate-unverified")
    if design and stage["stage"] in {"delivery-document", "document-review", "handover"}:
        if reason := visual_gate(plan, data, stage["stage"], {}, "passed"):
            return decision("pause", reason)
    children = data.get("children")
    require(isinstance(children, list) and all(isinstance(row, dict) for row in children),
            "invalid_input", "需要回读有效子任务列表")
    earlier_keys = {prior_key, legacy_key} - {action_key}
    matches = [row for row in children if row.get("actionKey") == action_key
               or (row.get("actionKey") in earlier_keys and row.get("candidateSha") == candidate
                   and (scope is None or not needs_document or row.get("documentDigest") == document))]
    if scope is not None and stage["candidateEvidence"] and stage_name not in {"visual-qa", "delivery-document"}:
        for row in children:
            if row in matches or row.get("stage") != stage_name or row.get("state") in {"cancelled", "canceled"}:
                continue
            if row.get("state") == "backlog" and row.get("candidateSha") in (None, candidate):
                if row.get("candidateSha") is None or not needs_document or row.get("documentDigest") in (None, document):
                    matches.append(row)
            elif row.get("candidateSha") == candidate and (not needs_document or row.get("documentDigest") == document):
                matches.append(row)
    if design and stage_name == "visual-qa":
        for row in children:
            waiting = scope is not None and row.get("state") == "backlog" and row.get("candidateSha") is None
            if (row in matches or row.get("stage") != stage_name
                    or not waiting and row.get("candidateSha") != candidate):
                continue
            known = row.get("inspectionTargets")
            if not isinstance(known, list) or not known or not all(
                    isinstance(item, list) and len(item) == 2 and all(isinstance(value, str) for value in item)
                    for item in known):
                return decision("pause", "inspection-target-readback-missing")
            overlap = set(map(tuple, known)) & set(targets)
            if overlap and overlap != set(targets):
                return decision("pause", "inspection-target-overlap")
            if overlap:
                matches.append(row)
    if len(matches) > 1:
        return decision("pause", "duplicate-child")
    if not matches:
        if design and stage_name in {"implement-frontend-developer", "visual-qa"}:
            first = design["resources"][0]
            page = next((context.get("page") or context.get("route") or context.get("frame")
                         for context in first["contexts"] if context.get("page") or context.get("route")
                         or context.get("frame")), "目标页面")
            title = (f"【高保真 UI 还原】{page}（{first['nodeId']}）" if stage_name == "implement-frontend-developer"
                     else f"【专项 UI 走查】{page}（{candidate}）")
            inspection_target = {"inspectionTargets": [list(item) for item in targets]} if stage_name == "visual-qa" else {}
            return decision("create-or-run-local", "no-existing-stage", title=title, requiredSkill=stage["skill"],
                            assigneeId=expected_actor, parentIssue=plan["issueRef"], requirementRevision=plan["revision"],
                            references=plan["references"], designHandoff=design, **inspection_target)
        return decision("create-or-run-local", "no-existing-stage")
    child = matches[0]
    if child.get("role") != stage["role"] or child.get("issueRef") != plan["issueRef"]:
        return decision("pause", "child-lineage-mismatch")
    runs = child.get("activeRuns")
    if not isinstance(runs, list):
        return decision("pause", "run-readback-missing")
    if runs:
        return decision("wait", "owned-run-active")
    if scope is not None and child.get("state") == "backlog" and not child.get("terminal"):
        if not child.get("childId") or child.get("actorId") != expected_actor or not expected_actor:
            return decision("pause", "existing-stage-binding-unverified")
        return decision("bind-existing-child", "existing-stage-awaits-activation", childId=child["childId"])
    if stage["candidateEvidence"] and child.get("candidateSha") != candidate:
        return decision("pause", "candidate-evidence-stale")
    checkpoint = child.get("recoveryCheckpoint")
    terminal = child.get("terminal")
    if isinstance(checkpoint, dict) and isinstance(child.get("previousRun"), dict) and terminal != "defect":
        terminal = classify_run(child["previousRun"], checkpoint)
    if terminal in ("authentication_required", "temporary_failure"):
        if terminal == "authentication_required" and data.get("authenticationRestored") is not True:
            return decision("wait", "operator-authentication")
        retry = type(child.get("retries")) is int and child["retries"] == 0 and child.get("previousRunEnded") is True
        if checkpoint is not None:
            retry = retry and checkpoint.get("effectsKnown") is True and checkpoint.get("safeResume") is True
        return decision("retry-same-child" if retry else "pause", terminal)
    if terminal not in ("passed", "defect"):
        return decision("pause", "terminal-result-unverified")
    if needs_document and child.get("documentDigest") != document:
        return decision("pause", "document-evidence-stale")
    if scope is not None and stage_name == "document-review" and child.get("qaEvidenceDigest") != data["qaEvidenceDigest"]:
        return decision("pause", "document-qa-evidence-stale")
    excluded = data.get("excludedActors", [])
    independent = ("review" in stage["stage"] or stage["stage"] in {"integration", "functional-test", "regression", "visual-qa"})
    if (not isinstance(excluded, list) or independent and not excluded or not child.get("evidenceRef")
            or not child.get("actorId") or child["actorId"] in excluded
            or child["actorId"] != data.get("expectedActorId")):
        return decision("pause", "missing-or-nonindependent-evidence")
    if reason := visual_gate(plan, data, stage["stage"], child, terminal):
        return decision("pause", reason)
    if terminal == "defect":
        repair = {}
        if design and stage_name == "visual-qa":
            proof = child["visualEvidence"]
            if attempt >= 2:
                return decision("pause", "visual-rework-budget-exhausted",
                                remainingFindingRefs=[r["ref"] for r in proof["differences"] if r["status"] == "open"])
            authorized, remaining = repair_findings(proof, data.get("visualRepairApproval"), candidate, design["designDigest"])
            if not authorized:
                return decision("wait", "visual-repair-confirmation", remainingFindingRefs=remaining)
            repair = {"authorizedFindingRefs": authorized, "remainingFindingRefs": remaining,
                      "title": f"【UI 走查返工】{proof['captures'][0]['page']}（第 {attempt + 1} 轮）",
                      "currentCandidateSha": candidate, "designHandoff": design}
        by_stage = {item["stage"]: item for item in plan["stages"]}
        pending, prior = list(stage["requires"]), set()
        while pending:
            previous = pending.pop()
            if previous not in prior:
                prior.add(previous)
                pending.extend(by_stage[previous]["requires"])
        owner_stage = "implement-frontend-developer" if stage_name == "visual-qa" else child.get("ownerStage")
        if owner_stage in prior and attempt < 2:
            return decision("rework", "verified-defect", ownerStage=owner_stage, ownerRole=by_stage[owner_stage]["role"],
                            nextAttempt=attempt + 1, revalidate=affected_stages(plan, owner_stage), **repair)
        return decision("pause", "defect-not-routable-or-budget-exhausted")
    if child.get("state") == "done":
        return decision("advance", "evidence-confirmed")
    if child.get("state") == "open":
        return decision("close-existing-child", "evidence-confirmed")
    return decision("pause", "child-state-unverified")
