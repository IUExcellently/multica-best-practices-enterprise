"""独立于飞书 SDK 的请求、决定和通知台账。"""
import json
import re
from dataclasses import asdict, dataclass

from ..contract import digest, require, safe_path

REQUEST = "ENTERPRISE_NOTIFY_V1 "
SCOPES = {
    "clarification": {"approve", "option1", "option2", "option3", "reject", "revise"},
    "plan": {"approve", "option1", "option2", "option3", "reject", "revise"},
    "visual-repair": {"fix_all", "fix_p2", "reject", "revise"},
    "acceptance": {"accept", "reject", "revise"},
}
WORDS = {"approve": "同意", "option1": "选1", "option2": "选2", "option3": "选3",
         "fix_all": "修复全部", "fix_p2": "仅修复P2", "accept": "通过", "reject": "拒绝", "revise": "退回修改"}
CATEGORIES = {"clarification": "需求需要澄清", "plan": "研发方案需要决定", "visual-repair": "视觉修复范围需要确认",
              "acceptance": "交付物等待业务验收", "blocked": "研发流程遇到阻塞"}
HASH = re.compile(r"[a-f0-9]{64}")
SHA = re.compile(r"(?:[a-f0-9]{40}|[a-f0-9]{64})")
LABEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}")
CFM = re.compile(r"CFM-[A-F0-9]{16}")


def unique_fields(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "invalid_request", "JSON 字段重复")
    return result


def parse_request(line):
    require(isinstance(line, str) and line.startswith(REQUEST) and len(line) <= 10000,
            "invalid_request", "通知请求格式不符")
    payload = json.loads(line[len(REQUEST):], object_pairs_hook=unique_fields)
    require(isinstance(payload, dict) and set(payload) == {"type", "phase", "flow", "basis", "version", "options"}
            and isinstance(payload["basis"], str) and HASH.fullmatch(payload["basis"]),
            "invalid_request", "通知请求字段不符")
    kind, phase, flow = (payload[key] for key in ("type", "phase", "flow"))
    require(isinstance(kind, str) and kind in CATEGORIES and isinstance(phase, str) and LABEL.fullmatch(phase)
            and flow in ("native", "managed"), "invalid_request", "通知场景不符")
    version, options = payload["version"], payload["options"]
    required = {"clarification": {"requirement"}, "plan": {"requirement", "proposal"},
                "visual-repair": {"requirement", "candidate", "inspection"},
                "acceptance": {"candidate", "document", "qa", "review"}, "blocked": set()}[kind]
    require(isinstance(version, dict) and version.keys() == required and all(
        isinstance(value, str) and (SHA if key == "candidate" else HASH).fullmatch(value)
        for key, value in version.items()), "invalid_request", "版本证据缺失或格式不符")
    require(isinstance(options, dict) and options.keys() <= SCOPES.get(kind, set())
            and (bool(options) == (kind != "blocked")), "invalid_request", "确认动作不符")
    for action, scope in options.items():
        validate_scope(kind, action, scope)
    return payload


def validate_scope(kind, action, scope):
    require(isinstance(scope, dict), "invalid_request", "授权范围格式不符")
    if action in {"accept", "reject", "revise"}:
        require(not scope, "invalid_request", "验收或拒绝不得附加执行范围")
    elif kind == "visual-repair":
        require(set(scope) == {"findings", "paths"} and isinstance(scope["findings"], dict)
                and 0 < len(scope["findings"]) <= 30 and all(
                    LABEL.fullmatch(key) and value in ("P0", "P1", "P2", "P3")
                    and (action != "fix_p2" or value == "P2") for key, value in scope["findings"].items())
                and isinstance(scope["paths"], list) and 0 < len(scope["paths"]) <= 30
                and all(isinstance(path, str) and len(path) <= 220 and safe_path(path)
                        for path in scope["paths"]), "invalid_request", "视觉授权范围或等级不符")
    else:
        require(set(scope) == {"decision"} and isinstance(scope["decision"], str)
                and LABEL.fullmatch(scope["decision"]), "invalid_request", "决定必须对应约定选项")


@dataclass(frozen=True)
class Inbound:
    event: str
    message: str
    parent: str | None
    confirmation: str | None
    command: str
    sent: float
    sender: str | None = None
    body: str | None = None
    chat: str | None = None


TRIAL_MESSAGES = {
    "你好，Multica通知助手，请回复我当前的连接状态。": "你好，我是你的Multica通知助手，飞书双向通信测试成功。",
    "通知助手，你现在还在线吗？": "我在线，已收到你的飞书私聊消息。",
}


def parse_message(text):
    """仅返回约定动作。附加原因和任意文本均不进入台账或模型。"""
    if not isinstance(text, str) or len(text) > 512:
        return None, "invalid"
    text = text.strip().rstrip("。")
    if text in ("待确认", "阻塞", "连接测试"):
        return None, {"待确认": "waiting", "阻塞": "blocked", "连接测试": "ping"}[text]
    match = re.fullmatch(r"(?:(CFM-[a-fA-F0-9]{16})\s+)?([^，,:：\n]+)(?:[，,]原因[：:][^\n]{1,240})?", text)
    if not match:
        return None, "invalid"
    code, word = match.groups()
    aliases = {value: key for key, value in WORDS.items()}
    aliases.update({"可以": "approve", "继续": "approve"})
    if "原因" in text and word not in ("退回修改", "拒绝"):
        return None, "invalid"
    return code.upper() if code else None, aliases.get(word, "invalid")


class Ledger:
    def __init__(self, store):
        self.store = store

    def register(self, request, now, ttl):
        key = digest([request["workspace"], request["project"], request["issue"], request["author"], request["payload"]])
        kind = request["payload"]["type"]
        confirmation = "CFM-" + key[:16].upper() if kind != "blocked" else None
        with self.store.transaction() as state:
            notices = state.setdefault("notices", {})
            existing = notices.get(key)
            if existing:
                # 同内容的新评论只更新当前来源，保持同一通知和确认状态。
                if request["sourceTime"] > existing["sourceTime"]:
                    for field in ("comment", "sourceTime", "issueRevision"):
                        existing[field] = request[field]
                return key
            require(not confirmation or all(row["confirmation"] != confirmation for row in notices.values()),
                    "state_conflict", "确认编号出现冲突")
            notices[key] = {**request, "confirmation": confirmation, "created": now, "expires": request["sourceTime"] + ttl,
                            "status": "pending", "resume": "waiting", "channels": {}}
        return key

    def enqueue(self, event, now):
        with self.store.transaction() as state:
            events = state.setdefault("inbound", {})
            messages = state.setdefault("inboundMessages", {})
            if event.event in events or event.message in messages:
                return False
            events[event.event] = {**asdict(event), "time": now, "state": "queued"}
            messages[event.message] = event.event
            return True

    def resolve(self, event_id, approver, allowed, current, now):
        """current 只含本轮平台验证仍有效的通知键。持久化动作和消费事件同一事务。"""
        with self.store.transaction() as state:
            event = state["inbound"][event_id]
            if event["state"] != "queued":
                return event["state"]
            candidates = {key: row for key, row in state.get("notices", {}).items()
                          if row["confirmation"] and row["status"] == "pending" and key in current
                          and now < row["expires"] and row["sourceTime"] <= event["sent"] < row["expires"]}
            candidates = self.match_reply(candidates, event)
            outcome = self.record_decision(candidates, event, approver, allowed, now)
            event["state"] = outcome
            return outcome

    @staticmethod
    def match_reply(candidates, event):
        for field, value in (("confirmation", event["confirmation"]), ("parent", event["parent"])):
            if not value:
                continue
            if field == "confirmation":
                candidates = {key: row for key, row in candidates.items() if row[field] == value}
            else:
                candidates = {key: row for key, row in candidates.items() if any(
                    row["channels"].get(channel, {}).get("messageId") == value for channel in ("feishu", "nudge"))}
        return candidates

    @staticmethod
    def record_decision(candidates, event, approver, allowed, now):
        if event["command"] in {"waiting", "blocked", "ping"}:
            return event["command"]
        if len(candidates) != 1:
            return "ambiguous" if len(candidates) > 1 else "no-current-confirmation"
        key, row = next(iter(candidates.items()))
        kind = row["payload"]["type"]
        command = event["command"]
        if command not in row["payload"]["options"] or command not in allowed.get(kind, ()):
            return "not-allowed"
        row["status"] = "decided"
        row["decision"] = {"action": command, "scope": row["payload"]["options"][command], "approver": approver,
                           "at": now, "message": event["message"], "event": event["event"]}
        event["key"] = key
        return "recorded"

    def begin(self, section, key, channel, now):
        with self.store.transaction() as state:
            row = state[section][key]
            data = row.setdefault("channels", {}).setdefault(channel, {"status": "pending", "attempts": 0})
            if data["status"] not in ("pending", "retryable") or data["attempts"] >= 2:
                return False
            if data.get("at", 0) and now - data["at"] < 30:
                return False
            data.update(status="sending", attempts=data["attempts"] + 1, at=now)
            return True

    def finish(self, section, key, channel, receipt, now):
        with self.store.transaction() as state:
            entry = state[section][key]["channels"][channel]
            require(entry["status"] == "sending", "state_conflict", "消息回执与发送状态不符")
            entry.update(receipt, at=now)

    def recover(self, now):
        with self.store.transaction() as state:
            for section in ("notices", "inbound", "setupTests"):
                for row in state.get(section, {}).values():
                    for receipt in row.get("channels", {}).values():
                        if receipt["status"] == "sending":
                            receipt.update(status="unknown", at=now)

    def expire(self, now):
        with self.store.transaction() as state:
            for row in state.get("notices", {}).values():
                if row["confirmation"] and row["status"] == "pending" and now >= row["expires"]:
                    row["status"] = "expired"

    def update(self, section, key, **values):
        with self.store.transaction() as state:
            state[section][key].update(values)
