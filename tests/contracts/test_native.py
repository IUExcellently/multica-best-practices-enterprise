import subprocess
import unittest
from unittest.mock import patch

from scripts.enterprise.contract import EnterpriseError
from scripts.enterprise.native import DispatchGrant, MulticaNativeProvider


class Native(unittest.TestCase):
    def setUp(self):
        self.client = MulticaNativeProvider("mock-multica")
        workspace = "11111111-1111-1111-1111-111111111111"
        assignee = "22222222-2222-2222-2222-222222222222"
        self.grant = DispatchGrant("SYN-1", assignee, workspace, "intent", "behavior-ref", "approval-ref")
        self.request = {"actionKey": "intent", "issueRef": "SYN-1", "workspaceRef": workspace}

    @patch("scripts.enterprise.native.subprocess.run")
    def test_access_required_before_native_call(self, run):
        for missing in (None, self.grant):
            with self.assertRaises(EnterpriseError):
                self.client.assign_once(missing, {**self.request, "issueRef": "OTHER-1"})
        run.assert_not_called()

    @patch("scripts.enterprise.native.subprocess.run")
    def test_native_readiness_does_not_confirm_completion(self, run):
        run.return_value = subprocess.CompletedProcess([], 0, "{}", "")
        self.assertEqual(self.client.assign_once(self.grant, self.request)["outcome"], "accepted")
        args, _ = run.call_args
        self.assertEqual(args[0][3:6], ["issue", "assign", "SYN-1"])
        self.assertIn("--to-id", args[0])

    @patch("scripts.enterprise.native.subprocess.run", side_effect=subprocess.TimeoutExpired("synthetic", 1))
    def test_native_timeout_is_unknown_and_never_resends(self, run):
        with self.assertRaises(EnterpriseError) as caught:
            self.client.assign_once(self.grant, self.request)
        self.assertEqual(caught.exception.code, "unknown_outcome")
        run.assert_called_once()
