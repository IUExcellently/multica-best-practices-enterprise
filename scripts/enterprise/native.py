"""经批准的原生指派适配边界，本地入口不会构造真实授权。"""
import json
import re
import subprocess
from dataclasses import dataclass

from .contract import EnterpriseError, require
from .platform import MulticaReadProvider

ISSUE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,63}")
UUID = re.compile(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")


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
