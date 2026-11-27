import json
import tempfile
import threading
import unittest
from pathlib import Path

from scripts.enterprise.contract import EnterpriseError, ROOT, project_config
from scripts.enterprise.coordination import Coordinator, reserve_action
from scripts.enterprise.pilot import FIXTURE, REVIEWER, git
from scripts.enterprise.providers import LocalTransport
from scripts.enterprise.storage import Store, lock


class Pilot(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.config = project_config(ROOT / "config/project.example.json")
        self.store = Store(self.root, self.config, create=True)
        self.coord = Coordinator(self.store, self.config)
        self.requirement = json.loads((FIXTURE / "requirement.json").read_text())
        self.id = self.coord.submit(self.requirement)["packageId"]

    def test_poc01_full_fast_track_and_repeat(self):
        result = self.coord.observe(self.id)
        self.assertEqual(result["status"], "ACCEPTED")
        proof = result["evidence"]
        repo = self.coord.workspace(self.id, 1)
        self.assertEqual(proof["sha"], git(repo, "rev-parse", "HEAD"))
        self.assertEqual(proof["issuer"], REVIEWER)
        self.assertTrue(all(proof["checks"].values()))
        self.assertEqual((repo / "AGENTS.md").read_bytes(), (FIXTURE / "AGENTS.md").read_bytes())
        self.assertEqual(self.coord.submit(self.requirement)["packageId"], self.id)
        self.assertEqual(self.coord.observe(self.id), result)
        self.assertEqual(len(self.coord.transport.read()), 2)

    def test_poc04_leader_exits_and_observer_resumes(self):
        first = self.coord.observe(self.id, execute=False, once=True)
        self.assertEqual(first["status"], "DEVELOPING")
        self.assertEqual(len(self.coord.transport.read()), 1)
        # 重新创建协调对象，刻意在发回结果前退出原 Leader 和观察者。
        restart = Coordinator(Store(self.root, self.config), self.config)
        restart.execute_queued(self.id, "developer")
        restart.observe(self.id, execute=False, once=True)
        restart.observe(self.id, execute=False, once=True)
        restart.observe(self.id, execute=False, once=True)
        self.assertEqual(len(restart.transport.read()), 2)
        restart.execute_queued(self.id, "reviewer")
        final = restart.observe(self.id, execute=False, once=True)
        self.assertEqual(final["status"], "ACCEPTED")
        self.assertEqual(final["providerBindings"]["dependency.wait"], "autonomous_fallback")
        self.assertEqual(len(self.store.read()["events"]), 2)

    def test_poc04_timeout_stops_without_scheduling_reviewer(self):
        with self.store.transaction() as data:
            data["packages"][self.id]["budget"]["pollLimit"] = 2
        result = self.coord.observe(self.id, execute=False, sleep=lambda _: None)
        self.assertEqual(result["reason"], "observation_budget_exhausted")
        self.assertEqual(len(self.coord.transport.read()), 1)
        self.assertIsNone(self.coord.execute_queued(self.id, "developer"))

    def test_poc04_reader_recovers_after_temporary_failure(self):
        fixture = LocalTransport(self.store.path, fault="read_failure")
        coordinator = Coordinator(self.store, self.config, fixture)
        coordinator.observe(self.id, once=True)
        self.assertEqual(len(fixture.read()), 0)
        self.assertEqual(self.coord.observe(self.id)["status"], "ACCEPTED")

    def test_poc04_cancelled_prerequisite_has_no_reviewer_dispatch(self):
        self.coord.observe(self.id, execute=False, once=True)
        key, record = next(iter(self.coord.transport.read().items()))
        message = record["request"]
        result = {k: message[k] for k in ("packageId", "revision", "attempt", "actionKey", "role")}
        self.coord.transport.finish(key, {**result, "issuer": "synthetic-developer", "outcome": "cancelled"})
        self.assertEqual(self.coord.observe(self.id)["status"], "FAILED")
        self.assertEqual(len(self.coord.transport.read()), 1)

    def test_poc05_lost_ack_readback_deduplicates(self):
        fault = LocalTransport(self.store.path, fault="lost_receipt")
        coordinator = Coordinator(self.store, self.config, fault)
        coordinator.observe(self.id, once=True)
        self.assertEqual(len(fault.read()), 1)
        self.assertEqual(self.coord.observe(self.id)["status"], "ACCEPTED")
        self.assertEqual(len(fault.read()), 2)

    def test_poc05_reserved_before_send_survives_crash(self):
        self.coord._reserve(self.id)
        self.assertEqual(len(self.coord.transport.read()), 0)
        self.assertEqual(self.coord.observe(self.id)["status"], "ACCEPTED")
        self.assertEqual(len(self.coord.transport.read()), 2)

    def test_poc05_unknown_without_readback_blocks(self):
        fault = LocalTransport(self.store.path, fault="before_send")
        coordinator = Coordinator(self.store, self.config, fault)
        coordinator.observe(self.id, once=True)
        self.assertEqual(self.coord.observe(self.id)["reason"], "unknown_outcome")
        self.assertEqual(len(fault.read()), 0)

    def test_poc06_new_binding_old_package_preserved(self):
        updated = {**self.config, "providerProfile": "synthetic_native"}
        coordinator = Coordinator(self.store, updated)
        new = coordinator.submit({**self.requirement, "issueRef": "POC-06"})
        self.assertEqual(new["providerBindings"]["dependency.wait"], "hybrid")
        self.assertEqual(new["providerBindings"]["handoff.next"], "native")
        self.assertEqual(coordinator.observe(new["packageId"])["status"], "ACCEPTED")
        self.assertEqual(self.store.read()["packages"][self.id]["providerBindings"]["dependency.wait"],
                         "autonomous_fallback")

    def test_poc10_rework_has_distinct_run_and_evidence(self):
        result = self.coord.observe(self.id, defect=True)
        self.assertEqual((result["status"], result["reworks"]), ("ACCEPTED", 1))
        self.assertEqual(result["evidence"]["attempt"], 2)
        self.assertEqual(len(self.coord.transport.read()), 4)

    def test_poc10_cancel_and_stop_deny_delayed_success(self):
        self.coord.observe(self.id, execute=False, once=True)
        self.coord.execute_queued(self.id, "developer")
        current = self.store.read()["packages"][self.id]["stateVersion"]
        self.store.set_global(True)
        self.assertEqual(self.coord.observe(self.id)["status"], "DEVELOPING")
        self.assertEqual(self.coord.cancel(self.id, current)["status"], "CANCELLED")
        self.store.set_global(False)
        self.assertEqual(self.coord.observe(self.id)["status"], "CANCELLED")
        self.assertEqual(len(self.coord.transport.read()), 1)

    def test_project_stop_and_scope(self):
        with self.store.transaction() as state:
            state["stop"] = True
        self.coord.observe(self.id)
        self.assertEqual(len(self.coord.transport.read()), 0)
        other = Store(self.root, {**self.config, "projectRef": "other"}, create=True)
        self.assertNotIn(self.id, other.read()["packages"])

    def test_single_observer(self):
        with lock(self.store.path / ".observer.lock"):
            with self.assertRaisesRegex(EnterpriseError, "已有观察者"):
                self.coord.observe(self.id)

    def test_concurrent_reserves_have_one_intent(self):
        barrier = threading.Barrier(3)
        results = []
        def competing():
            barrier.wait(2)
            results.append(self.coord._reserve(self.id)[0])
        writers = [threading.Thread(target=competing) for _ in range(2)]
        for writer in writers:
            writer.start()
        barrier.wait(2)
        for writer in writers:
            writer.join(3)
        self.assertEqual(len(results), 2)
        self.assertEqual(results[0], results[1])
        self.assertEqual(len(self.store.read()["actions"]), 1)

    def test_stale_prerequisite_sha_blocks_next_dispatch(self):
        self.coord.observe(self.id, execute=False, once=True)
        key, record = next(iter(self.coord.transport.read().items()))
        message = record["request"]
        fields = {k: message[k] for k in ("packageId", "revision", "attempt", "actionKey", "role")}
        self.coord.transport.finish(key, {**fields, "issuer": "synthetic-developer",
                                          "outcome": "passed", "sha": "0" * 40})
        result = self.coord.observe(self.id)
        self.assertEqual(result["reason"], "stale_evidence")
        self.assertEqual(len(self.coord.transport.read()), 1)

    def test_review_budget_exhausted_prevents_approval(self):
        with self.store.transaction() as data:
            data["packages"][self.id]["budget"]["reworks"] = 0
        result = self.coord.observe(self.id, defect=True)
        self.assertEqual(result["reason"], "review_budget_exhausted")
        self.assertIsNone(result["evidence"])
        self.assertEqual(len(self.coord.transport.read()), 2)

    def test_synthetic_rule_consumed_and_bound_without_overwriting_sources(self):
        import hashlib
        source = FIXTURE / "synthetic-standard" / "SKILL.md"
        before = source.read_bytes()
        self.config["standards"] = {"source": str(source), "sha256": hashlib.sha256(before).hexdigest()}
        coordinator = Coordinator(self.store, self.config)
        package = coordinator.submit({**self.requirement, "issueRef": "POC-08"})
        result = coordinator.observe(package["packageId"])
        self.assertTrue(result["standardsRef"]["loaded"])
        self.assertEqual(result["evidence"]["standardsDigest"], package["standardsRef"]["sha256"])
        self.assertEqual(source.read_bytes(), before)
