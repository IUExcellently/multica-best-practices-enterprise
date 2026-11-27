import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.enterprise.contract import EnterpriseError, ROOT, project_config, safe_path
from scripts.enterprise.coordination import assert_permission, plan_requirement, reserve_action, route, transition
from scripts.enterprise.installation import apply_plan, make_plan
from scripts.enterprise.platform import inspect_platform
from scripts.enterprise.providers import resolve, synthetic_registry
from scripts.enterprise.runtimes import RUNTIMES, assert_result, compare_project_rules, discover, find_standard
from scripts.enterprise.storage import Store


class Contracts(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.config = project_config(ROOT / "config/project.example.json")

    def test_provider_order_and_denial(self):
        all_available = dict.fromkeys(("native", "hybrid", "autonomous_fallback", "manual_recovery"), True)
        self.assertEqual(resolve(all_available), "native")
        self.assertEqual(resolve({**all_available, "native": False}), "hybrid")
        self.assertEqual(resolve({"autonomous_fallback": True}), "autonomous_fallback")
        self.assertEqual(resolve({"manual_recovery": True}), "manual_recovery")
        self.assertEqual(resolve({}), "unavailable")
        for reason in ("permission_denied", "unknown_outcome", "ownership_unreleased", "state_conflict"):
            self.assertEqual(resolve(all_available, reason), "unavailable")

    def test_scope_fingerprint_and_mock_flag(self):
        old = synthetic_registry(self.config)
        new = synthetic_registry({**self.config, "providerProfile": "synthetic_native"})
        self.assertEqual(old["dependency.wait"]["selectedProvider"], "autonomous_fallback")
        self.assertEqual(new["handoff.next"]["selectedProvider"], "native")
        self.assertEqual(new["dependency.wait"]["selectedProvider"], "hybrid")
        self.assertNotEqual(old["issue.dispatch"]["fingerprint"], new["issue.dispatch"]["fingerprint"])

    @patch("scripts.enterprise.platform.discover", return_value={})
    @patch("scripts.enterprise.platform.probe_command")
    def test_cli_metadata_is_not_verified_capability(self, probe, _):
        probe.side_effect = lambda args: ('{"status":"running"}' if "status" in args else
                                          "multica 0.13.0" if "--version" in args else "--to-id")
        data = inspect_platform(self.config, cli="mock-cli")
        self.assertEqual(data["server"], "unknown")
        capability = data["capabilities"]["issue.dispatch"]
        self.assertTrue(capability["nativeSupported"])
        self.assertFalse(capability["nativeVerified"])
        self.assertEqual(capability["selectedProvider"], "unavailable")

    def test_schema_and_path_scope(self):
        invalid = self.root / "bad.json"
        config = copy.deepcopy(self.config)
        config["budget"]["attempts"] = True
        invalid.write_text(json.dumps(config))
        with self.assertRaisesRegex(EnterpriseError, "类型不符"):
            project_config(invalid)
        for value in ("../file", "/tmp/file", "a/../file", ".git/config", "a//b", "./x"):
            with self.subTest(value=value), self.assertRaises(EnterpriseError):
                safe_path(value)

    def test_modes_and_protected_actions(self):
        self.assertEqual(route({"risk": "critical", "change": "form-layout-validation"}), "full-lifecycle")
        self.assertEqual(route({"risk": "low", "change": "frontend-api"}), "standard")
        for op in ("deploy", "publish", "migrate", "real-install"):
            with self.subTest(op=op), self.assertRaises(EnterpriseError):
                assert_permission(op)

    def test_idempotency_key_cannot_change_payload(self):
        state = {"actions": {}}
        self.assertEqual(reserve_action(state, "a", {"role": "developer"})["phase"], "reserved")
        reserve_action(state, "a", {"role": "developer"})
        with self.assertRaisesRegex(EnterpriseError, "参数不同"):
            reserve_action(state, "a", {"role": "reviewer"})

    def test_old_version_cas(self):
        with self.assertRaisesRegex(EnterpriseError, "版本已变化"):
            transition({"stateVersion": 3}, 2, "BLOCKED")

    def test_install_repeat_and_foreign_resource(self):
        store = Store(self.root, self.config, create=True)
        first = make_plan(self.config, {})
        result = apply_plan(store, self.config, first)
        self.assertTrue(result["healthy"])
        next_plan = make_plan(self.config, result["readback"])
        self.assertTrue(all(r["action"] == "reuse" for r in next_plan["resources"]))
        self.assertEqual(result["readback"], apply_plan(store, self.config, next_plan)["readback"])
        foreign = {"developer": {"owner": ["other"]}}
        self.assertIn("conflict", [r["action"] for r in make_plan(self.config, {}, inventory=foreign)["resources"]])
        with self.assertRaisesRegex(EnterpriseError, "重新预演"):
            apply_plan(store, self.config, first)

    def test_install_partial_unknown_never_retried(self):
        store = Store(self.root, self.config, create=True)
        result = apply_plan(store, self.config, make_plan(self.config, {}), fault="developer")
        self.assertFalse(result["healthy"])
        before = result["readback"]
        repair = make_plan(self.config, before, "repair")
        self.assertIn("reconcile", [r["action"] for r in repair["resources"]])
        with self.assertRaises(EnterpriseError):
            apply_plan(store, self.config, make_plan(self.config, before))
        self.assertEqual(store.read()["install"], before)

    def test_rule_discovery_and_conflict(self):
        content = b"---\nname: himate-development-standards\nversion: 1.2.3\n---\n"
        path = self.root / "SKILL.md"
        path.write_bytes(content)
        self.config["standards"] = {"source": str(path), "sha256": hashlib.sha256(content).hexdigest()}
        found = find_standard("kiro", self.config)
        self.assertEqual(found["state"], "discovered")
        self.assertFalse(found["loaded"])
        path.write_bytes(content + b"changed")
        with self.assertRaisesRegex(EnterpriseError, "摘要不符"):
            find_standard("kiro", self.config)
        conflict = {"enterpriseSource": "global", "projectSource": "repo", "scope": "index", "reason": "contract"}
        self.assertEqual(compare_project_rules("x", "x", conflict)["status"], "blocked")
        with self.assertRaises(EnterpriseError):
            compare_project_rules("x", "y")

    @patch("scripts.enterprise.runtimes.shutil.which", return_value=None)
    def test_each_core_runtime_reports_pending(self, _):
        self.assertEqual(set(discover(self.config)), set(RUNTIMES))
        for result in discover(self.config).values():
            self.assertEqual(result["execution"], "pending_authorization")

    def test_worker_result_rejects_old_revision_attempt_and_issuer(self):
        current = {"packageId": "p", "attempt": 2, "revision": 3, "role": "reviewer", "actionKey": "a"}
        valid = {**current, "outcome": "passed", "issuer": "independent"}
        assert_result(valid, current, "independent")
        for extra in ({"attempt": 1}, {"revision": 2}, {"issuer": "developer"}):
            with self.subTest(extra=extra), self.assertRaises(EnterpriseError):
                assert_result({**valid, **extra}, current, "independent")


    def test_poc02_standard_and_full_keep_dependency_and_role_contract(self):
        standard = plan_requirement({"objective": "客户端查询", "risk": "medium", "acceptance": ["结果匹配"]})
        self.assertFalse(standard["executable"])
        self.assertEqual(standard["mode"], "standard")
        self.assertEqual(standard["steps"][-1]["dependsOn"], ["frontend", "backend"])
        self.assertEqual(standard["steps"][-1]["role"], "reviewer")
        full = plan_requirement({"risk": "critical"})
        self.assertEqual(full["steps"][-1]["role"], "human-approver")
        conflict = {"enterpriseSource": "a", "projectSource": "b", "scope": "fixture", "reason": "disagree"}
        self.assertFalse(plan_requirement({"risk": "low", "change": "form-layout-validation",
                                           "ruleConflict": conflict})["executable"])
