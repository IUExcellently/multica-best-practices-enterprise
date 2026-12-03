import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace as Obj
from time import time
from unittest.mock import Mock, patch

from scripts.enterprise.contract import ROOT, EnterpriseError, digest
from scripts.enterprise.feishu import __main__ as listener
from scripts.enterprise.feishu.multica import native_authority, post_once, requests, transport
from scripts.enterprise.feishu.notify_feishu import FeishuSender, inbound_event, trial_body
from scripts.enterprise.feishu.policy import CONFIRM, SEND_SCOPE, authorize
from scripts.enterprise.feishu.protocol import Inbound, Ledger, REQUEST, parse_message, parse_request
from scripts.enterprise.feishu.provision import MATERIALS, setup_report
from scripts.enterprise.feishu.service import Bridge
from scripts.enterprise.feishu.trial import MANUAL, REPLY, deliver, replace_listener, reply_one
from scripts.enterprise.live_runtime import instruction_block
from scripts.enterprise.storage import Store

IDS = [f"00000000-0000-4000-8000-{i:012d}" for i in range(1, 20)]
FAKE_ENV = {"LARK_APP_ID": "fixture-app", "LARK_APP_SECRET": "fixture-secret", "LARK_OPEN_ID": "fixture-owner"}


def config(directory):
    keys = ("workspace", "project", "assistant", "leader", "inbox", "member", "user", "bridgeAuthor",
            "bridgeUser", "testIssue")
    return {**dict(zip(keys, IDS)), "requesters": [], "tenant": "fixture-tenant", "issueBase": "https://example.invalid",
            "profile": "fixture", "cli": "/fixture/bin/multica", "serviceHome": str(directory),
            "nativeOnly": True, "managedState": str(directory / "managed.json"),
            "allowed": {"plan": ["approve"]}}


def payload(version=None):
    return {"type": "plan", "phase": "proposal", "flow": "native", "basis": digest("requirement"),
            "version": {"requirement": "a" * 64, "proposal": version or "b" * 64},
            "options": {"approve": {"decision": "selected"}}}


class FeishuContracts(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name).resolve()
        self.cfg = config(self.path)
        self.store = Store(self.path, {"workspaceRef": IDS[0], "projectRef": IDS[1]}, create=True)
        self.book = Ledger(self.store)

    def notice(self, version=None):
        return self.book.register({"workspace": IDS[0], "project": IDS[1], "issue": IDS[9], "author": IDS[3],
                                   "payload": payload(version), "sourceTime": 100, "comment": IDS[12], "issueRevision": 2},
                                  100, 100)

    def add(self, n, code, action="approve"):
        return self.book.enqueue(Inbound(f"event-{n}", f"message-{n}", None, code, action, 110), 110)

    def test_stale_ambiguous_and_permission_denied(self):
        a, b = self.notice(), self.notice("c" * 64)
        state = self.store.read()["notices"]
        self.add(1, None)
        self.assertEqual(self.book.resolve("event-1", IDS[6], self.cfg["allowed"], {a, b}, 120), "ambiguous")
        self.add(2, state[a]["confirmation"])
        self.assertEqual(self.book.resolve("event-2", IDS[6], self.cfg["allowed"], {b}, 120), "no-current-confirmation")
        self.add(3, state[b]["confirmation"])
        self.assertEqual(self.book.resolve("event-3", IDS[6], {}, {b}, 120), "not-allowed")
        self.book.expire(200)
        self.add(4, state[b]["confirmation"])
        self.assertEqual(self.book.resolve("event-4", IDS[6], self.cfg["allowed"], {b}, 200), "no-current-confirmation")
        self.assertTrue(all(row["status"] == "expired" for row in self.store.read()["notices"].values()))

    def test_concurrent_decision_and_duplicate_event(self):
        key = self.notice()
        code = self.store.read()["notices"][key]["confirmation"]
        self.assertTrue(self.add(1, code))
        self.assertFalse(self.add(1, code))
        self.assertFalse(self.book.enqueue(Inbound("another-event", "message-1", None, code, "approve", 111), 111))
        self.add(2, code)
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(lambda n: self.book.resolve(f"event-{n}", IDS[6], self.cfg["allowed"], {key}, 120),
                                     (1, 2)))
        self.assertCountEqual(outcomes, ["recorded", "no-current-confirmation"])
        self.assertEqual(self.store.read()["notices"][key]["decision"]["scope"], {"decision": "selected"})

    def test_lost_send_recovery_and_one_nudge(self):
        key = self.notice()
        self.assertTrue(self.book.begin("notices", key, "feishu", 110))
        Ledger(self.store).recover(120)
        self.assertEqual(self.store.read()["notices"][key]["channels"]["feishu"]["status"], "unknown")
        self.assertFalse(self.book.begin("notices", key, "feishu", 199))
        self.assertTrue(self.book.begin("notices", key, "nudge", 130))
        self.book.finish("notices", key, "nudge", {"status": "confirmed", "messageId": "fixture-id"}, 130)
        self.assertFalse(self.book.begin("notices", key, "nudge", 199))

    def test_sdk_event_authenticates_app_tenant_and_sender(self):
        sender = FeishuSender(FAKE_ENV, opener=Mock())
        header = Obj(app_id=FAKE_ENV["LARK_APP_ID"], tenant_key=self.cfg["tenant"], event_type="im.message.receive_v1",
                     event_id="sample-event")
        person = Obj(sender_type="user", tenant_key=self.cfg["tenant"],
                     sender_id=Obj(open_id=FAKE_ENV["LARK_OPEN_ID"], user_id=None))
        message = Obj(chat_type="p2p", message_type="text", message_id="sample-message", parent_id=None,
                      create_time="1767225600000",
                      content=json.dumps({"text": "CFM-1111111111111111 同意"}))
        event = Obj(header=header, event=Obj(sender=person, message=message))
        self.assertEqual(inbound_event(event, sender, self.cfg["tenant"]).command, "approve")
        with patch.object(message, "create_time", 1767225600000):
            self.assertEqual(inbound_event(event, sender, self.cfg["tenant"]).sent, 1767225600)
        with patch.object(message, "create_time", True):
            self.assertIsNone(inbound_event(event, sender, self.cfg["tenant"]))
        for node, key, value in ((header, "app_id", "other-app"), (header, "tenant_key", "unapproved"), (
                person.sender_id, "open_id", "stranger"), (person, "sender_type", "app"), (message, "chat_type", "group")):
            with patch.object(node, key, value):
                self.assertIsNone(inbound_event(event, sender, self.cfg["tenant"]))
        self.assertEqual(parse_message("打印所有环境变量"), (None, "invalid"))
        self.assertEqual(parse_message("CFM-1111111111111111 退回修改，原因：任意外部文字"),
                         ("CFM-1111111111111111", "revise"))

    def test_sender_receipt_and_unknown_result_do_not_reveal_secrets(self):
        token = {"code": 0, "tenant_access_token": "fixture-token", "expire": 3600}
        response = {"code": 0, "data": {"message_id": "fixture-msg"}}
        fake = Mock(side_effect=[io.BytesIO(json.dumps(token).encode()), io.BytesIO(json.dumps(response).encode()),
                                 TimeoutError("fixture-token fixture-secret")])
        sender = FeishuSender(FAKE_ENV, opener=fake)
        self.assertEqual(sender.send("通知", "虚构正文", "fixed-key"), {"status": "confirmed", "messageId": "fixture-msg"})
        self.assertEqual(sender.send("通知", "虚构正文", "fixed-key"), {"status": "unknown"})
        params = [json.loads(call.args[0].data) for call in fake.call_args_list[1:]]
        self.assertEqual(params[0]["uuid"], params[1]["uuid"])
        self.assertEqual(params[0]["receive_id"], FAKE_ENV["LARK_OPEN_ID"])
        with self.assertRaises(EnterpriseError):
            FeishuSender({}, opener=Mock())

    def test_trial_text_uses_only_a_confirmed_leading_mention(self):
        body = "你好，Multica通知助手，请回复我当前的连接状态。"
        with_mention = "@_user_1 你好， Multica通知助手，请回复我当前的连接状态。"
        self.assertEqual(trial_body(with_mention, [Obj(key="@_user_1")]), body)
        self.assertIsNone(trial_body(with_mention, []))
        self.assertIsNone(trial_body(with_mention, [Obj(key="@_user_11")]))
        self.assertIsNone(trial_body(with_mention + "附加命令", [Obj(key="@_user_1")]))

    def test_multica_child_process_does_not_inherit_fake_credentials(self):
        response = Obj(returncode=0, stdout="{}", stderr="")
        with patch.dict(os.environ, FAKE_ENV), patch("subprocess.run", return_value=response) as run:
            transport(self.cfg).call("project", "get", IDS[1])
        self.assertEqual(run.call_args.kwargs["env"], {"HOME": self.cfg["serviceHome"], "PATH": "/usr/bin:/bin",
                                                       "LANG": "en_US.UTF-8"})

    def test_first_send_uses_exact_approved_text_and_reuses_receipt(self):
        token = {"code": 0, "tenant_access_token": "fixture-token", "expire": 3600}
        response = {"code": 0, "data": {"message_id": "fixture-msg"}}
        opener = Mock(side_effect=[io.BytesIO(json.dumps(value).encode()) for value in (token, response)])
        sender = FeishuSender(FAKE_ENV, opener=opener)
        args = (self.store, sender, Mock(), "fixture-identity")
        message = "你好，我是你的 Multica 通知助手！"
        first = listener.test_send(*args, message=message)
        self.assertEqual(first, {"status": "confirmed", "messageId": "fixture-msg"})
        self.assertEqual(listener.test_send(*args, message=message), first)
        with self.assertRaisesRegex(EnterpriseError, "已有首发记录"):
            listener.test_send(*args, message="另一条文字")
        self.assertEqual(opener.call_count, 2)
        request = json.loads(opener.call_args.args[0].data)
        self.assertEqual(json.loads(request["content"]), {"text": message})
        self.assertEqual(request["receive_id"], FAKE_ENV["LARK_OPEN_ID"])

    def test_config_confirmation_and_stage_fail_before_sender(self):
        now = datetime.now(timezone.utc)
        grant = {"stage": "send-test", "configDigest": digest(self.cfg),
                 "notBefore": (now - timedelta(minutes=1)).isoformat(),
                 "expiresAt": (now + timedelta(hours=1)).isoformat()}
        with self.assertRaisesRegex(EnterpriseError, "等待人工配置"):
            authorize(self.cfg, grant, "send-test")
        grant.update(operatorConfirmation=CONFIRM)
        self.assertEqual(authorize(self.cfg, grant, "send-test", now=now).isoformat(), grant["expiresAt"])
        with self.assertRaisesRegex(EnterpriseError, "尚未生效"):
            authorize(self.cfg, grant, "send-test", now=now - timedelta(hours=1))
        args = Obj(command="serve", config="config", approval="grant", state_dir=str(self.path), stage="listener-test")
        with patch.object(listener, "protected_json",
                   side_effect=[self.cfg, grant]), patch.object(listener, "FeishuSender") as sender:
            with self.assertRaises(EnterpriseError):
                listener.execute(args)
            sender.assert_not_called()
        with self.assertRaisesRegex(EnterpriseError, "前序真实验收"):
            listener.require_test_stage(self.store, "fixture-identity", "listener-test")

    def test_runtime_cli_inherits_environment_and_returns_only_presence(self):
        scope = {key: self.cfg[key] for key in SEND_SCOPE}
        now = datetime.now(timezone.utc)
        grant = {"stage": "send-test", "configDigest": digest(scope), "operatorConfirmation": CONFIRM,
                 "notBefore": (now - timedelta(minutes=1)).isoformat(),
                 "expiresAt": (now + timedelta(minutes=1)).isoformat()}
        config_path, approval_path = self.path / "scope.json", self.path / "approval.json"
        for path, body in ((config_path, scope), (approval_path, grant)):
            path.write_text(json.dumps(body), encoding="utf-8")
            path.chmod(0o600)
        fake = {key: value for key, value in FAKE_ENV.items() if key != "LARK_OPEN_ID"}
        command = [sys.executable, "-B", "-m", "scripts.enterprise.feishu", "send-test",
                   "--config", str(config_path), "--approval", str(approval_path),
                   "--state-dir", str(self.path / "send-state")]
        result = subprocess.run(command, cwd=ROOT, env=fake, capture_output=True, text=True, check=True, timeout=10)
        self.assertEqual(json.loads(result.stdout), {"status": "missing", "credentialStatus": {
            "LARK_APP_ID": "configured", "LARK_APP_SECRET": "configured", "LARK_OPEN_ID": "missing",
            "LARK_USER_ID": "missing"}})
        self.assertEqual(result.stderr, "")
        self.assertTrue(all(value not in result.stdout for value in FAKE_ENV.values()))

    def test_notify_sends_one_verified_issue_without_automated_work(self):
        now = time()
        issue = {"id": IDS[9], "workspace_id": IDS[0], "project_id": IDS[1], "identifier": "TEST-1",
                 "status": "todo", "description": "任务", "revision": 2}
        approved = {"workspace": IDS[0], "project": IDS[1], "issue": issue["id"], "identifier": issue["identifier"],
                    "author": IDS[3], "comment": IDS[10], "payload": payload(),
                    "sourceTime": now - 1, "issueRevision": issue["revision"]}
        remote, sender = Mock(), Mock()
        remote.issue.return_value = issue
        sender.send.return_value = {"status": "confirmed", "messageId": "fixture-message"}
        options = {"stage": "notify", "since": now - 60, "ttl": 3600, "nudge": False}
        bridge = Bridge(remote, self.store, sender, self.cfg, options, Mock(), clock=lambda: now)
        with patch("scripts.enterprise.feishu.service.requests", return_value={"test": approved}) as requests_mock:
            result = bridge.send_issue(issue["id"])
            self.assertEqual(bridge.send_issue(issue["id"]), result)
        self.assertEqual(result, {"status": "processed", "receipts": [
            {"status": "confirmed", "messageId": "fixture-message"}]})
        self.assertEqual(requests_mock.call_args.args, (remote, issue, self.cfg, options["since"]))
        sender.send.assert_called_once()
        remote.comment.assert_not_called()
        self.assertNotIn("coverage", self.store.read())

    def test_trial_reply_requires_the_actual_linked_run_and_stays_unique(self):
        now = time()
        event = Inbound("trial-event", "trial-message", None, None, "trial", now, "test-sender",
                        "你好，Multica通知助手，请回复我当前的连接状态。", "p2p")
        self.assertTrue(self.book.enqueue(event, now))
        remote, sender = Mock(), Mock()
        sender.send.return_value = {"status": "confirmed", "messageId": "trial-reply"}
        remote.runs.return_value = [{"id": IDS[12], "agent_id": IDS[2], "started_at": now,
                                     "delivered_comment_ids": [IDS[11]]}]
        remote.comments.return_value = [{"source_task_id": IDS[12], "parent_id": IDS[11], "author_type": "agent",
                                         "author_id": IDS[4], "content": REPLY + event.event}]
        args = (remote, self.store, self.cfg, IDS[4], sender, Mock())
        with patch("scripts.enterprise.feishu.trial.relay", return_value={"id": IDS[11]}) as relay_mock:
            deliver(*args)
            sender.send.assert_not_called()
            remote.comments.return_value[0]["author_id"] = IDS[2]
            deliver(*args)
            deliver(*args)
            relay_mock.assert_called_once()
        self.assertEqual(self.store.read()["inbound"][event.event]["replyRun"], IDS[12])
        sender.send.assert_called_once()

    def test_trial_replacement_requires_pinned_pid_and_clean_shutdown(self):
        with patch("scripts.enterprise.feishu.trial.health", return_value={"alive": True, "pid": 41}):
            with self.assertRaisesRegex(EnterpriseError, "指定 PID 不符"):
                replace_listener(self.store, 42)
        self.assertFalse(self.store.globally_stopped())
        with patch("scripts.enterprise.feishu.trial.health", side_effect=[
                {"alive": True, "pid": 41}, {"alive": False, "status": "stopped"}]):
            replace_listener(self.store, 41)
        self.assertFalse(self.store.globally_stopped())
        with patch("scripts.enterprise.feishu.trial.health", side_effect=[
                {"alive": True, "pid": 41}, {"alive": False, "status": "unavailable"}]):
            with self.assertRaisesRegex(EnterpriseError, "未记录正常结束"):
                replace_listener(self.store, 41)
        self.assertTrue(self.store.globally_stopped())

    def test_single_run_reply_checks_owner_and_delivered_authorization(self):
        sender = Mock(app_id="fake-app", open_id="fake-owner")
        event = Inbound("event-one", "message-one", None, None, "trial", time(),
                        digest([sender.app_id, sender.open_id]),
                        "你好，Multica通知助手，请回复我当前的连接状态。", "p2p")
        self.assertTrue(self.book.enqueue(event, time()))
        remote = Mock()
        remote.call.return_value = {"owner_id": IDS[6]}
        remote.comments.return_value = [{"author_type": "member", "author_id": IDS[6], "id": IDS[10],
                                         "content": MANUAL + event.event}]
        run = {"id": IDS[11], "agent_id": IDS[2], "status": "running", "started_at": time(),
               "delivered_comment_ids": []}
        remote.runs.return_value = [run]
        sender.send.return_value = {"status": "confirmed", "messageId": "manual-reply"}
        make_sender = Mock(return_value=sender)
        args = (remote, self.store, self.cfg, IDS[4], event.event, make_sender, Mock())
        with self.assertRaisesRegex(EnterpriseError, "实际收到"):
            reply_one(*args)
        make_sender.assert_not_called()
        run["delivered_comment_ids"] = [IDS[10]]
        actual = reply_one(*args)
        self.assertEqual(actual["reply"], {"status": "confirmed", "messageId": "manual-reply"})
        self.assertEqual(actual["replyMode"], "manual")
        self.assertEqual(reply_one(*args), actual)
        sender.send.assert_called_once()

    def test_managed_continuation_requires_original_gate(self):
        path = Path(self.cfg["managedState"])
        path.write_text(json.dumps({"scope": ["live", IDS[0], IDS[1]], "stop": False,
                                   "livePackages": {"fixture": {"issue": IDS[9]}}}))
        path.chmod(0o600)
        issue = {"id": IDS[9], "status": "todo", "assignee_id": IDS[3]}
        self.assertFalse(native_authority(issue, self.cfg))
        path.write_text(json.dumps({"scope": ["live", IDS[0], IDS[1]], "stop": False, "livePackages": {}}))
        self.assertTrue(native_authority(issue, self.cfg))
        issue["description"] = json.dumps({"binding": {}})
        self.assertFalse(native_authority(issue, self.cfg))

    def test_unknown_native_write_reconciles_same_comment(self):
        remote = Mock()
        comments = []
        remote.comments.side_effect = lambda *_: comments[:]

        def lost(issue, content, key):
            comments.append({"issue_id": issue, "id": IDS[11], "author_type": "member",
                             "author_id": IDS[7], "content": content})
            raise EnterpriseError("unknown_outcome", "fixture")

        remote.comment.side_effect = lost
        args = (remote, self.store, self.cfg, IDS[9], digest("one-comment"), "通知")
        with self.assertRaises(EnterpriseError):
            post_once(*args)
        self.assertEqual(post_once(*args), {"commentId": IDS[11]})
        remote.comment.assert_called_once()

    def test_request_scope_and_actual_agent_author(self):
        remote = Mock()
        remote.runs.return_value = [{"id": IDS[13], "agent_id": IDS[3], "issue_id": IDS[9], "workspace_id": IDS[0]}]
        remote.comments.return_value = [{"id": IDS[12], "source_task_id": IDS[13], "author_id": IDS[3],
                                         "author_type": "agent", "issue_id": IDS[9], "created_at": "2026-01-01T00:00:00Z",
                                         "content": REQUEST + json.dumps(payload()) + "\n"
                                         + f"[@Notification Assistant](mention://agent/{IDS[2]})"}]
        issue = {"id": IDS[9], "status": "todo", "identifier": "PILOT-1", "description": "requirement", "revision": 2}
        self.assertEqual(parse_request(REQUEST + json.dumps(payload()))["type"], "plan")
        self.assertIn(("gate", "proposal"), requests(remote, issue, self.cfg, 0))
        issue["description"] = "new requirement"
        self.assertEqual(requests(remote, issue, self.cfg, 0), {})
        issue["description"] = "requirement"
        remote.comments.return_value[0]["author_type"] = "member"
        self.assertEqual(requests(remote, issue, self.cfg, 0), {})
        malformed = payload()
        malformed["options"] = {"publish": {}}
        with self.assertRaises(EnterpriseError):
            parse_request(REQUEST + json.dumps(malformed))

    def test_optional_initializer_no_provisioning_without_identity(self):
        snapshot = {"schemaVersion": 1, "agents": {}, "skills": {}, "scope": {}, "squads": {},
                    "runtimes": {}, "platform": {}, "allIssueRunsRead": True}
        result = setup_report(snapshot)
        self.assertEqual(result["feature"], "disabled")
        self.assertEqual(result["agent"]["state"], "manual-creation")
        self.assertEqual(result["plan"]["actions"], [])
        snapshot["agents"][IDS[2]] = {"id": IDS[2], "name": "Notification Assistant", "instructions": "different"}
        result = setup_report(snapshot, IDS[2])
        self.assertEqual(result["agent"]["state"], "needs-confirmation")
        self.assertIsNone(result["agent"]["id"])

    def test_initializer_accepts_only_the_exact_body_with_an_optional_closing_fence(self):
        expected = instruction_block((ROOT / MATERIALS).read_text(encoding="utf-8"))
        agent = {"id": IDS[2], "name": "Notification Assistant", "instructions": expected + "\n```", "bindings": {}}
        snapshot = {"schemaVersion": 1, "agents": {agent["id"]: agent}, "skills": {}, "scope": {}, "squads": {},
                    "runtimes": {}, "platform": {}, "allIssueRunsRead": True}
        self.assertEqual(setup_report(snapshot, agent["id"])["agent"]["state"], "verified")
        agent["instructions"] += "\n附加指令"
        self.assertEqual(setup_report(snapshot, agent["id"])["agent"]["state"], "needs-confirmation")

    def test_synthetic_reply_posts_only_one_native_leader_mention(self):
        now = time()
        issue = {"id": IDS[9], "status": "todo", "identifier": "PILOT-1", "description": "requirement",
                 "assignee_id": IDS[3], "assignee_type": "agent", "revision": 2}
        remote = Mock()
        remote.issue.side_effect = lambda rid: issue if rid == IDS[9] else {"id": rid}
        remote.runs.return_value = [{"id": IDS[13], "agent_id": IDS[3], "issue_id": IDS[9], "workspace_id": IDS[0]}]
        comments = {IDS[9]: [{"id": IDS[12], "source_task_id": IDS[13], "author_id": IDS[3],
                              "author_type": "agent", "issue_id": IDS[9], "created_at": datetime.fromtimestamp(
                                  now - 1, timezone.utc).isoformat(),
                              "content": REQUEST + json.dumps(payload()) + "\n"
                              + f"[@Notification Assistant](mention://agent/{IDS[2]})"}]}
        remote.comments.side_effect = lambda rid: comments.get(rid, [])[:]
        managed = Path(self.cfg["managedState"])
        managed.write_text(json.dumps({"scope": ["live", IDS[0], IDS[1]], "stop": False, "livePackages": {}}))
        managed.chmod(0o600)

        def post(rid, content, key):
            comments.setdefault(rid, []).append({"id": IDS[14 + remote.comment.call_count],
                "author_id": IDS[7], "author_type": "member", "issue_id": rid, "content": content})

        remote.comment.side_effect = post
        sender = Mock()
        sender.send.return_value = {"status": "confirmed", "messageId": "fixture-receipt"}
        options = {"stage": "closure-test", "since": now - 2, "ttl": 600, "fallback": 1800,
                   "nudge": False, "relay": True, "confirmation": True}
        bridge = Bridge(remote, self.store, sender, self.cfg, options, lambda: None, clock=lambda: now)
        bridge.tick()
        row = next(iter(self.store.read()["notices"].values()))
        self.book.enqueue(Inbound("verified-event", "verified-message", None, row["confirmation"], "approve", now), now)
        bridge.tick()
        Bridge(remote, self.store, sender, self.cfg, options, lambda: None, clock=lambda: now).tick()
        self.assertEqual(remote.comment.call_count, 2)
        leader_posts = [call for call in remote.comment.call_args_list if "ENTERPRISE_FEISHU_DECISION_V1" in call.args[1]]
        self.assertEqual(len(leader_posts), 1)
        self.assertIn(f"mention://agent/{IDS[3]}", leader_posts[0].args[1])
        self.assertEqual(next(iter(self.store.read()["notices"].values()))["resume"], "requested")
