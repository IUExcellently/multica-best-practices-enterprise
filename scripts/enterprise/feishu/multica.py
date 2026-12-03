"""只允许现有项目内的结构化请求和原生评论。"""
import json
import re
import subprocess
from datetime import datetime
from pathlib import Path
from time import time

from ..assembly_lifecycle import fingerprint
from ..contract import ROOT, EnterpriseError, digest, require
from ..live_intake import is_native_requirement
from ..live_policy import uuid
from ..live_runtime import instruction_block
from ..transport import MulticaTransport, choose_unique, object_rows, write_once
from .policy import protected_json
from .protocol import REQUEST, parse_request
from .provision import MATERIALS, matches_notification_instructions
from .supporting import runtime_files

ASSISTANT = "Notification Assistant"
OPEN = {"backlog", "todo", "pending", "blocked", "in_progress", "in_review"}
IDENTIFIER = re.compile(r"[A-Za-z0-9-]{1,40}")


def mention(kind, label, target):
    return f"[@{label}](mention://{kind}/{uuid(target)})"


def transport(config):
    def run(command, *, env, **kwargs):
        # Multica CLI 使用获准 profile 和最小环境，避免继承飞书凭据。
        return subprocess.run(command, env={"HOME": config["serviceHome"], "PATH": "/usr/bin:/bin",
                                            "LANG": "en_US.UTF-8"}, **kwargs)
    return MulticaTransport(config["cli"], config, runner=run)


def identities(remote, config):
    remote.project()
    members = object_rows(remote.call("workspace", "member", "list"))
    require(any(row.get("id") == config["member"] and row.get("user_id") == config["user"] for row in members),
            "scope_denied", "Multica Member ID 与实际用户身份不匹配")
    require(remote.call("user", "profile", "get").get("id") == config["bridgeUser"],
            "scope_denied", "Multica profile 与批准的账号不匹配")
    runtimes = {row["id"]: row for row in remote.inventory("runtime")}
    expected = instruction_block((ROOT / MATERIALS).read_text(encoding="utf-8"))
    for slot in ("assistant", "leader"):
        row = remote.call("agent", "get", uuid(config[slot]))
        require(row["id"] == config[slot] and row["workspace_id"] == config["workspace"]
                and not row.get("archived_at") and row.get("runtime_bound") is True
                and runtimes.get(row.get("runtime_id"), {}).get("status") == "online"
                and (slot != "assistant" or matches_notification_instructions(row.get("instructions"), expected)),
                "scope_denied", "通知助手或 Leader 不在获准运行范围")
    bound = {row["id"] for row in object_rows(remote.call("agent", "skills", "list", config["assistant"]))
             if row.get("workspace_id") == config["workspace"] and row.get("enabled") is True}
    inventory = remote.inventory("skill")
    for name in ("enterprise-feishu-notify", "enterprise-human-confirmation"):
        row = choose_unique([item for item in inventory if item.get("workspace_id") == config["workspace"]
                             and item.get("name") == name])
        require(row and row["id"] in bound, "approval_required", "通知助手所需 Skill 尚未挂载")
        skill = remote.call("skill", "get", row["id"], "--with-content")
        desired = (ROOT / "package/skills" / name / "SKILL.md").read_text(encoding="utf-8")
        files = {item["path"]: item["content"] for item in object_rows(skill.get("files", []))}
        require(skill.get("workspace_id") == config["workspace"] and skill.get("id") == row["id"]
                and fingerprint("skill", {"content": skill["content"], "files": files})
                == fingerprint("skill", {"content": desired, "files": runtime_files(name)}),
                "scope_denied", "已挂载的飞书 Skill 内容与批准版本不符")


def open_issue(issue):
    return not issue.get("parent_issue_id") and issue.get("status_category", issue.get("status")) in OPEN


def requests(remote, issue, config, since):
    if not open_issue(issue) or issue["id"] == config["inbox"]:
        return {}
    identifier = issue.get("identifier")
    require(isinstance(identifier, str) and IDENTIFIER.fullmatch(identifier),
            "unknown_interface", "Issue 编号无法验证")
    sources, invalid, ambiguous = {}, {}, {}
    runs = None
    authors = {config["leader"], *config["requesters"]}
    for comment in remote.comments(issue["id"]):
        body = comment.get("content")
        author = comment.get("author_id")
        if (author not in authors or comment.get("author_type") != "agent" or comment.get("deleted_at")
                or comment.get("issue_id") != issue["id"] or not isinstance(body, str)
                or not body.startswith((REQUEST, "ENTERPRISE_NOTIFY_REVOKE_V1 "))):
            continue
        if runs is None:
            runs = {r["id"]: r for r in remote.runs(issue["id"])}
        source = runs.get(comment.get("source_task_id"), {})
        if (source.get("agent_id") != author or source.get("issue_id") != issue["id"]
                or source.get("workspace_id") != config["workspace"]):
            continue
        try:
            first, *rest = body.splitlines()
            created = datetime.fromisoformat(comment["created_at"].replace("Z", "+00:00"))
            if not created.tzinfo:
                continue
            when = created.timestamp()
            if when < since:
                continue
            if first.startswith("ENTERPRISE_NOTIFY_REVOKE_V1 ") and author == config["leader"]:
                phase = first.split(" ", 1)[1]
                invalid[phase] = max(invalid.get(phase, 0), when)
                continue
            payload = parse_request(first)
        except (EnterpriseError, TypeError, ValueError, KeyError):
            continue
        if (payload["basis"] != digest(issue.get("description") or "")
                or rest != [mention("agent", ASSISTANT, config["assistant"])]
                or (payload["options"] and author != config["leader"])):
            continue
        slot = ("gate", payload["phase"]) if payload["options"] else ("notice", author, payload["phase"])
        row = {"workspace": config["workspace"], "project": config["project"], "issue": issue["id"],
               "identifier": identifier, "author": author, "comment": uuid(comment["id"]),
               "sourceTime": when, "issueRevision": issue.get("revision"), "payload": payload}
        if slot in sources and when == sources[slot]["sourceTime"] and payload != sources[slot]["payload"]:
            ambiguous[slot] = when
        if slot not in sources or (when, row["comment"]) > (sources[slot]["sourceTime"], sources[slot]["comment"]):
            sources[slot] = row
    return {slot: row for slot, row in sources.items() if row["sourceTime"] > ambiguous.get(slot, 0)
            and (slot[0] != "gate" or row["sourceTime"] > invalid.get(slot[1], 0))}


def project_issues(remote, test_issue=None):
    if test_issue:
        return [remote.issue(test_issue)]
    offset = 0
    found = {}
    for _ in range(5):
        value = remote.call("issue", "list", "--project", remote.config["project"],
                            "--limit", "100", "--offset", str(offset))
        require(isinstance(value, dict) and type(value.get("has_more")) is bool,
                "unknown_interface", "通知巡检无法读取项目分页")
        rows = object_rows(value.get("issues"))
        for issue in rows:
            remote.scoped_issue(issue)
            require(issue["id"] not in found, "state_conflict", "通知巡检期间任务清单变化")
            found[issue["id"]] = issue
        if not value["has_more"]:
            return list(found.values())
        require(rows, "unknown_interface", "通知巡检分页没有推进")
        offset += len(rows)
    raise EnterpriseError("incomplete_inventory", "项目巡检超出单轮安全上限")


def native_authority(issue, config):
    state = protected_json(config["managedState"])
    stop_file = Path(config["managedState"]).parent.parent / "global.stop"
    stopped = protected_json(stop_file).get("stopped") if stop_file.exists() else False
    require(state.get("scope") == ["live", config["workspace"], config["project"]]
            and isinstance(state.get("livePackages"), dict) and state.get("stop") is False and stopped is False,
            "scope_denied", "无法核验项目 Managed 权威")
    metadata = issue.get("metadata") or {}
    try:
        envelope = json.loads(issue.get("description") or "")
    except ValueError:
        envelope = None
    managed = isinstance(envelope, dict) and bool({"binding", "packageId", "actionKey"} & envelope.keys())
    return (open_issue(issue) and issue.get("assignee_id") == config["leader"]
            and (config["nativeOnly"] or is_native_requirement(issue.get("description")))
            and not managed and metadata.get("enterpriseWorkflow") != "managed"
            and not any(item.get("issue") == issue["id"] for item in state["livePackages"].values()))


def post_once(remote, store, config, issue_id, key, text, *, verify=None):
    marker = "<!-- enterprise-feishu:" + key + " -->"
    content = marker + "\n" + text
    intent = {"operation": "feishu-comment", "issue": issue_id, "contentDigest": digest(content)}

    def lookup():
        remote.issue(issue_id)
        hit = choose_unique([row for row in remote.comments(issue_id) if row.get("content") == content
                             and row.get("author_type") == "member" and row.get("author_id") == config["bridgeAuthor"]
                             and row.get("issue_id") == issue_id and not row.get("deleted_at")])
        return {"commentId": uuid(hit["id"])} if hit else None

    def send():
        if verify:
            verify()
        remote.comment(issue_id, content, key)

    return write_once(store, key, intent, send, lookup)


def publish_decision(remote, store, config, row, key, since):
    issue_id, payload = row["issue"], row["payload"]

    def verify():
        issue = remote.issue(issue_id)
        require(payload["flow"] == "native" and native_authority(issue, config),
                "approval_required", "原始任务须保留 Multica 人工门禁")
        current = requests(remote, issue, config, since).get(("gate", payload["phase"]))
        require(time() < row["expires"] and current
                and all(current[k] == row[k] for k in ("payload", "comment", "issueRevision")),
                "state_conflict", "确认的阶段、版本或来源已经变化")

    write_key = digest([key, "decision"])
    # 已越过发送边界时只回读，原评论本身可能影响 Issue 的 revision。
    previous = store.read().get("liveActions", {}).get(write_key, {}).get("phase")
    if previous not in ("sent", "confirmed"):
        verify()
    decision = {"confirmation": row["confirmation"], "key": key, "workspace": row["workspace"],
                "project": row["project"], "issue": issue_id, "phase": payload["phase"],
                "type": payload["type"], "version": payload["version"], **row["decision"]}
    text = ("飞书人工确认转达，由独立通信服务验证。\nENTERPRISE_FEISHU_DECISION_V1 "
            + json.dumps(decision, ensure_ascii=False, sort_keys=True)
            + "\n" + mention("agent", "Enterprise Leader", config["leader"]))
    return post_once(remote, store, config, issue_id, write_key, text, verify=verify)


def leader_progress(remote, config, notice):
    issue_id, comment_id = notice["issue"], notice["decisionComment"]
    runs = {row["id"]: row for row in remote.runs(issue_id)
            if row.get("agent_id") == config["leader"] and row.get("workspace_id") == config["workspace"]
            and row.get("issue_id") == issue_id and comment_id in (row.get("delivered_comment_ids") or [])}
    if not runs:
        return "requested"
    if notice["decision"]["action"] in ("reject", "revise"):
        return "leader-received"
    prefix = "ENTERPRISE_FEISHU_RESUMED_V1 " + notice["confirmation"] + " "
    for comment in remote.comments(issue_id):
        text = comment.get("content") or ""
        if (comment.get("author_type") != "agent" or comment.get("author_id") != config["leader"]
                or comment.get("source_task_id") not in runs or not text.startswith(prefix) or comment.get("deleted_at")):
            continue
        try:
            child = remote.issue(uuid(text[len(prefix):].strip()))
        except EnterpriseError as error:
            if error.code != "scope_denied":
                raise
            continue
        if child.get("parent_issue_id") == issue_id and (child.get("metadata") or {}).get("enterpriseNativeActionKey"):
            for row in remote.runs(child["id"]):
                if (row.get("issue_id") == child["id"] and row.get("workspace_id") == config["workspace"]
                        and row.get("started_at") and datetime.fromisoformat(
                            row["started_at"].replace("Z", "+00:00")).timestamp() >= notice["decision"]["at"]):
                    return "resumed"
    return "leader-received"
