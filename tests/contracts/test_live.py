import copy
import json
import subprocess
import tempfile
import unittest
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

from scripts.enterprise.contract import ROOT, EnterpriseError, digest
from scripts.enterprise.live import capability_registry
from scripts.enterprise.live_policy import approval, load_config, scope
from scripts.enterprise.live_runtime import (
    RESULT, binding, instruction_block, instructions, matches_instructions, validate_plan, verified_result,
)
from scripts.enterprise.package_bundle import LICENSED_SKILLS, build, verify
from scripts.enterprise.providers import registry
from scripts.enterprise.storage import Store
from scripts.enterprise.transport import MulticaTransport, RemoteRun, write_once


class LiveContracts(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)
        self.config = load_config(ROOT / "config/live.example.json")
        self.store = Store(self.path, scope(self.config), create=True)

    def test_registry_state_and_provider_do_not_conflict(self):
        values = {"native": True, "hybrid": True, "autonomous_fallback": True}
        for state in ("permission_denied", "temporarily_unavailable", "unknown", "unknown_outcome",
                      "ownership_unreleased", "state_conflict"):
            entry = registry({"issue.dispatch": {"verified": values, "reason": state}}, [])[ "issue.dispatch"]
            self.assertEqual((entry["availability"], entry["selectedProvider"]), (state, "unavailable"))
        entry = registry({"dependency.wait": {"verified": values, "reason": "unsupported"}}, [])[ "dependency.wait"]
        self.assertEqual((entry["availability"], entry["selectedProvider"]), ("available", "autonomous_fallback"))

    def test_real_registry_needs_positive_scope_evidence(self):
        flags = dict.fromkeys(["issue.dispatch", "dependency.wait", "event.consume", "quality.verify"], True)
        evidence = {"issue.dispatch": {"state": "verified", "evidenceRef": "scope-a"},
                    "event.consume": {"state": "verified", "evidenceRef": "scope-b"},
                    "dependency.wait": {"state": "unsupported", "evidenceRef": "scope-c"}}
        verified = capability_registry(self.config, {"capabilities": evidence}, flags)
        self.assertEqual(verified["dependency.wait"]["selectedProvider"], "autonomous_fallback")
        self.assertEqual(verified["issue.dispatch"]["selectedProvider"], "native")
        evidence["dependency.wait"]["state"] = "verified"
        self.assertEqual(capability_registry(self.config, {"capabilities": evidence}, flags)
                         ["dependency.wait"]["selectedProvider"], "hybrid")
        self.assertEqual(capability_registry(self.config, None, flags)
                         ["issue.dispatch"]["selectedProvider"], "unavailable")

    def test_action_boundary_survives_restart_and_rejects_blind_retry(self):
        accepted = {}
        request = {"operation": "issue", "parent": "pilot"}
        def send():
            accepted.update(id="external-platform-id")
            raise EnterpriseError("unknown_outcome", "mock response lost after accepting")
        with self.assertRaises(EnterpriseError):
            write_once(self.store, "intent", request, send, lambda: None)
        resumed = Store(self.path, scope(self.config))
        resend = Mock()
        with self.assertRaisesRegex(EnterpriseError, "禁止重发"):
            write_once(resumed, "intent", request, resend, lambda: None)
        got = write_once(resumed, "intent", request, resend, lambda: dict(accepted))
        self.assertEqual(got, accepted)
        resend.assert_not_called()

    def test_remote_effect_cannot_be_claimed_before_first_send(self):
        send = Mock()
        with self.assertRaisesRegex(EnterpriseError, "未获所有权"):
            write_once(self.store, "intent", {"operation": "issue"}, send, lambda: {"id": "foreign"})
        send.assert_not_called()

    def test_transport_scopes_launch_and_uses_stdin(self):
        runner = Mock(return_value=subprocess.CompletedProcess([], 0, "{}", ""))
        transport = MulticaTransport("multica-mocked", self.config, runner)
        request = {"parent": self.config["project"], "agent": "33333333-3333-3333-3333-333333333333",
                   "title": "Enterprise-intent", "envelope": {"requirement": "真实自然语言内容"}}
        transport.dispatch(request)
        args, kw = runner.call_args
        command = args[0]
        self.assertIn(self.config["workspace"], command)
        self.assertIn("--description-stdin", command)
        self.assertNotIn("真实自然语言内容", command)
        self.assertEqual(json.loads(kw["input"]), request["envelope"])
        with self.assertRaises(EnterpriseError):
            transport.issue("-x")
        runner.assert_called_once()

    def test_transport_does_not_assume_more_pages_are_absent(self):
        mocked = Mock(return_value=subprocess.CompletedProcess([], 0, '{"issues":[]}', ""))
        transport = MulticaTransport("multica-mocked", self.config, mocked)
        with self.assertRaisesRegex(EnterpriseError, "枚举完整性"):
            transport.find_issue("Enterprise-intent")

    def test_verified_result_checks_platform_lineage_and_attempt(self):
        runtime = {"id": "runtime-id", "type": "claude"}
        p = {"id": "p", "issue": "parent", "revision": 1, "attempt": 2, "checks": ["x"]}
        expected = binding(self.config, p, "reviewer", runtime, "action")
        run = RemoteRun("child", "run", "reviewer-agent", "completed", "runtime-id")
        result = {"binding": expected, "outcome": "passed"}
        comment = {"id": "comment", "author_id": "reviewer-agent", "author_type": "agent",
                   "issue_id": "child", "source_task_id": "run", "content": RESULT + json.dumps(result)}
        self.assertEqual(verified_result([comment], run, expected, runtime)[1]["runId"], "run")
        for change in ({"author_id": "developer"}, {"source_task_id": "other"}, {"issue_id": "other"}):
            with self.subTest(change=change), self.assertRaises(EnterpriseError):
                verified_result([{**comment, **change}], run, expected, runtime)
        old = {**result, "binding": {**expected, "attempt": 1}}
        with self.assertRaises(EnterpriseError):
            verified_result([{**comment, "content": RESULT + json.dumps(old)}], run, expected, runtime)

    def test_live_plan_schema_and_path(self):
        plan = {"mode": "fast-track", "risk": "low", "objective": "A", "stack": "HTML",
                "outcome": "passed", "allowedPaths": ["index.html"], "acceptance": [{"id": "x", "criterion": "A"}]}
        self.assertEqual(validate_plan(plan, ["index.html"], ["x"])["allowedPaths"], ["index.html"])
        with self.assertRaises(EnterpriseError):
            validate_plan({**plan, "allowedPaths": ["AGENTS.md"]}, ["index.html"], ["x"])
        altered = copy.deepcopy(plan)
        altered["acceptance"][0]["command"] = "invalid"
        with self.assertRaises(EnterpriseError):
            validate_plan(altered, ["index.html"], ["x"])

    def test_approval_bound_to_config_and_private_mode(self):
        grant = self.path / "approval.json"
        from scripts.enterprise.live_policy import BOUNDARIES
        raw = {"expiresAt": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
               "operatorId": self.config["workspace"], "configDigest": digest(self.config),
               "approvalRef": "batch", "operations": ["dispatch"], "networkRef": "isolated", "accountRef": "case",
               "limits": dict.fromkeys(["issues", "agents", "squads", "skills", "costCents"], 1),
               "isolationEvidence": dict.fromkeys(BOUNDARIES, "evidence")}
        grant.write_text(json.dumps(raw))
        grant.chmod(0o600)
        self.assertEqual(approval(grant, self.config, "dispatch")["approvalRef"], "batch")
        with self.assertRaises(EnterpriseError):
            approval(grant, self.config, "install")
        grant.chmod(0o644)
        with self.assertRaises(EnterpriseError):
            approval(grant, self.config, "dispatch")

    def test_unlimited_spending_keeps_host_isolation_mandatory(self):
        from scripts.enterprise.live import LiveCoordinator
        from scripts.enterprise.live_policy import BOUNDARIES

        grant = self.path / "approval.json"
        raw = {"expiresAt": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
               "operatorId": self.config["workspace"], "configDigest": digest(self.config),
               "approvalRef": "explicit-unlimited-batch", "operations": ["dispatch"],
               "networkRef": "isolated", "accountRef": "approved-existing",
               "spendingPolicy": "unlimited", "modelRunConfirmed": True,
               "limits": {**dict.fromkeys(("issues", "agents", "squads", "skills"), 1), "costCents": None},
               "isolationEvidence": dict.fromkeys(BOUNDARIES - {"spend-limit"}, "evidence"),
               "capabilities": dict.fromkeys(("project.execution", "runtime.isolation", "quality.independent-runner"),
                                             {"state": "verified", "evidenceRef": "verified-canary"})}
        grant.write_text(json.dumps(raw))
        grant.chmod(0o600)
        self.assertIsNone(approval(grant, self.config, "dispatch")["limits"]["costCents"])
        controller = LiveCoordinator(None, {**self.config, "projectResource": {}, "trustedVerifier": {"path": "/external"}}, None, raw, {})
        controller.ensure_project_execution()
        raw["capabilities"].pop("runtime.isolation")
        with self.assertRaisesRegex(EnterpriseError, "runtime.isolation"):
            controller.ensure_project_execution()
        raw["modelRunConfirmed"] = False
        grant.write_text(json.dumps(raw))
        with self.assertRaises(EnterpriseError):
            approval(grant, self.config, "dispatch")
        raw["modelRunConfirmed"] = True
        raw["isolationEvidence"].pop("credentials")
        grant.write_text(json.dumps(raw))
        with self.assertRaises(EnterpriseError):
            approval(grant, self.config, "dispatch")

    def test_independent_runner_requires_current_candidate(self):
        import hashlib
        import sys
        from scripts.enterprise.live_delivery import verify_execution

        program = self.path.resolve() / "verifier"
        source = f"#!{sys.executable}\n" + (
            "import json, sys\n"
            "data=json.load(sys.stdin); data.pop('repository')\n"
            "print(json.dumps({'binding': data, 'verification': "
            "{'functional': {'method': 'test harness', 'observed': 'synthetic', 'status': 'passed'}}}))\n"
        )
        program.write_text(source)
        program.chmod(0o700)
        repo = self.path.resolve() / "candidate"
        repo.mkdir()
        config = {**self.config, "repo": str(repo), "verificationIds": ["functional"],
                  "trustedVerifier": {"path": str(program), "sha256": hashlib.sha256(source.encode()).hexdigest()}}
        package = {"id": "case", "revision": 1, "attempt": 1}
        self.assertEqual(verify_execution(config, package, repo, "sample")["functional"]["status"], "passed")
        program.write_text(source + "# changed\n")
        with self.assertRaisesRegex(EnterpriseError, "摘要"):
            verify_execution(config, package, repo, "sample")

    def test_assignment_standby_never_calls_platform_without_approval(self):
        from scripts.enterprise import live_cli

        config = {**self.config, "assignmentIntake": {"case": "live-01"}}
        args = live_cli.parser().parse_args(["--config", "x", "--state-dir", str(self.path),
            "--approval", str(self.path / "absent.json"), "poll-assignments", "--standby-if-unapproved"])
        with patch.object(live_cli, "load_config", return_value=config), patch.object(live_cli, "find_cli") as platform:
            self.assertEqual(live_cli.execute(args), ("completed", {"status": "AWAITING_APPROVAL"}))
            platform.assert_not_called()

    def test_package_reproducible_and_verifiable(self):
        a, b = self.path / "a.zip", self.path / "b.zip"
        first = build(a)
        self.assertEqual(first["archiveSha256"], build(b)["archiveSha256"])
        self.assertTrue(verify(a)["valid"])
        self.assertEqual(build(self.path / "skill.zip", skill=True)["files"], 1)


    def test_professional_skill_archives_keep_approved_members_and_license(self):
        for skill, expected in (
            ("enterprise-native-dispatch", ["SKILL.md"]),
            ("enterprise-delivery-evidence", ["SKILL.md"]),
            *((skill, ["LICENSE", "SKILL.md"]) for skill in LICENSED_SKILLS),
        ):
            with self.subTest(skill=skill):
                path = self.path / f"{skill}.zip"
                report = build(path, professional_skill=skill)
                with zipfile.ZipFile(path) as archive:
                    self.assertEqual(archive.namelist(), expected)
                    for name in expected:
                        self.assertEqual(archive.read(name), (ROOT / "package/skills" / skill / name).read_bytes())
                self.assertEqual(report["archiveSha256"], build(
                    self.path / f"{skill}-again.zip", professional_skill=skill)["archiveSha256"])
        with self.assertRaises(EnterpriseError):
            build(self.path / "invalid.zip", professional_skill="../enterprise")
        with self.assertRaises(EnterpriseError):
            build(self.path / "conflict.zip", skill=True, professional_skill="enterprise-native-dispatch")

    def test_only_pinned_leader_may_reuse_exact_professional_instructions(self):
        candidate = instruction_block((ROOT / "docs/agent-setup/professional-leader.md").read_text())
        baseline = instructions("leader")
        self.assertEqual(candidate.split("### Managed Workflow", 1)[1], baseline.split("### Managed Workflow", 1)[1])
        self.assertTrue(matches_instructions(baseline, "leader"))
        self.assertTrue(matches_instructions(candidate, "leader", allow_setup=True))
        self.assertFalse(matches_instructions(candidate, "leader"))
        self.assertFalse(matches_instructions(candidate + "\n改写", "leader", allow_setup=True))
        self.assertFalse(matches_instructions(candidate, "developer", allow_setup=True))

    def test_live_cli_distinguishes_async_and_terminal_exit_codes(self):
        from scripts.enterprise import live_cli
        for label, code in (("submitted", 0), ("running", 10), ("accepted", 0), ("failed", 20),
                            ("blocked", 21), ("cancelled", 22), ("unknown", 23), ("denied", 24)):
            with self.subTest(label=label), patch.object(live_cli, "execute", return_value=(label, {})), \
                    patch.object(live_cli.sys, "argv", ["live_cli", "--config", "x", "--state-dir", "x", "status", "p"]), \
                    patch("builtins.print") as output:
                self.assertEqual(live_cli.main(), code)
                self.assertEqual(json.loads(output.call_args.args[0])["outcome"], label)

    def test_synthetic_and_real_same_labels_have_separate_state_paths(self):
        real = scope(self.config)
        synthetic = {key: real[key] for key in ("workspaceRef", "projectRef")}
        self.assertNotEqual(self.store.path, Store(self.path, synthetic, create=True).path)
