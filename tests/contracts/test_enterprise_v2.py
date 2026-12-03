import hashlib
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from scripts.enterprise.company_assembly import discover_candidates, preview, write_instructions
from scripts.enterprise.assembly_lifecycle import build_plan, dispatch_report, health_report, plan_summary
from scripts.enterprise.contract import EnterpriseError, project_config, ROOT
from scripts.enterprise.native import reconcile_step, workflow_plan
from scripts.enterprise.platform import inspect_platform


def facts(**overrides):
    return {"ownership": "native", "issueRef": "SYNTHETIC-5", "revision": 2, "intent": "development",
            "risk": "medium", "scope": ["frontend", "backend"],
            "references": {"prd": "project/prd@2", "technicalDesign": "design@1", "interfaceContract": "api@3"},
            **overrides}


class NativeWorkflow(unittest.TestCase):
    def test_uses_company_roles_templates_and_existing_inputs(self):
        plan = workflow_plan(facts())
        self.assertEqual(plan["starter"], "software-development")
        stages = {item["stage"]: item for item in plan["stages"]}
        self.assertEqual(stages["requirements"]["role"], "leader")
        self.assertEqual(stages["interface-contract"]["role"], "leader")
        self.assertIn("interface-ready", stages["implement-frontend-developer"]["requires"])
        self.assertNotIn("test-design", stages["implement-backend-developer"]["requires"])
        self.assertEqual(stages["integration"]["requires"], ["coverage"])
        self.assertEqual(stages["handover"]["requires"], ["document-review"])
        self.assertNotIn("deployment-readback", stages)

    def test_role_and_risk_compatible_profiles(self):
        low = facts(risk="low", scope=["frontend"])
        self.assertIn("implement-frontend-developer", [s["stage"] for s in workflow_plan(low)["stages"]])
        self.assertIn("implement-developer",
                      [s["stage"] for s in workflow_plan({**low, "roleProfile": "pilot"})["stages"]])
        high = workflow_plan(facts(risk="high", scope=["frontend", "backend", "interaction", "deployment"]))
        self.assertIn("code-review-backend-reviewer", [s["stage"] for s in high["stages"]])
        self.assertIn("deployment-readback", [s["stage"] for s in high["stages"]])
        self.assertEqual(workflow_plan(facts(intent="refactor"))["starter"], "refactor")
        investigation = workflow_plan(facts(intent="investigate"))
        self.assertEqual([s["stage"] for s in investigation["stages"]],
                         ["investigate-frontend", "investigate-backend", "evidence-report"])
        with self.assertRaises(EnterpriseError):
            workflow_plan(facts(ownership="managed"))

    def snapshot(self, attempt=0):
        snapshot = {"facts": facts(), "stage": "integration", "attempt": attempt,
                    "readbackComplete": True, "unknownWrite": False, "passedDependencies": ["coverage"],
                    "candidateSha": "a" * 40, "expectedActorId": "tester-1",
                    "excludedActors": ["developer-1"], "children": []}
        first = reconcile_step(snapshot)
        self.assertEqual(first["action"], "create-or-run-local")
        child = {"actionKey": first["actionKey"], "role": "tester", "issueRef": "SYNTHETIC-5",
                 "activeRuns": [], "terminal": "passed", "actorId": "tester-1", "evidenceRef": "run-2",
                 "candidateSha": "a" * 40, "state": "open"}
        snapshot["children"].append(child)
        return snapshot, child

    def test_recovery_blocks_duplicate_unknown_and_stale_evidence(self):
        snapshot, child = self.snapshot()
        self.assertEqual(reconcile_step(snapshot)["action"], "close-existing-child")
        self.assertEqual(reconcile_step({**snapshot, "children": [child, child]})["reason"], "duplicate-child")
        self.assertEqual(reconcile_step({**snapshot, "unknownWrite": True})["action"], "pause")
        self.assertEqual(reconcile_step({**snapshot, "passedDependencies": []})["action"], "wait")
        child["candidateSha"] = "b" * 40
        self.assertEqual(reconcile_step(snapshot)["reason"], "candidate-evidence-stale")
        child.update(candidateSha="a" * 40, state="done", actorId="developer-1")
        self.assertEqual(reconcile_step(snapshot)["action"], "pause")
        child["actorId"] = "tester-1"
        self.assertEqual(reconcile_step(snapshot)["action"], "advance")

    def test_authentication_and_rework_have_separate_limits(self):
        snapshot, child = self.snapshot()
        child.update(terminal="authentication_required", retries=0, previousRunEnded=True)
        self.assertEqual(reconcile_step(snapshot)["action"], "wait")
        resumed = {**snapshot, "authenticationRestored": True}
        self.assertEqual(reconcile_step(resumed)["action"], "retry-same-child")
        child["retries"] = 1
        self.assertEqual(reconcile_step(resumed)["action"], "pause")
        child.update(terminal="defect", ownerStage="implement-backend-developer")
        self.assertEqual(reconcile_step(snapshot)["ownerRole"], "backend-developer")
        self.assertIn("regression", reconcile_step(snapshot)["revalidate"])
        self.assertIn("document-review", reconcile_step(snapshot)["revalidate"])
        limited, child = self.snapshot(attempt=2)
        child.update(terminal="defect", ownerStage="implement-backend-developer")
        self.assertEqual(reconcile_step(limited)["action"], "pause")

    def test_completed_run_recovers_or_preserves_existing_result(self):
        snapshot, child = self.snapshot()
        child.update(previousRun={"status": "completed"}, previousRunEnded=True, retries=0,
                     recoveryCheckpoint={"effectsKnown": True, "safeResume": True})
        self.assertEqual(reconcile_step(snapshot)["action"], "retry-same-child")
        child["recoveryCheckpoint"]["resultConfirmed"] = True
        self.assertEqual(reconcile_step(snapshot)["action"], "close-existing-child")
        child["recoveryCheckpoint"]["effectsKnown"] = False
        self.assertEqual(reconcile_step(snapshot)["action"], "pause")

    def test_document_must_match_reviewed_digest(self):
        plan = workflow_plan(facts())
        stage = next(item for item in plan["stages"] if item["stage"] == "document-review")
        snapshot, _ = self.snapshot()
        snapshot.update(stage=stage["stage"], passedDependencies=stage["requires"], documentDigest="4" * 64,
                        children=[], expectedActorId="reviewer-1", excludedActors=["leader-1"])
        key = reconcile_step(snapshot)["actionKey"]
        child = {"actionKey": key, "role": stage["role"], "issueRef": "SYNTHETIC-5", "activeRuns": [],
                 "terminal": "passed", "candidateSha": "a" * 40, "actorId": "reviewer-1", "state": "done",
                 "evidenceRef": "review-2", "documentDigest": "3" * 64}
        snapshot["children"] = [child]
        self.assertEqual(reconcile_step(snapshot)["reason"], "document-evidence-stale")
        child["documentDigest"] = snapshot["documentDigest"]
        self.assertEqual(reconcile_step(snapshot)["action"], "advance")


class CompanyAssembly(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.repo = self.root / "company"
        self.repo.mkdir()
        self.git("init", "-q")
        self.source("LICENSE", "sample")
        for name in ("install.py", "bootstrap_squad.py"):
            self.source("scripts/multica-sync/" + name, 'raise AssertionError("offline preview must not execute this")')
        self.source("scripts/multica-sync/squad-bootstrap.example.json", json.dumps({
            "squad": {"leader": "leader", "instructions_file": "squad/software-development/squad.md"},
            "agents": [{"stem": "leader", "role": "Leader", "skills": ["sample-lead"]},
                       {"stem": "frontend-developer", "role": "FrontendDev", "skills": ["sample-base"]}]}))
        self.source("templates/zh_CN/squad/software-development/squad.md", "```text\nprivate squad\n```\n")
        for role in ("leader", "frontend-developer"):
            self.source("templates/zh_CN/agents/" + role + ".md", "```text\nprivate instructions\n```\n")
        self.source("templates/zh_CN/skills/shared/sample-base/SKILL.md", "---\nname: sample-base\n---\n")
        self.source("templates/zh_CN/skills/shared/sample-lead/SKILL.md",
                    "---\nname: sample-lead\nmetadata:\n  orchestrates:\n    - sample-base\n---\n")
        self.git("add", ".")
        self.git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-qm", "fixture")

    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.repo), *args], text=True, timeout=5).strip()

    def source(self, name, content):
        file = self.repo / name
        file.parent.mkdir(exist_ok=True, parents=True)
        file.write_text(content)
        return file

    def test_company_baseline_reuses_only_explicit_inventory_matches(self):
        first = preview(self.repo, "software-development", selected=["leader"])
        self.assertEqual(first["companyRevision"], self.git("rev-parse", "HEAD"))
        leader = first["roles"][0]
        self.assertEqual(leader["skills"], ["sample-base", "sample-lead"])
        self.assertEqual(leader["action"], "discover")
        self.assertNotIn("private instructions", json.dumps(first))
        existing_id = "00000000-0000-4000-8000-000000000001"
        inventory = {"agents": {"leader": {"id": existing_id, "sha256": leader["sha256"],
                                            "bound": True, "skills": leader["skills"]}}, "skills": {},
                     "squad": {"id": "00000000-0000-4000-8000-000000000002", "sha256": first["squad"]["sha256"],
                               "members": {"leader": "00000000-0000-4000-8000-000000000003"}}}
        plan = preview(self.repo, "software-development", selected=["leader"], inventory=inventory)
        item = plan["roles"][0]
        self.assertEqual((item["action"], item["membership"], item["modelBinding"]),
                         ("reuse", "conflict", "preserve"))
        self.assertEqual(item["overlayAction"], "review-difference")
        self.assertEqual(set(item["missingBindings"]), set(item["enterpriseAdditions"]))
        self.assertEqual(self.git("status", "--short"), "")

    def test_private_composition_is_exclusive_and_refuses_drift(self):
        plan = preview(self.repo, "software-development")
        output = self.root / "leader.txt"
        record = write_instructions(self.repo, plan, "leader", output)
        self.assertEqual(record["sha256"], hashlib.sha256(output.read_bytes()).hexdigest())
        self.assertIn("private instructions", output.read_text())
        self.assertNotIn("### Managed Workflow", output.read_text())
        self.assertEqual(output.stat().st_mode & 0o777, 0o600)
        with self.assertRaises(FileExistsError):
            write_instructions(self.repo, plan, "leader", output)
        with self.assertRaises(EnterpriseError):
            write_instructions(self.repo, plan, "leader", self.repo / "private.txt")
        self.source("templates/zh_CN/agents/leader.md", "```text\nchanged\n```")
        with self.assertRaises(EnterpriseError):
            preview(self.repo, "software-development")

    def test_initializer_retains_shared_agent_until_company_bindings_are_ready(self):
        rid = "00000000-0000-4000-8000-000000000001"
        snapshot = {"schemaVersion": 1, "scope": {"profile": "local", "workspace": "fixture", "project": "project"},
                    "platform": {}, "agents": {rid: {"id": rid, "name": "Leader", "status": "idle",
                                                    "runtime_bound": True, "runtime_id": "runtime",
                                                    "model": "", "instructions": "historic", "bindings": {}}},
                    "skills": {}, "squads": {}, "issues": {}, "runs": {}, "projectResources": [],
                    "allIssueRunsRead": True}
        plan = build_plan(snapshot, self.repo, "software-development", "zh_CN", (), None,
                          {"agents": {"leader": rid}}, "upgrade")
        chosen = plan["choices"][0]
        self.assertEqual(chosen["id"], rid)
        self.assertEqual(chosen["reason"], "waiting-required-skill-bindings")
        self.assertFalse(health_report(snapshot, plan)["healthy"])
        self.assertEqual(plan_summary(plan)["manualRoles"], ["frontend-developer"])
        self.assertTrue(all(row["kind"] == "skill-import" for row in plan["actions"]))
        self.assertIn("private instructions", plan["manualAgents"]["frontend-developer"]["instructions"])

    def test_qa_inspection_is_proposed_without_becoming_a_general_binding_requirement(self):
        config_file = self.repo / "scripts/multica-sync/squad-bootstrap.example.json"
        config = json.loads(config_file.read_text())
        config["agents"].append({"stem": "tester", "role": "QA", "skills": ["sample-base"]})
        config_file.write_text(json.dumps(config))
        self.source("templates/zh_CN/agents/tester.md", "```text\nfixture QA\n```\n")
        self.git("add", ".")
        self.git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-qm", "QA")
        plan = preview(self.repo, "software-development", selected=["tester"])
        qa = next(row for row in plan["roles"] if row["role"] == "tester")
        self.assertEqual(qa["optionalSkills"], ["figma-ui-inspection"])
        self.assertNotIn("figma-ui-inspection", qa["missingBindings"])
        skill = next(row for row in plan["skills"] if row["skill"] == "figma-ui-inspection")
        self.assertEqual(skill["origin"], "enterprise")

    def test_platform_discovery_never_uses_foreign_or_ambiguous_assets_as_bindings(self):
        plan = preview(self.repo, "software-development")
        remote = Mock()
        remote.config = {"workspace": "source-workspace"}
        first = "00000000-0000-4000-8000-000000000001"
        second = "00000000-0000-4000-8000-000000000002"
        foreign = "00000000-0000-4000-8000-000000000003"
        rows = [{"id": first, "workspace_id": "source-workspace", "name": "Leader-project-a"},
                {"id": second, "workspace_id": "source-workspace", "name": "Leader-project-b"},
                {"id": foreign, "workspace_id": "foreign-workspace", "name": "Leader-project-a"}]
        remote.inventory.side_effect = {"agent": rows, "skill": [], "squad": []}.__getitem__
        discovered = discover_candidates(remote, plan)
        self.assertEqual(discovered["agents"]["leader"], [first, second])
        self.assertEqual(plan["roles"][0]["action"], "discover")
        remote.project.assert_called_once_with()
        remote.call.assert_not_called()

    def test_resource_pool_supports_unassigned_skills_and_custom_roles_without_a_squad(self):
        from scripts.enterprise.company_assembly import MANIFEST

        manifest = json.loads(MANIFEST.read_text())
        manifest["companyBaseline"]["starters"] = {"software-development": "squad-bootstrap.example.json"}
        manifest["companyBaseline"]["onDemandRoles"] = {"specialist": {"role": "Specialist", "skills": ["sample-base"]}}
        self.source("templates/zh_CN/agents/specialist.md", "# Specialist\n\n```text\nfixture role\n```\n")
        self.source("templates/zh_CN/skills/shared/unassigned/SKILL.md", "---\nname: unassigned\n---\n")
        self.source("templates/zh_CN/skills/shared/sample-base/.sample/example.json", "{}")
        self.source("templates/zh_CN/skills/shared/sample-base/.env.example", "SETTING=example")
        self.git("add", ".")
        self.git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-qm", "pool")
        original = json.loads
        with patch("scripts.enterprise.company_assembly.json_file", side_effect=lambda path: manifest if path == MANIFEST
                   else original(Path(path).read_text())):
            pool = preview(self.repo, None)
            custom = preview(self.repo, None, selected=["specialist"])
        self.assertIsNone(pool["squad"])
        self.assertIn("unassigned", {row["skill"] for row in pool["skills"]})
        self.assertEqual([row["role"] for row in custom["roles"]], ["specialist"])
        self.assertEqual(custom["skills"][0]["supportingFiles"], [".env.example", ".sample/example.json"])

    def test_native_dispatch_uses_verified_member_identity_and_stops_on_conflict(self):
        agent, squad, parent = (f"00000000-0000-4000-8000-00000000000{i}" for i in range(1, 4))
        plan = {"scope": {"project": "project"}, "starter": None, "squadId": None,
                "choices": [{"kind": "agent", "key": "knowledge-admin", "id": agent, "companyRole": "KnowledgeAdmin",
                             "desiredDigest": hashlib.sha256(b"verified").hexdigest(), "requiredSkills": [],
                             "enterpriseSkills": []}], "contractConflicts": []}
        snapshot = {"scope": plan["scope"], "projectResources": ["repo"], "allIssueRunsRead": True,
                    "agents": {agent: {"id": agent, "instructions": "verified", "runtime_bound": True, "runtime_id": "runtime"}},
                    "runtimes": {"runtime": {"status": "online"}},
                    "squads": {squad: {"leader_id": "leader", "members": [
                        {"member_id": agent, "member_type": "agent", "role": "KnowledgeAdmin"}]}},
                    "issues": {parent: {"id": parent, "project_id": "project", "assignee_id": squad, "status": "todo"}}}
        workflow = workflow_plan(facts(issueRef=parent, intent="knowledge", scope=["docs"]))
        selected = dispatch_report(snapshot, plan, workflow, squad)["stages"][1]
        self.assertEqual((selected["stage"], selected["expectedActorId"]), ("knowledge-maintenance", agent))
        snapshot["runtimes"]["runtime"]["status"] = "offline"
        self.assertEqual(dispatch_report(snapshot, plan, workflow, squad)["stages"][1]["state"], "blocked")
        snapshot["runtimes"]["runtime"]["status"] = "online"
        plan["contractConflicts"] = [{"key": "completion-wakeup", "status": "pending"}]
        self.assertEqual(dispatch_report(snapshot, plan, workflow, squad)["stages"][1]["state"], "blocked")
        snapshot["issues"][parent]["project_id"] = "foreign"
        with self.assertRaises(EnterpriseError):
            dispatch_report(snapshot, plan, workflow, squad)


class Capabilities(unittest.TestCase):
    @patch("scripts.enterprise.platform.discover", return_value={})
    @patch("scripts.enterprise.platform.probe_command")
    def test_assembly_help_is_readonly_and_scope_unverified(self, probe, _):
        probe.side_effect = lambda args: "Usage: multica " + " ".join(args[1:-1]) + " --title"
        result = inspect_platform(project_config(ROOT / "config/project.example.json"), cli="fixture")
        capability = result["assemblyCapabilities"]["issue.create"]
        self.assertIs(capability["nativeSupported"], True)
        self.assertFalse(capability["nativeVerified"])
        self.assertEqual(capability["selectedProvider"], "unavailable")
