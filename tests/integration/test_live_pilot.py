import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

from scripts.enterprise.contract import ROOT, EnterpriseError
from scripts.enterprise.live import LiveCoordinator, capability_registry
from scripts.enterprise.live_delivery import PLAN_FIELDS
from scripts.enterprise.live_fixture import prepare
from scripts.enterprise.live_install import install, installation_plan
from scripts.enterprise.live_intake import poll_assignments
from scripts.enterprise.live_policy import load_config, scope
from scripts.enterprise.live_runtime import RESULT
from scripts.enterprise.package_bundle import build
from scripts.enterprise.pilot import git
from scripts.enterprise.storage import Store
from scripts.enterprise.transport import RemoteRun


class MockRuns(dict):
    def __call__(self, issue_id):
        if issue_id not in self:
            return []
        run = self[issue_id]
        return [run if isinstance(run, dict) else vars(run)]


class MockRemote:
    def __init__(self, config, parent, operator):
        self.config, self.parent, self.operator = config, parent, operator
        self.repo, self.remaining = Path(config["repo"]), None
        self.rows = {parent: {"id": parent, "status": "todo", "description": "给登记表加邮箱约束和可读状态。"}}
        self.runs, self.inputs, self.delivered, self.sent = MockRuns(), {}, [], []
        self.inventory_data = {"agent": [], "squad": [], "skill": [], "runtime": [
            {"id": spec["runtimeId"], "provider": spec["runtime"], "status": "online"}
            for spec in config["roles"].values()]}
        self.skills, self.members = {}, []
        self.lose, self.delay, self.defect = False, False, False

    def project(self):
        return {"id": self.config["project"]}

    def issue(self, identifier):
        return self.rows[identifier]

    def assigned_requirements(self, leader):
        return [row for row in self.rows.values() if row.get("assignee_id") == leader and not row.get("parent_issue_id")]

    def has_children(self, issue_id):
        return any(row.get("parent_issue_id") == issue_id for row in self.rows.values())

    def inventory(self, kind):
        return self.inventory_data[kind]

    def call(self, kind, operation, *args, write=False):
        def flag(name):
            return args[args.index(name) + 1]
        if kind == "issue":
            self.rows[args[0]]["status"] = flag("--status")
            return self.rows[args[0]]
        if operation == "get":
            return next(item for item in self.inventory_data[kind] if item["id"] == args[0])
        if operation == "skills":
            if args[0] == "list":
                return [{"id": s} for s in self.skills.get(args[1], [])]
            self.skills.setdefault(args[1], []).append(flag("--skill-ids"))
            return {}
        if operation == "member":
            if args[0] == "list":
                return self.members
            self.members.append({"member_id": flag("--member-id"), "member_type": "agent"})
            return {}
        item = {"id": str(uuid4()), "workspace_id": self.config["workspace"]}
        item["name"] = "multica-enterprise" if kind == "skill" else flag("--name")
        if kind == "agent":
            item.update(runtime_id=flag("--runtime-id") if "--runtime-id" in args else None,
                        permission_mode=flag("--permission-mode"), instructions=flag("--instructions"),
                        model=flag("--model") if "--model" in args else None)
        if kind == "squad":
            item["leader_id"] = flag("--leader")
        self.sent.append((kind, operation))
        self.inventory_data[kind].append(item)
        return item

    def lookup(self, request):
        return next((row for row in self.rows.values() if row.get("title") == request["title"]), None)

    def dispatch(self, request):
        key, expected = str(uuid4()), request["envelope"]["binding"]
        self.inputs[key] = request
        self.rows[key] = {"id": key, "title": request["title"], "parent_issue_id": request["parent"],
                          "assignee_id": request["agent"], "description": json.dumps(request["envelope"])}
        self.runs[key] = RemoteRun(key, str(uuid4()), request["agent"], "running", expected["runtime"]["id"])
        self.sent.append(("issue", expected["role"]))
        if not self.delay:
            self.complete(key)
        if self.lose:
            self.lose = False
            raise EnterpriseError("unknown_outcome", "Mock 写入已受理，回执丢失")

    def complete(self, key):
        envelope = self.inputs[key]["envelope"]
        expected = envelope["binding"]
        role = envelope["stage"]
        result = {"binding": expected, "outcome": "passed"}
        if role == "leader":
            result.update(objective="完善表单", stack="HTML", mode="fast-track", risk="low",
                          allowedPaths=["index.html"], design=dict.fromkeys(PLAN_FIELDS, "合成开发方案"),
                          acceptance=[{"id": c, "criterion": c} for c in envelope["checkIds"]])
        elif role == "developer":
            text = git(self.repo, "show", expected["baseSha"] + ":index.html")
            text = text.replace('id="status"', 'id="status" aria-live="polite"')
            if "filter-control" in envelope["checkIds"]:
                text = text.replace("<ul", '<input id="member-filter" aria-label="成员筛选">\n'
                                    '<p id="empty-state" role="status"></p>\n<ul')
            elif not self.defect or expected["attempt"] > 1:
                text = text.replace('type="text"', 'type="email" required')
            (self.repo / "index.html").write_text(text + "\n")
            git(self.repo, "add", "index.html")
            git(self.repo, "commit", "-m", "Mock result")
            result["candidateSha"] = git(self.repo, "rev-parse", "HEAD")
        elif role == "reviewer":
            result.update(candidateSha=envelope["candidateSha"], checks=dict.fromkeys(envelope["checkIds"], True))
            result["verification"] = dict.fromkeys(envelope["verificationIds"], {
                "method": "模拟独立测试", "observed": "观察到预期结果", "status": "passed",
            })
        elif role == "delivery_draft":
            result.update(candidateSha=envelope["candidateSha"], evidenceDigest=envelope["evidenceDigest"],
                          document=dict.fromkeys(envelope["documentFields"], "实际成品说明"))
        elif role == "delivery_review":
            result.update(candidateSha=envelope["candidateSha"], documentDigest=envelope["documentDigest"])
            if getattr(self, "bad_document", False) and not envelope["priorDocumentReview"]:
                result.update(outcome="failed", summary="说明与预期不一致")
        run = self.runs[key]
        self.runs[key] = RemoteRun(key, run.run_id, run.agent_id, "completed", run.runtime_id)
        self.rows[key]["comment"] = {"id": str(uuid4()), "author_id": run.agent_id, "author_type": "agent",
                                     "issue_id": key, "source_task_id": run.run_id,
                                     "content": RESULT + json.dumps(result)}

    def read_run(self, issue, agent):
        run = self.runs.get(issue)
        if run:
            assert run.agent_id == agent
        return run

    def comments(self, key):
        return self.delivered if key == self.parent else [self.rows[key]["comment"]]

    def comment(self, issue, content, key):
        self.delivered.append({"id": str(uuid4()), "author_type": "member", "author_id": self.operator,
                               "issue_id": issue, "content": content})

    def cancel(self, run):
        self.runs[run.issue_id] = RemoteRun(run.issue_id, run.run_id, run.agent_id, "cancelled", run.runtime_id)


class LivePilot(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.config = load_config(ROOT / "config/live.example.json")
        # 此套 Mock 保留原无平台资源夹具入口，真实资源回读由专用契约测试覆盖。
        for key in ("projectResource", "squadId", "skillId"):
            self.config.pop(key, None)
        self.config["assemblyMode"] = "automatic"
        for index, (role, kind) in enumerate(zip(("leader", "developer", "reviewer"), ("codex", "claude", "kiro")), 3):
            self.config["roles"][role].update(runtime=kind, runtimeId=f"00000000-0000-0000-0000-00000000000{index}",
                                             model="mock-" + kind, accountRef="mock-account",
                                             provider="mock-provider", daemonRef="mock-daemon")
        seed = prepare(self.root / "repo")
        self.config.update(repo=seed["repo"], baseSha=seed["baseSha"])
        self.config["budget"].update(observeSeconds=1, apiRetries=0, reworks=1)
        self.store = Store(self.root / "state", scope(self.config), create=True)
        self.remote = MockRemote(self.config, str(uuid4()), str(uuid4()))
        self.grant = {"bindingMode": "automatic", "modelRunConfirmed": True,
                      "roleAuthorizations": self.config["roles"],
                      "operatorId": self.remote.operator, "parentIssues": [self.remote.parent],
                      "expiresAt": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
                      "operations": ["install", "dispatch", "delivery", "cancel"],
                      "limits": {"agents": 3, "squads": 1, "skills": 1, "issues": 12},
                      "capabilities": {k: {"state": "verified", "evidenceRef": "mock"} for k in
                                       ("installation", "issue.dispatch", "event.consume", "dependency.wait")}}
        self.flags = dict.fromkeys(["issue.dispatch", "event.consume", "dependency.wait", "quality.verify"], True)
        self.archive = self.root / "skill.zip"
        self.grant["skillArchiveSha256"] = build(self.archive, skill=True)["archiveSha256"]

    def install(self):
        plan = installation_plan(self.remote, self.config, self.store)
        return install(self.remote, self.config, self.store, self.grant, plan["planDigest"], self.archive)

    def coord(self, clock=None):
        flags = capability_registry(self.config, self.grant, self.flags)
        return LiveCoordinator(self.store, self.config, self.remote, self.grant, flags, **({"clock": clock} if clock else {}))

    def test_install_repeat_and_foreign_conflict(self):
        self.assertTrue(self.install()["healthy"])
        before = list(self.remote.sent)
        self.assertTrue(self.install()["healthy"])
        self.assertEqual(self.remote.sent, before)
        other = Store(self.root / "other", scope(self.config), create=True)
        self.assertIn("conflict", [r["action"] for r in installation_plan(self.remote, self.config, other)["resources"]])

    def test_assignment_intake_starts_a_single_managed_run(self):
        self.config["assignmentIntake"] = {"case": "live-02"}
        self.install()
        leader = self.store.read()["liveInstall"]["leader"]["id"]
        root = self.remote.rows[self.remote.parent]
        root.update(status="backlog", assignee_type="agent", assignee_id=leader)
        controller = self.coord()
        # 第一轮获得原生分配信号，第二轮恢复同一工作包。
        self.remote.delay = True
        first = poll_assignments(controller)
        second = poll_assignments(self.coord())
        self.assertEqual(first["id"], second["id"])
        self.assertEqual(first["ingress"], "assignment")
        self.assertEqual(len(self.remote.runs), 1)
        self.assertEqual(first["baseSha"], self.config["baseSha"])
        self.assertEqual(self.remote.inputs[next(iter(self.remote.runs))]["parent"], self.remote.parent)

    def test_assignment_ignores_root_native_run_and_active_status(self):
        self.config["assignmentIntake"] = {"case": "live-02"}
        self.install()
        leader = self.store.read()["liveInstall"]["leader"]["id"]
        root = self.remote.rows[self.remote.parent]
        root.update(status="todo", assignee_type="agent", assignee_id=leader)
        self.assertEqual(poll_assignments(self.coord())["status"], "AWAITING_NATIVE_HANDOFF")
        root["status"] = "backlog"
        self.remote.runs[self.remote.parent] = RemoteRun(self.remote.parent, str(uuid4()), leader, "running", None)
        self.assertEqual(poll_assignments(self.coord())["status"], "AWAITING_NATIVE_HANDOFF")
        self.assertEqual(len(self.remote.runs), 1)
        self.assertFalse(self.store.read().get("livePackages"))

    def test_native_hybrid_mixed_runtime_delivery(self):
        self.install()
        coord = self.coord()
        package = coord.submit(self.remote.parent, "live-02")
        result = coord.observe(package["id"], continuous=True, sleep=lambda _: None)
        self.assertEqual(result["status"], "ACCEPTED")
        self.assertEqual(result["evidence"]["sha"], git(self.remote.repo, "rev-parse", "HEAD"))
        self.assertEqual(result["bindings"]["dependency.wait"], "hybrid")
        self.assertEqual({r["runtime"]["type"] for r in result["roles"].values()}, {"codex", "claude", "kiro"})
        reviewer = self.remote.inputs[result["roles"]["reviewer"]["issueId"]]
        self.assertEqual(reviewer["blocker"], result["roles"]["developer"]["issueId"])
        self.assertEqual(len(self.remote.delivered), 1)
        self.assertIn("# 成品交付", self.remote.delivered[0]["content"])
        self.assertEqual(result["deliveryDocument"]["sha"], result["candidateSha"])
        self.assertIn("delivery_review", result["roles"])

    def test_fallback_recovers_lost_receipt_after_observer_restart(self):
        self.install()
        self.grant["capabilities"]["dependency.wait"]["state"] = "unsupported"
        self.remote.lose = True
        coord = self.coord()
        package = coord.submit(self.remote.parent, "live-02")
        self.assertEqual(coord.observe(package["id"])["lastError"], "unknown_outcome")
        result = self.coord().observe(package["id"], continuous=True, sleep=lambda _: None)
        self.assertEqual(result["status"], "ACCEPTED")
        self.assertEqual(result["bindings"]["dependency.wait"], "autonomous_fallback")
        self.assertEqual([r for r in self.remote.sent if r[0] == "issue"],
                         [("issue", "leader"), ("issue", "developer"), ("issue", "reviewer"),
                          ("issue", "leader"), ("issue", "reviewer")])

    def test_independent_rejection_triggers_bounded_rework(self):
        self.install()
        self.remote.defect = True
        coord = self.coord()
        package = coord.submit(self.remote.parent, "live-02")
        result = coord.observe(package["id"], continuous=True, sleep=lambda _: None)
        self.assertEqual((result["status"], result["attempt"]), ("ACCEPTED", 2))

    def test_healthy_run_survives_observation_window_and_can_cancel(self):
        self.install()
        self.remote.delay = True
        now = [100.]
        coord = self.coord(lambda: now[0])
        package = coord.submit(self.remote.parent, "live-02")
        p = coord.observe(package["id"], sleep=lambda value: now.__setitem__(0, now[0] + value))
        self.assertEqual(p["status"], "LEADER")
        self.assertEqual(len(self.remote.runs), 1)
        p = coord.cancel(p["id"])
        self.assertEqual(p["remoteCancellation"], ["cancelled"])
        self.assertEqual(coord.observe(p["id"])["status"], "CANCELLED")


    def test_other_requirement_reaches_different_independent_checks(self):
        self.install()
        self.remote.rows[self.remote.parent]["description"] = "添加成员筛选并呈现空状态。"
        controller = self.coord()
        package = controller.submit(self.remote.parent, "live-01")
        result = controller.observe(package["id"], continuous=True, sleep=lambda _: None)
        self.assertEqual(result["status"], "ACCEPTED")
        self.assertEqual(result["evidence"]["checks"], {"filter-control": True, "empty-state": True})

    def test_code_changes_after_reviewer_block_parent_delivery(self):
        self.install()
        controller = self.coord()
        package = controller.submit(self.remote.parent, "live-02")
        for _ in range(3):
            package = controller.tick(package)
        self.assertEqual(package["status"], "DELIVERY_DRAFT")
        (self.remote.repo / "style.css").write_text("body { margin: 0; }")
        outcome = controller.observe(package["id"], continuous=True, sleep=lambda _: None)
        self.assertEqual((outcome["status"], outcome["reason"]), ("BLOCKED", "stale_evidence"))
        self.assertFalse(self.remote.delivered)


    def test_reviewer_rejects_document_then_rechecks_same_code_sha(self):
        self.install()
        self.remote.bad_document = True
        controller = self.coord()
        package = controller.submit(self.remote.parent, "live-02")
        result = controller.observe(package["id"], continuous=True, sleep=lambda _: None)
        self.assertEqual((result["status"], result["attempt"], result["documentAttempt"]), ("ACCEPTED", 1, 2))
        self.assertEqual(result["candidateSha"], result["deliveryDocument"]["sha"])
        stages = [r["envelope"]["stage"] for r in self.remote.inputs.values()]
        self.assertEqual(stages.count("developer"), 1)
        self.assertEqual(stages.count("delivery_review"), 2)


    def test_untrusted_git_configuration_cannot_enter_verifier(self):
        self.install()
        git(self.remote.repo, "config", "core.fsmonitor", "/invalid-test-hook")
        with self.assertRaisesRegex(EnterpriseError, "固定初始化配置"):
            self.coord().submit(self.remote.parent, "live-02")

    def test_semi_automatic_downgrades_without_creating_or_running(self):
        self.config["assemblyMode"] = "semi-automatic"
        plan = installation_plan(self.remote, self.config, self.store)
        result = install(self.remote, self.config, self.store, self.grant, plan["planDigest"])
        self.assertEqual((result["mode"], result["stage"]), ("manual", "waiting_for_user"))
        self.assertTrue(all(r["status"] == "not_created" for r in result["binding"]["roles"].values()))
        self.assertFalse(self.remote.sent)
        self.assertEqual(self.store.read()["liveInitProgress"]["stage"], "waiting_for_user")

    def test_verified_semi_automatic_creates_unbound_once(self):
        self.config["assemblyMode"] = "semi-automatic"
        self.grant["capabilities"]["agent.create-unbound"] = {"state": "verified", "evidenceRef": "mock"}
        for _ in range(2):
            plan = installation_plan(self.remote, self.config, self.store, unbound_supported=True)
            result = install(self.remote, self.config, self.store, self.grant,
                             plan["planDigest"], unbound_supported=True)
            self.assertEqual(result["mode"], "semi-automatic")
            self.assertTrue(all(r["status"] == "waiting_for_binding" for r in result["binding"]["roles"].values()))
        self.assertEqual(self.remote.sent, [("agent", "create")] * 3)
        self.assertNotIn("liveInstallHealthy", self.store.read())

    def test_manual_discovery_reads_explicit_model_and_preserves_ownership(self):
        from scripts.enterprise.live_runtime import instructions
        from scripts.enterprise.live_binding import role_name
        self.config["assemblyMode"] = "manual"
        for role, spec in self.config["roles"].items():
            self.remote.inventory("agent").append({
                "id": str(uuid4()), "workspace_id": self.config["workspace"], "instructions": instructions(role),
                "name": role_name(role), "permission_mode": "private", "runtime_id": spec["runtimeId"],
                "model": spec["model"]})
            spec["agentId"] = self.remote.inventory("agent")[-1]["id"]
        self.assertTrue(self.install()["healthy"])
        for role in self.config["roles"]:
            self.assertEqual(self.store.read()["liveInstall"][role]["ownership"], "approved-reuse")
        self.assertEqual(self.remote.sent.count(("agent", "create")), 0)
        self.grant["modelRunConfirmed"] = False
        with self.assertRaisesRegex(EnterpriseError, "尚未确认模型"):
            self.coord().submit(self.remote.parent, "live-02")

    def test_automatic_requires_separate_approval(self):
        self.grant.pop("bindingMode")
        with self.assertRaisesRegex(EnterpriseError, "Automatic 需要"):
            self.install()
        self.assertEqual(self.remote.sent, [])

    def test_model_change_pins_running_role_and_requires_new_dispatch_readback(self):
        self.install()
        self.remote.delay = True
        coord = self.coord()
        package = coord.submit(self.remote.parent, "live-02")
        coord.tick(package)
        key = next(iter(self.remote.runs))
        leader = self.remote.inventory("agent")[0]
        leader["model"] = "new-model"
        self.remote.complete(key)
        updated = coord.tick(package)
        self.assertEqual(updated["status"], "DEVELOPER")
        self.assertEqual(updated["roleBindings"]["leader"]["model"], "mock-codex")
        self.remote.inventory("agent")[1]["runtime_id"] = self.config["roles"]["leader"]["runtimeId"]
        with self.assertRaisesRegex(EnterpriseError, "与批准不符"):
            coord.tick(updated)
