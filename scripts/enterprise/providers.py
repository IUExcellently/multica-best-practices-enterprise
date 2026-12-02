"""按作用域选择能力；本地试点传输拥有独立 Run 账本。"""
import json
from datetime import datetime, timezone
from pathlib import Path

from .contract import EnterpriseError, digest, require
from .storage import atomic_write, lock

CAPABILITIES = ("issue.dispatch", "dependency.wait", "event.wakeup", "handoff.next",
                "event.consume", "worktree.isolate", "package.recover", "skill.load", "quality.verify")
ORDER = ("native", "hybrid", "autonomous_fallback", "manual_recovery")
UNSAFE = {"permission_denied", "unknown_outcome", "ownership_unreleased", "state_conflict"}
UNPROVEN = {"unknown", "temporarily_unavailable"}
REASONS = UNSAFE | UNPROVEN | {"unsupported", "partial"}


def resolve(candidates, reason=None):
    if reason in UNSAFE | UNPROVEN or reason is not None and reason not in REASONS:
        return "unavailable"
    eligible = {
        "unsupported": ("autonomous_fallback", "manual_recovery"),
        "partial": ("hybrid", "manual_recovery"),
    }.get(reason, ORDER)
    return next((kind for kind in eligible if candidates.get(kind) is True), "unavailable")


def registry(evidence, scope, profile=None, capabilities=CAPABILITIES):
    fingerprint = digest({"scope": scope, "evidence": evidence, "profile": profile})
    now = datetime.now(timezone.utc).isoformat()
    output = {}
    for capability in capabilities:
        detail = evidence.get(capability, {})
        candidates = detail.get("verified", {})
        reason = detail.get("reason")
        selected = resolve(candidates, reason)
        availability = ("partial" if selected == "manual_recovery" else
                        "available" if selected != "unavailable" else
                        reason if reason in REASONS else "unknown")
        output[capability] = {
            "capabilityId": capability, "availability": availability,
            "nativeSupported": detail.get("nativeSupported", "unknown"),
            "nativeVerified": candidates.get("native") is True,
            "fallbackAvailable": candidates.get("autonomous_fallback") is True,
            "requiredPermissions": detail.get("permissions", ["scoped-access"]),
            "candidates": [kind for kind in ORDER if kind in candidates],
            "selectedProvider": selected,
            "fingerprint": fingerprint, "evidence": detail.get("source", "none"),
            "lastCheckedAt": now, "degradationReason": reason,
        }
    return output


def synthetic_registry(config):
    native = config["providerProfile"] == "synthetic_native"
    evidence = {key: {"verified": {"autonomous_fallback": True},
                      "source": "local-fixture-contract"} for key in CAPABILITIES}
    for key in ("issue.dispatch", "event.consume"):
        evidence[key]["verified"] = {"native": True}
    for key in ("dependency.wait", "event.wakeup", "handoff.next"):
        evidence[key]["nativeSupported"] = native
        if native:
            evidence[key]["verified"].update({"native": key != "dependency.wait", "hybrid": True})
    evidence["skill.load"] = {"source": "real-run-unverified", "reason": "unknown"}
    return registry(evidence, [config["workspaceRef"], config["projectRef"]], config["providerProfile"])


class LocalTransport:
    """模拟独立平台权威，动作 ID 稳定；故障只在合成测试注入。"""

    def __init__(self, directory, fault=None):
        self.file = Path(directory) / "synthetic-runs.json"
        self.mutex = Path(directory) / ".synthetic.lock"
        self.fault = fault

    def read(self):
        require(not self.file.is_symlink(), "path_denied", "Run 账本路径无效")
        return json.loads(self.file.read_text()) if self.file.exists() else {}

    def lookup(self, action_key):
        if self.fault == "read_failure":
            raise EnterpriseError("temporarily_unavailable", "合成状态读取失败")
        with lock(self.mutex):
            return self.read().get(action_key)

    def native_released(self, action_key):
        # 模拟平台的终态放行，其中取消不满足企业独立成功门。
        record = self.lookup(action_key)
        return bool(record and record["status"] in {"passed", "failed", "cancelled"})

    def dispatch(self, request):
        key = request["actionKey"]
        with lock(self.mutex):
            runs = self.read()
            if key in runs:
                require(runs[key]["request"] == request, "action_conflict", "动作键已绑定其他参数")
                return runs[key]
            if self.fault == "before_send":
                raise EnterpriseError("unknown_outcome", "发出前中断，需要回读")
            record = {"runId": digest(key)[:24], "request": request, "status": "queued"}
            runs[key] = record
            atomic_write(self.file, runs)
            if self.fault == "lost_receipt":
                raise EnterpriseError("unknown_outcome", "已受理但回执丢失")
            return record

    def finish(self, key, result):
        with lock(self.mutex):
            runs = self.read()
            record = runs[key]
            require(record["status"] == "queued" or record.get("result") == result,
                    "state_conflict", "同一 Run 出现不同终态")
            record.update(status=result["outcome"], result=result)
            atomic_write(self.file, runs)
            return record
