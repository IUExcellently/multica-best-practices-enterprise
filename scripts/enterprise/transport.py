"""Multica CLI 传输和一次性动作回读。只使用已核对过的候选命令。"""
import json
import os
import subprocess
from dataclasses import dataclass

from .contract import EnterpriseError, digest, require
from .coordination import reserve_action
from .live_policy import BUDGET, uuid

ISSUE_FIELDS = "id,workspace_id,project_id,parent_issue_id,title,description,assignee_id,blocked_by"
PENDING = {"queued", "dispatched", "running", "waiting_local_directory", "pending", "deferred"}
TERMINAL = {"completed", "failed", "cancelled"}


@dataclass(frozen=True)
class RemoteRun:
    issue_id: str
    run_id: str
    agent_id: str
    status: str
    runtime_id: str | None


def object_rows(value):
    require(isinstance(value, list) and all(isinstance(row, dict) for row in value),
            "unknown_interface", "平台列表格式未通过验证")
    return value


def read_envelope(issue):
    try:
        value = json.loads(issue.get("description", ""))
    except (ValueError, TypeError) as error:
        raise EnterpriseError("state_conflict", "Issue 工作包无法验证") from error
    require(isinstance(value, dict), "state_conflict", "Issue 工作包不是对象")
    return value


def choose_unique(rows):
    require(len(rows) <= 1, "state_conflict", "权威状态有多个匹配对象，须人工对账")
    return rows[0] if rows else None


class MulticaTransport:
    authority = "multica"

    def __init__(self, binary, config, runner=subprocess.run, remaining=None):
        self.config = config
        self.binary = binary
        self.runner = runner
        self.remaining = remaining
        self.before_write = None
        self.timeout = {**BUDGET, **config.get("budget", {})}["apiSeconds"]

    def call(self, *args, write=False, stdin=None, json_output=True):
        if write and self.before_write:
            self.before_write()
        env = {k: v for k, v in os.environ.items() if not k.startswith("MULTICA_")}
        command = [self.binary, "--profile", self.config["profile"]]
        if self.config.get("server"):
            command.extend(("--server-url", self.config["server"]))
        if self.config.get("workspace"):
            command.extend(("--workspace-id", self.config["workspace"]))
        command.extend(args)
        if json_output:
            command.extend(("--output", "json"))
        timeout = self.timeout if self.remaining is None else min(self.timeout, self.remaining())
        require(timeout > 0, "temporarily_unavailable", "本轮观察预算已用尽")
        try:
            response = self.runner(command, input=stdin, capture_output=True, text=True,
                                   timeout=timeout, check=False, env=env)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise EnterpriseError("unknown_outcome" if write else "temporarily_unavailable",
                                  "平台调用未获得可验证响应") from error
        if response.returncode != 0:
            if write:
                raise EnterpriseError("unknown_outcome", "平台写入需先权威回读")
            message = response.stderr.lower()
            code = ("permission_denied" if any(x in message for x in ("403", "401", "forbidden", "unauthorized"))
                    else "temporarily_unavailable")
            raise EnterpriseError(code, "平台读取失败")
        if not json_output:
            return None
        try:
            return json.loads(response.stdout)
        except ValueError as error:
            raise EnterpriseError("unknown_outcome" if write else "unknown_interface", "平台响应不是契约 JSON") from error

    def inventory(self, kind):
        require(kind in {"agent", "squad", "skill", "runtime"}, "scope_denied", "未知库存类型")
        return object_rows(self.call(kind, "list"))

    def project(self):
        value = self.call("project", "get", uuid(self.config["project"]))
        require(isinstance(value, dict) and value.get("id") == self.config["project"]
                and value.get("workspace_id") == self.config["workspace"], "scope_denied", "项目不在已批准工作区")
        return value

    def project_context(self):
        from .live_project import project_context

        if "projectResource" not in self.config:
            return None
        self.project()
        value = self.call("project", "resource", "list", uuid(self.config["project"]))
        rows = value.get("resources") if isinstance(value, dict) else value
        return project_context(self.config, object_rows(rows))

    def scoped_issue(self, issue):
        require(isinstance(issue, dict) and issue.get("workspace_id") == self.config["workspace"]
                and issue.get("project_id") == self.config["project"],
                "scope_denied", "Issue 不在获准项目")
        uuid(issue["id"])
        return issue

    def issue(self, issue_ref):
        issue = self.scoped_issue(self.call("issue", "get", uuid(issue_ref)))
        require(issue["id"] == issue_ref, "state_conflict", "Issue 回读 ID 与请求不一致")
        return issue

    def assigned_requirements(self, leader):
        fields = "id,workspace_id,project_id,assignee_id,assignee_type,parent_issue_id,status"
        offset = 0
        for _ in range(10):
            page = self.call("issue", "list", "--project", uuid(self.config["project"]),
                             "--assignee-id", uuid(leader),
                             "--fields", fields, "--limit", "100", "--offset", str(offset))
            require(isinstance(page, dict) and type(page.get("has_more")) is bool,
                    "unknown_interface", "无法判读原生分配清单")
            rows = object_rows(page.get("issues"))
            for row in rows:
                self.scoped_issue(row)
                if (row.get("assignee_id") == leader and row.get("assignee_type") == "agent"
                        and row.get("status") not in {"done", "cancelled"} and not row.get("parent_issue_id")):
                    yield row
            if not page["has_more"]:
                return
            require(rows, "unknown_interface", "原生分配分页未推进")
            offset += len(rows)
        require(False, "unknown_outcome", "原生分配清单超出本轮枚举预算")

    def has_children(self, issue_id):
        offset = 0
        for _ in range(10):
            page = self.call("issue", "list", "--project", uuid(self.config["project"]),
                             "--fields", "id,workspace_id,project_id,parent_issue_id",
                             "--limit", "100", "--offset", str(offset))
            require(isinstance(page, dict) and type(page.get("has_more")) is bool,
                    "unknown_interface", "无法核对已有子任务")
            rows = object_rows(page.get("issues"))
            if any(self.scoped_issue(row).get("parent_issue_id") == issue_id for row in rows):
                return True
            if not page["has_more"]:
                return False
            require(rows, "unknown_interface", "子任务核对分页未推进")
            offset += len(rows)
        require(False, "unknown_outcome", "子任务核对超出预算")

    def find_issue(self, title):
        offset = 0
        found = []
        for _ in range(10):
            page = self.call("issue", "list", "--project", uuid(self.config["project"]),
                             "--fields", ISSUE_FIELDS, "--limit", "100", "--offset", str(offset))
            require(isinstance(page, dict) and type(page.get("has_more")) is bool,
                    "unknown_interface", "无法确认 Issue 枚举完整性")
            rows = object_rows(page.get("issues"))
            found.extend(self.scoped_issue(row) for row in rows if row.get("title") == title)
            if not page["has_more"]:
                return choose_unique(found)
            require(rows, "unknown_interface", "Issue 分页游标没有推进")
            offset += len(rows)
        raise EnterpriseError("unknown_outcome", "无法在获准枚举预算内完成对账")

    def dispatch(self, request):
        args = ["issue", "create", "--project", uuid(self.config["project"]), "--parent", uuid(request["parent"]),
                "--title", request["title"], "--status", "todo", "--description-stdin",
                "--assignee-id", uuid(request["agent"])]
        if request.get("blocker"):
            args.extend(["--blocked-by", uuid(request["blocker"])])
        return self.call(*args, write=True, stdin=json.dumps(request["envelope"], ensure_ascii=False))

    def lookup(self, request):
        issue = self.find_issue(request["title"])
        if issue:
            require(issue.get("parent_issue_id") == request["parent"] and issue.get("assignee_id") == request["agent"],
                    "state_conflict", "对账对象不匹配获准父任务及 Agent")
            require(digest(read_envelope(issue)) == digest(request["envelope"]),
                    "state_conflict", "对账对象工作包已变更")
        return issue

    def runs(self, issue_id):
        self.issue(issue_id)
        return object_rows(self.call("issue", "runs", uuid(issue_id)))

    def read_run(self, issue_id, agent_id):
        rows = self.runs(issue_id)
        require(all(row.get("agent_id") == agent_id and row.get("issue_id") == issue_id
                    and row.get("workspace_id") == self.config["workspace"] for row in rows),
                "state_conflict", "发现意外的执行身份或作用域")
        row = choose_unique(rows)
        if not row:
            return None
        status = row.get("status")
        require(status in PENDING | TERMINAL, "unknown_interface", "Run 状态未知")
        return RemoteRun(issue_id, uuid(row.get("id")), uuid(row.get("agent_id")), status, row.get("runtime_id"))

    def comments(self, issue_id):
        return object_rows(self.call("issue", "comment", "list", uuid(issue_id), "--full"))

    def cancel(self, run):
        require(any(row.get("id") == run.run_id and row.get("agent_id") == run.agent_id
                    for row in self.runs(run.issue_id)), "scope_denied", "Run 不属于目标试点 Issue")
        return self.call("issue", "cancel-task", uuid(run.run_id), write=True)

    def comment(self, issue_id, content, key):
        self.issue(issue_id)
        return self.call("issue", "comment", "add", uuid(issue_id), "--content-stdin",
                         "--idempotency-key", key, write=True, stdin=content)

    def dependency_released(self, issue_id, prerequisite):
        issue = self.issue(issue_id)
        blockers = issue.get("blocked_by")
        require(isinstance(blockers, list), "unknown_interface", "无法判读原生依赖，请独立验证响应")
        return prerequisite not in blockers


def write_once(store, key, request, send, lookup, limit=None, allow_stopped=False):
    """外部接口无幂等保证时，已越过发送边界的动作只回读。"""
    with store.transaction() as data:
        entries = data.setdefault("liveActions", {})
        entry = reserve_action({"actions": entries}, key, request)
        if entry.get("phase") == "confirmed":
            return entry["receipt"]
        sent = entry["phase"] == "sent"
    receipt = lookup()
    if receipt:
        with store.transaction() as data:
            entry = data["liveActions"][key]
            require(entry["phase"] == "sent", "state_conflict", "远端已有对象但本安装未获所有权")
            entry.update(phase="confirmed", receipt=receipt)
        return receipt
    require(not sent, "unknown_outcome", "已进入发送边界但未能权威确认，禁止重发")
    with store.transaction() as data:
        entry = data["liveActions"][key]
        require(allow_stopped and request["operation"] == "cancel" or
                not data["stop"] and not store.globally_stopped(), "stopped", "真实写入已停止")
        require(entry["phase"] == "reserved", "unknown_outcome", "已有发送者进入外部写入边界")
        if limit is not None:
            operation = request["operation"]
            used = sum(a["phase"] != "reserved" and a["request"]["operation"] == operation
                       for a in data["liveActions"].values())
            require(used < limit, "budget_exhausted", "达到批准的资源数量")
        entry["phase"] = "sent"
    send()
    receipt = lookup()
    require(receipt is not None, "unknown_outcome", "写入后权威对象暂不可读")
    with store.transaction() as data:
        data["liveActions"][key].update(phase="confirmed", receipt=receipt)
    return receipt
