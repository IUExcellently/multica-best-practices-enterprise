"""常驻通信工作循环。飞书回调只校验并持久化，不等待 Multica Run。"""
from time import time

from ..contract import EnterpriseError, digest, require
from .multica import (ASSISTANT, leader_progress, mention, open_issue, post_once, project_issues,
                      publish_decision, requests)
from .notify_feishu import inbound_event
from .protocol import CATEGORIES, WORDS, Ledger


def render(row, link, nudge=False):
    payload = row["payload"]
    kind = payload["type"]
    title = "催办" if nudge else "待终审" if kind == "acceptance" else "待拍板" if row["confirmation"] else "通知"
    body = [f'{row["identifier"]} · {CATEGORIES[kind]}', link]
    if row["confirmation"]:
        body.append("确认编号 " + row["confirmation"])
        for action, scope in payload["options"].items():
            label = WORDS[action]
            if "findings" in scope:
                label += f"（{len(scope['findings'])} 个问题、{len(scope['paths'])} 个路径）"
            body.append(f'{row["confirmation"]} {label}')
        if payload["flow"] == "managed":
            body.append("当前任务须在 Multica 完成人工门禁。")
    return f"【{title}】【通知助手】", "\n".join(body)


class Bridge:
    def __init__(self, remote, store, sender, config, options, check_active, *, clock=time):
        self.remote, self.store, self.sender, self.config = remote, store, sender, config
        self.options, self.check_active, self.clock = options, check_active, clock
        self.book = Ledger(store)

    def ingest(self, data):
        self.check_active()
        event = inbound_event(data, self.sender, self.config["tenant"])
        now = self.clock()
        if not event or event.command == "trial" or not self.options["since"] <= event.sent <= now + 60:
            return False
        return self.book.enqueue(event, now)

    def emit(self, section, key, channel, title, body):
        self.check_active()
        if self.book.begin(section, key, channel, self.clock()):
            result = self.sender.send(title, body, digest([key, channel]))
            self.book.finish(section, key, channel, result, self.clock())

    def refresh(self, now, issue_id=None):
        current, missing = {}, []
        trial = issue_id or (self.config["testIssue"] if self.options["stage"] == "closure-test" else None)
        for issue in project_issues(self.remote, trial):
            selected = requests(self.remote, issue, self.config, self.options["since"])
            waiting = issue.get("status_category") == "in_review" or bool(issue.get("blocked_by"))
            if open_issue(issue) and waiting and not selected and issue["id"] != self.config["inbox"]:
                missing.append(issue["id"])
            for request in selected.values():
                if now >= request["sourceTime"] + self.options["ttl"]:
                    continue
                key = self.book.register(request, now, self.options["ttl"])
                current[key] = request
        with self.store.transaction() as state:
            if issue_id is None:
                state["coverage"] = {"waitingWithoutRequest": missing, "checkedAt": now}
            return {key for key, request in current.items() if all(
                request[name] == state["notices"][key][name] for name in ("comment", "issueRevision"))}

    def deliver(self, current, now):
        for key, row in self.store.read().get("notices", {}).items():
            if key not in current or row["status"] != "pending":
                continue
            link = self.config["issueBase"].rstrip("/") + "/" + row["identifier"]
            self.emit("notices", key, "feishu", *render(row, link))
            channel = self.store.read()["notices"][key]["channels"].get("feishu", {})
            if self.options["stage"] != "notify" and (channel.get("status") in ("rejected", "unknown") or (
                    channel.get("status") != "confirmed" and now - row["created"] >= self.options["fallback"])):
                self.fallback(key, row)
            if (self.options["nudge"] and row["confirmation"] and channel.get("status") == "confirmed"
                    and now - channel["at"] >= self.options["nudgeAfter"] and now < row["expires"]):
                self.emit("notices", key, "nudge", *render(row, link, True))

    def send_issue(self, issue_id):
        self.check_active()
        now = self.clock()
        current = self.refresh(now, issue_id)
        self.deliver(current, now)
        notices = self.store.read().get("notices", {})
        receipts = [notices[key]["channels"].get("feishu", {}) for key in sorted(current)]
        return {"status": "processed" if receipts else "no-authorized-request",
                "receipts": [{field: row[field] for field in ("status", "messageId", "code", "httpStatus")
                              if field in row} for row in receipts]}

    def fallback(self, key, row):
        if row.get("fallback"):
            return
        # 平台的 member Mention 使用 user_id；成员登记 ID 用于独立核对作用域。
        link = mention("member", "请确认", self.config["user"])
        try:
            receipt = post_once(self.remote, self.store, self.config, row["issue"], digest([key, "fallback"]),
                                f'{link} 飞书通知未获得确认，请在 Multica 核对 {row["identifier"]}。')
            self.book.update("notices", key, fallback=receipt)
        except EnterpriseError as error:
            self.book.update("notices", key, fallbackError=error.code)

    def relay(self, event_id, event):
        if not self.options["relay"] or event.get("assistantComment") or event["command"] == "invalid":
            return
        text = ("已核验飞书私聊事件 " + digest(event_id)[:24]
                + "\n" + mention("agent", ASSISTANT, self.config["assistant"]))
        try:
            receipt = post_once(self.remote, self.store, self.config, self.config["inbox"],
                                digest([event_id, "assistant"]), text)
            self.book.update("inbound", event_id, assistantComment=receipt["commentId"])
        except EnterpriseError as error:
            self.book.update("inbound", event_id, relayError=error.code)

    def inbox(self, current, now):
        allowed = self.config["allowed"] if self.options["confirmation"] else {}
        for event_id, event in self.store.read().get("inbound", {}).items():
            self.relay(event_id, event)
            if event["state"] == "queued":
                self.book.resolve(event_id, self.config["user"], allowed, current, now)
            event = self.store.read()["inbound"][event_id]
            response = self.event_reply(event, current)
            self.emit("inbound", event_id, "receipt", "【通知】【通知助手】", response)

    def event_reply(self, event, current):
        notices = self.store.read().get("notices", {})
        if event["state"] in ("waiting", "blocked"):
            rows = [row for key, row in notices.items() if key in current and row["status"] == "pending"
                    and bool(row["confirmation"]) == (event["state"] == "waiting")]
            names = "\n".join(f'{row["identifier"]} {row["confirmation"] or ""}'.strip() for row in rows[:8])
            return names or "当前没有可核验的相关事项。"
        return {"recorded": "已收到并核验身份。确认已记录，后续以 Multica 回读为准。",
                "ping": "已收到连接测试，发送者身份核验通过。",
                "ambiguous": "有多个待确认事项，请回复完整确认编号及动作。",
                "not-allowed": "当前动作未获授权，请核对原通知。"
                }.get(event["state"], "请核对确认编号、选项及有效期。可回复「待确认」查询。")

    def decisions(self, now):
        if not self.options["confirmation"]:
            return
        replies = {"requested": "已回写原始 Issue，并提交了唯一的 Leader 通知入口。",
                   "leader-received": "原生 Run 已实际接收该确认。",
                   "resumed": "已回读 Leader 的后继阶段启动证据。",
                   "multica-required": "决定已记录。该任务的人工门禁请在 Multica 原 Issue 完成。",
                   "superseded": "原任务版本或阶段已变化。此决定不会推进研发。",
                   "unknown": "Multica 写入结果待回读，当前没有已恢复研发的证据。"}
        for key, row in self.store.read().get("notices", {}).items():
            if row["status"] != "decided" or (self.options["stage"] == "closure-test"
                                              and row["issue"] != self.config["testIssue"]):
                continue
            stage = row["resume"]
            if stage in ("waiting", "unknown"):
                action = self.store.read().get("liveActions", {}).get(digest([key, "decision"]), {})
                if row["payload"]["flow"] == "managed":
                    stage = "multica-required"
                elif now >= row["expires"] and action.get("phase") not in ("sent", "confirmed"):
                    stage = "superseded"
                else:
                    try:
                        result = publish_decision(self.remote, self.store, self.config, row, key, self.options["since"])
                        self.book.update("notices", key, decisionComment=result["commentId"])
                        stage = "requested"
                    except EnterpriseError as error:
                        stage = {"approval_required": "multica-required", "state_conflict": "superseded"}.get(
                            error.code, "unknown")
            elif stage in ("requested", "leader-received"):
                stage = leader_progress(self.remote, self.config, row)
            if stage in replies:
                self.book.update("notices", key, resume=stage)
                self.emit("notices", key, "resume-" + stage, "【通知】【通知助手】",
                          f'{row["identifier"]} {row["confirmation"]} · {replies[stage]}')

    def tick(self):
        self.check_active()
        now = self.clock()
        self.book.expire(now)
        current = self.refresh(now) if self.options["stage"] in ("closure-test", "live") else set()
        self.deliver(current, now)
        self.inbox(current, now)
        self.decisions(now)
