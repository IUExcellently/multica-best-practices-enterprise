import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from datetime import datetime, timedelta, timezone

from scripts.enterprise.contract import EnterpriseError
from scripts.enterprise.figma_inspection import ENVIRONMENT_FIELDS, FINDING_FIELDS
from scripts.enterprise.figma_runtime import apply_setup, host_fingerprint, install_skill, setup_plan
from scripts.enterprise.figma_workflow import (OFFICIAL_MCP, READ_TOOLS, SKILL, VISUAL_SCOPES, delivery_visual,
                                              design_task, run_capability)
from scripts.enterprise.native import reconcile_step, workflow_plan

FILE = "SyntheticFile09"
NODE = "3:18"
SHA = "a" * 40


def resource(kind="parent", text=None, **values):
    return {"kind": kind, "text": text or f"根据设计稿实现页面 https://www.figma.com/design/{FILE}/Example?node-id=3-18",
            **values}


def facts(*sources):
    return {"issueRef": "SYN-7", "revision": 1, "scope": ["frontend", "interaction"], "risk": "low",
            "intent": "development", "ownership": "native", "designSources": list(sources)}


def runtime_context(runtime="codex"):
    binding = {"workspace": "workspace", "project": "project", "agent": "frontend", "runtime": runtime,
               "runtimeId": "runtime", "daemonId": "daemon", "runId": "run", "environment": "agent-execution"}
    snapshot = {"scope": {"workspace": "workspace", "project": "project"},
                "agents": {"frontend": {"runtime_id": "runtime", "runtime_bound": True}},
                "runtimes": {"runtime": {"provider": runtime, "daemon_id": "daemon"}},
                "issues": {"issue": {"project_id": "project"}},
                "runs": {"issue": [{"id": "run", "agent_id": "frontend", "runtime_id": "runtime"}]}}
    evidence = {"authority": "multica-run", "binding": binding, "server": OFFICIAL_MCP, "authMethod": "oauth",
                "oauth": "authenticated", "configuration": "configured", "connected": True,
                "tools": sorted(READ_TOOLS), "runtimeVersion": "1.0.0", "runEvidenceRef": "run-evidence",
                "skill": {"name": SKILL, "revision": "synthetic", "installed": True, "loaded": True, "triggered": True},
                "reads": [{"fileKey": FILE, "nodeId": NODE, "contextRef": "ctx", "screenshotRef": "figma-shot"}],
                "browserEvidenceRef": "browser"}
    return snapshot, binding, evidence


class Recognition(unittest.TestCase):
    def test_link_variants_and_branch_key(self):
        for route in ("design", "file", "proto"):
            source = resource(text=f"UI 实现 https://figma.com/{route}/{FILE}/branch/SyntheticBranch/Example?node-id=3%3A18&t=private")
            design = design_task([source], frontend=True)
            self.assertEqual(design["state"], "selected")
            row = design["resources"][0]
            self.assertEqual((row["fileKey"], row["nodeId"]), ("SyntheticBranch", NODE))
            self.assertNotIn("private", row["url"])

    def test_inherited_and_attachment_coordinates(self):
        result = design_task([resource(text=f"File Key: {FILE}", page="/home"),
                              resource("attachment", "NodeId: 3-18，按设计稿开发", viewports=["1440x900"])], True)
        self.assertEqual(result["resources"][0]["nodeId"], NODE)
        self.assertEqual([r["kind"] for r in result["resources"][0]["contexts"]], ["parent", "attachment"])

    def test_only_intended_task_selects_skill(self):
        for text in ("修复后端分页逻辑", "项目协作文档列出 Figma 和 IDE", "接口取消阻塞 https://[invalid"):
            self.assertEqual(design_task([resource(text=text)], frontend=True)["state"], "not-requested")
        unrelated = resource("attachment", f"工具目录示例 https://figma.com/design/{FILE}/Example?node-id=3-18")
        self.assertEqual(design_task([resource(text="修复前端缓存逻辑"), unrelated], frontend=True)["state"],
                         "not-requested")
        self.assertEqual(design_task([resource("issue", f"https://figma.com/design/{FILE}/Example?node-id=3-18")],
                                     frontend=True)["state"], "selected")
        self.assertEqual(design_task([resource(text="根据 Figma 设计稿还原")], frontend=True)["state"],
                         "needs-design-reference")
        self.assertEqual(design_task([resource(text="按设计稿开发 Node ID 3:18")], frontend=True)["state"],
                         "needs-design-reference")

    def test_complete_design_routes_company_developer_and_qa_without_new_designer(self):
        plan = workflow_plan(facts(resource("attachment")))
        stages = {row["stage"]: row for row in plan["stages"]}
        self.assertNotIn("interaction-design", stages)
        self.assertIn("figma-readiness", stages["implement-frontend-developer"]["requires"])
        self.assertEqual(stages["visual-qa"]["role"], "tester")
        self.assertIn("visual-qa", stages["delivery-document"]["requires"])
        plain = workflow_plan(facts(resource(text="修改页面内部逻辑")))
        self.assertNotIn("designHandoff", plain)

    def test_title_prd_comment_and_explicit_project_reference(self):
        design = design_task([
            resource("title", "1:1 UI 还原用户管理"),
            resource("prd", "Node_ID: 3-18", page="/users"),
            resource("project", f"File Key: {FILE}", reference="当前设计文件"),
            resource("comment", "确认走查要求", acceptance="核对表格"),
            {"kind": "attachment", "readable": False},
        ], frontend=True)
        self.assertEqual(design["state"], "selected")
        self.assertEqual(design["resources"][0]["url"], f"https://www.figma.com/design/{FILE}?node-id=3%3A18")
        self.assertEqual(design["resources"][0]["contexts"][1]["page"], "/users")
        ambiguous = [resource("title", "按设计稿开发 NodeId 3-18"),
                     resource("project", f"File Key: {FILE}"), resource("project", "File Key: AnotherFile99")]
        self.assertEqual(design_task(ambiguous, True)["state"], "needs-design-reference")
        unrelated = facts(resource())
        unrelated["scope"] = ["docs"]
        self.assertNotIn("designHandoff", workflow_plan(unrelated))
        inline = resource("comment", f"按设计稿开发，参考 figma.com/file/{FILE}/Pages?node_id=3-18，按验收视口")
        self.assertEqual(design_task([inline], True)["resources"][0]["nodeId"], NODE)


class Setup(unittest.TestCase):
    def test_scope_and_positive_evidence_needed_to_reuse(self):
        snapshot, binding, proof = runtime_context()
        design = design_task([resource()], True)
        self.assertEqual(setup_plan(snapshot, "frontend")["next"], "verify-agent-run")
        self.assertEqual(setup_plan(snapshot, "frontend", proof, design=design)["next"], "reuse")
        self.assertEqual(run_capability(binding, proof)["state"], "node-verification-pending")
        proof["binding"] = {**binding, "daemonId": "another"}
        self.assertEqual(setup_plan(snapshot, "frontend", proof)["report"]["state"], "run-unverified")

    def test_oauth_expired_resumes_after_recheck_and_qoder_does_not_guess(self):
        snapshot, binding, proof = runtime_context()
        proof["oauth"] = "expired"
        result = setup_plan(snapshot, "frontend", proof)
        self.assertEqual(result["report"]["state"], "oauth-expired")
        self.assertEqual(result["next"], "native-oauth")
        proof["oauth"] = "pending"
        self.assertEqual(setup_plan(snapshot, "frontend", proof)["report"]["state"], "oauth-pending")
        proof["oauth"] = "authenticated"
        self.assertEqual(setup_plan(snapshot, "frontend", proof)["next"], "reuse")
        other, _, evidence = runtime_context("qoder")
        evidence["connected"] = False
        self.assertEqual(setup_plan(other, "frontend", evidence)["next"], "official-figma-oauth-unverified")

    def test_approved_setup_configures_only_missing_official_mcp(self):
        snapshot, binding, proof = runtime_context()
        proof.update(configuration="missing", server=None, hostFingerprint=host_fingerprint("codex", Path.cwd()))
        plan = setup_plan(snapshot, "frontend", proof)
        self.assertEqual(plan["actions"], ["configure-official-mcp"])
        expiry = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()
        approval = {"binding": binding, "planDigest": plan["planDigest"], "actions": plan["actions"],
                    "hostFingerprint": proof["hostFingerprint"], "expiresAt": expiry}
        with patch("scripts.enterprise.figma_runtime.shutil.which", return_value="codex"), \
                patch("scripts.enterprise.figma_runtime.mcp_state", side_effect=["missing", "configured"]), \
                patch("scripts.enterprise.figma_runtime.client_command",
                      return_value=subprocess.CompletedProcess([], 0, "", "")) as command:
            result = apply_setup(plan, proof, None, approval, Path.cwd())
            self.assertEqual(result["next"], "recheck-original-issue-in-runtime")
            self.assertEqual(command.call_args.args[1], ["mcp", "add", "figma", "--url", OFFICIAL_MCP])
        proof["configuration"] = "conflict"
        self.assertEqual(setup_plan(snapshot, "frontend", proof)["actions"], [])

    def test_missing_skill_uses_pinned_source_and_keeps_an_existing_install(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            source, install = root / "source", root / "skills"
            source.mkdir()
            install.mkdir()
            (source / "SKILL.md").write_text("---\nname: figma-ui-restore\n---\nFixture\n")
            for directory in ("steering", "references"):
                (source / directory).mkdir()
                (source / directory / "sample.md").write_text("Fixture\n")
            def git(*args):
                subprocess.run(["git", "-C", str(source), *args], check=True, capture_output=True, timeout=5)

            git("init", "-q")
            git("add", ".")
            git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-qm", "fixture")
            snapshot, _, proof = runtime_context()
            proof.update(skillState="missing", skill={})
            plan = setup_plan(snapshot, "frontend", proof, source)
            self.assertEqual(plan["actions"], ["install-skill"])
            self.assertEqual(install_skill(source, plan["sourceRevision"], install), "installed-reload-required")
            self.assertEqual(install_skill(source, plan["sourceRevision"], install), "reuse")
            self.assertTrue((install / SKILL / "steering" / "sample.md").is_file())
            (install / SKILL / "steering" / "sample.md").write_text("changed")
            with self.assertRaises(EnterpriseError):
                install_skill(source, plan["sourceRevision"], install)

    def test_readiness_requires_skill_trigger_and_exact_node_read(self):
        details = facts(resource())
        data = {"facts": details, "stage": "figma-readiness", "attempt": 0, "readbackComplete": True,
                "unknownWrite": False, "passedDependencies": ["design-ready"], "expectedActorId": "frontend", "children": []}
        _, binding, proof = runtime_context()
        key = reconcile_step(data)["actionKey"]
        data["figmaBinding"] = binding
        data["children"] = [{"actionKey": key, "actorId": "frontend", "role": "frontend-developer",
                             "issueRef": "SYN-7", "activeRuns": [], "evidenceRef": "tool-run",
                             "state": "done", "terminal": "passed", "figmaEvidence": proof}]
        self.assertEqual(reconcile_step(data)["action"], "advance")
        proof["reads"][0]["nodeId"] = "3:19"
        self.assertEqual(reconcile_step(data)["reason"], "figma-verification-pending")
        proof["reads"][0]["nodeId"] = NODE
        proof["skill"]["triggered"] = False
        self.assertEqual(reconcile_step(data)["action"], "pause")


class Quality(unittest.TestCase):
    def development(self, design, candidate=SHA):
        _, binding, run = runtime_context()
        return {"actorId": "frontend", "candidateSha": candidate, "designDigest": design["designDigest"],
                "baselineDigest": "d" * 64, "baselineRef": "baseline", "skillUseRef": "skill-read",
                "launchRef": "launch", "runtimePageRef": "live-page", "functionalEvidenceRef": "tests",
                "changeRef": "diff", "changedPaths": ["src/Home.vue"], "knownDifferences": [], "pending": [],
                "binding": binding, "figmaEvidence": run,
                "captures": [{"fileKey": FILE, "nodeId": NODE, "page": "/home", "viewport": "1440x900",
                              "screenshotRef": "developer-browser-shot"}]}

    def finding(self, proof, status="open", scope="local"):
        finding = {key: "verified" for key in FINDING_FIELDS}
        finding.update(ref="layout-finding", severity="P1", status=status, impactScope=scope,
                       requiresConfirmation=scope != "local")
        proof["differences"] = [finding]
        active = int(status != "fixed")
        proof["captures"][0]["counts"].update(passed=3-active, different=active)
        return finding

    def checkpoint(self):
        details = facts(resource(page="/home", viewports=["1440x900"]))
        design = workflow_plan(details)["designHandoff"]
        data = {"facts": details, "stage": "visual-qa", "attempt": 0, "readbackComplete": True,
                "unknownWrite": False, "passedDependencies": ["candidate"], "candidateSha": SHA,
                "expectedActorId": "qa", "excludedActors": ["frontend"], "children": [],
                "frontendActorId": "frontend", "frontendRunId": "run", "verifiedDevelopment": self.development(design)}
        action = reconcile_step(data)
        proof = {"actorId": "qa", "candidateSha": SHA, "designDigest": design["designDigest"],
                 "baselineSource": "authorized-baseline", "baselineRef": "approved-reference",
                 "baselineDigest": "d" * 64, "environmentRef": "browser", "functionalEvidenceRef": "tests",
                 "captures": [{"fileKey": FILE, "nodeId": NODE, "page": "/home", "viewport": "1440x900",
                               "screenshotRef": "browser-shot", "checks": sorted(VISUAL_SCOPES),
                               "computedStyleRef": "computed", "elementInventoryRef": "inventory",
                               "counts": {"elements": 1, "checked": 3, "passed": 3, "different": 0,
                                          "unverified": 0, "unchecked": 0}}], "differences": [],
                 "inspection": {"skill": "figma-ui-inspection", "skillUseRef": "loaded",
                                "reportRef": "report", "inspectedAt": "2026-12-01T09:00",
                                "environment": {key: "verified" for key in ENVIRONMENT_FIELDS}, "pending": []}}
        child = {"actionKey": action["actionKey"], "actorId": "qa", "role": "tester", "state": "done",
                 "issueRef": "SYN-7", "activeRuns": [], "candidateSha": SHA, "evidenceRef": "qa-run",
                 "terminal": "passed", "visualEvidence": proof}
        data["children"] = [child]
        return data, child, proof, design

    def test_independent_visual_requires_same_candidate_and_authorized_baseline(self):
        data, child, proof, _ = self.checkpoint()
        self.assertEqual(reconcile_step(data)["action"], "advance")
        data["excludedActors"] = ["qa"]
        self.assertEqual(reconcile_step(data)["action"], "pause")
        data["excludedActors"] = ["frontend"]
        proof["candidateSha"] = "b" * 40
        self.assertEqual(reconcile_step(data)["reason"], "visual-evidence-unverified")
        self.assertEqual(child["candidateSha"], SHA)

    def test_visual_defect_reuses_frontend_owner_and_retests_chain(self):
        data, child, proof, design = self.checkpoint()
        self.finding(proof)
        self.assertEqual(reconcile_step(data)["reason"], "visual-defect-status-mismatch")
        child["terminal"] = "defect"
        self.assertEqual(reconcile_step(data)["reason"], "visual-repair-confirmation")
        data["visualRepairApproval"] = {"authorizationRef": "approved-issue-comment", "mode": "auto",
                                        "candidateSha": SHA, "designDigest": design["designDigest"]}
        result = reconcile_step(data)
        self.assertEqual((result["action"], result["ownerRole"], result["nextAttempt"]),
                         ("rework", "frontend-developer", 1))
        self.assertTrue({"functional-test", "regression", "visual-qa", "document-review"} <= set(result["revalidate"]))

    def test_delivery_section_and_handover_reject_stale_or_unresolved_visual(self):
        data, _, proof, design = self.checkpoint()
        self.assertIn("Computed Style", delivery_visual(design, proof, SHA, "qa", require_inspection=True))
        self.finding(proof)
        with self.assertRaises(EnterpriseError):
            delivery_visual(design, proof, SHA, "qa")
        data.update(stage="handover", passedDependencies=["document-review"],
                    documentDigest="c" * 64, verifiedVisual=proof, visualActorId="qa", developerActorIds=["frontend"])
        self.assertEqual(reconcile_step(data)["reason"], "visual-delivery-unverified")
        self.finding(proof, "fixed")
        self.assertEqual(reconcile_step(data)["action"], "create-or-run-local")

    def test_development_handoff_blocks_missing_skill_or_official_read(self):
        data, child, _, design = self.checkpoint()
        data["children"] = []
        qa_task = reconcile_step(data)
        self.assertIn("【专项 UI 走查】", qa_task["title"])
        self.assertEqual(qa_task["assigneeId"], "qa")
        proof = data["verifiedDevelopment"]
        data["frontendRunId"] = "other-run"
        self.assertEqual(reconcile_step(data)["reason"], "figma-development-evidence-unverified")
        data["frontendRunId"] = "run"
        proof["figmaEvidence"]["skill"]["loaded"] = False
        self.assertEqual(reconcile_step(data)["reason"], "figma-development-evidence-unverified")
        proof["figmaEvidence"]["skill"]["loaded"] = True
        proof["figmaEvidence"]["reads"] = []
        self.assertEqual(reconcile_step(data)["reason"], "figma-development-evidence-unverified")
        data.update(stage="implement-frontend-developer", passedDependencies=["design-ready", "figma-readiness"],
                    expectedActorId="frontend", excludedActors=[])
        action = reconcile_step(data)
        self.assertEqual(action["requiredSkill"], SKILL)
        self.assertEqual(action["assigneeId"], "frontend")
        self.assertIn("【高保真 UI 还原】", action["title"])
        data["children"] = [{**child, "actionKey": action["actionKey"], "role": "frontend-developer",
                             "actorId": "frontend", "terminalRunId": "run", "developmentEvidence": proof}]
        self.assertEqual(reconcile_step(data)["reason"], "figma-development-evidence-unverified")
        data["children"][0]["developmentEvidence"] = self.development(design)
        self.assertEqual(reconcile_step(data)["action"], "advance")

    def test_specialist_dedup_is_stable_on_issue_revision_and_respects_candidate(self):
        data, child, _, design = self.checkpoint()
        current_key = child["actionKey"]
        data["facts"]["revision"] = 2
        self.assertEqual(reconcile_step(data)["actionKey"], current_key)
        self.assertEqual(reconcile_step(data)["action"], "advance")
        data["children"].append(dict(child))
        self.assertEqual(reconcile_step(data)["reason"], "duplicate-child")
        data.update(candidateSha="b"*40, verifiedDevelopment=self.development(design, "b"*40))
        self.assertNotEqual(reconcile_step(data)["actionKey"], current_key)

    def test_computed_style_and_count_coverage_are_required(self):
        data, _, proof, _ = self.checkpoint()
        del proof["captures"][0]["computedStyleRef"]
        self.assertEqual(reconcile_step(data)["reason"], "visual-evidence-unverified")
        proof["captures"][0]["computedStyleRef"] = "actual-computed-style"
        proof["captures"][0]["counts"]["unchecked"] = 1
        self.assertEqual(reconcile_step(data)["reason"], "visual-inspection-incomplete")

    def test_shared_changes_require_exact_scope_and_new_run_reuses_baseline(self):
        data, child, proof, design = self.checkpoint()
        self.finding(proof, scope="shared-component")
        child["terminal"] = "defect"
        grant = {"authorizationRef": "approved-root-comment", "mode": "auto", "candidateSha": SHA,
                 "designDigest": design["designDigest"]}
        data["visualRepairApproval"] = grant
        self.assertEqual(reconcile_step(data)["reason"], "visual-repair-confirmation")
        grant.update(mode="confirmed", findingRefs=["layout-finding"])
        self.assertEqual(reconcile_step(data)["authorizedFindingRefs"], ["layout-finding"])
        data.update(attempt=1, previousInspection={"candidateSha": SHA, "baselineDigest": proof["baselineDigest"],
                                                   "environmentRef": proof["environmentRef"],
                                                   "openFindingRefs": ["layout-finding"]})
        self.assertEqual(reconcile_step(data)["reason"], "visual-rework-candidate-unverified")
        new_sha = "e"*40
        data.update(candidateSha=new_sha, verifiedDevelopment=self.development(design, new_sha), children=[])
        next_probe = reconcile_step(data)
        data["children"] = [{**child, "terminal": "passed", "candidateSha": new_sha, "actionKey": next_probe["actionKey"]}]
        proof["candidateSha"] = new_sha
        self.finding(proof, "fixed", "shared-component")
        self.assertEqual(reconcile_step(data)["reason"], "visual-regression-evidence-unverified")
        proof["inspection"]["regression"] = {"visualRef": "new-shot", "functionalRef": "new-checks",
                                              "checkedFindingRefs": ["layout-finding"]}
        self.assertEqual(reconcile_step(data)["action"], "advance")
        data["attempt"] = 2
        self.finding(proof, scope="shared-component")
        data["children"][0]["terminal"] = "defect"
        self.assertEqual(reconcile_step(data)["reason"], "visual-rework-budget-exhausted")

    def test_scoped_visual_backlog_is_reused_before_dispatch(self):
        data, child, _, _ = self.checkpoint()
        scope = dict(workspace="11111111-1111-1111-1111-111111111111",
                     project="22222222-2222-2222-2222-222222222222",
                     parent="33333333-3333-3333-3333-333333333333")
        data.update(nativeScope=scope, stageOwnership=dict(scope=scope, currentRun="leader",
                    writerRuns=["leader"], exclusiveWriterEvidence="lock", advancedActionKeys=[]))
        self.assertEqual(reconcile_step(data)["action"], "advance")
        data["children"] = [{**child, "stage": "visual-qa", "actionKey": None, "terminal": None,
                             "candidateSha": None, "state": "backlog", "childId": "visual-child",
                             "inspectionTargets": [[FILE, NODE]]}]
        self.assertEqual(reconcile_step(data)["childId"], "visual-child")
        data["children"][0].pop("inspectionTargets")
        self.assertEqual(reconcile_step(data)["reason"], "inspection-target-readback-missing")

