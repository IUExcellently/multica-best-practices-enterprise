"""仅在第二阶段验收 Issue 接收测试私聊并验证原生 Agent 回复。"""
import argparse
import json
import logging
import os
import shutil
import signal
import subprocess
import sys
from pathlib import Path
from threading import Event, Thread
from time import monotonic, sleep, time

from ..contract import EnterpriseError, digest, require
from ..live_policy import uuid
from ..storage import Store, lock
from ..transport import MulticaTransport, choose_unique, write_once
from .__main__ import make_socket
from .notify_feishu import ENV_KEYS, REMOTE_ID, FeishuSender, inbound_event
from .policy import SEND_SCOPE, authorize, protected_json
from .protocol import TRIAL_MESSAGES, Ledger

INBOUND = "ENTERPRISE_FEISHU_INBOUND_V1 "
REPLY = "ENTERPRISE_FEISHU_REPLY_V1 "
MANUAL = "ENTERPRISE_FEISHU_MANUAL_REPLY_V1 "
STAGE = "listener-trial"


def runtime_env():
    # 平台 CLI 使用本 Run 的原生身份，飞书变量不会传给该子进程。
    return {key: value for key, value in os.environ.items()
            if key in ("PATH", "HOME", "LANG", "SSL_CERT_FILE", "SSL_CERT_DIR") or key.startswith("MULTICA_")}


def runtime_remote(config):
    binary = shutil.which("multica")
    require(binary, "runtime_cli_missing", "Runtime 缺少 Multica CLI")

    def run(command, *, env, **kwargs):
        return subprocess.run([command[0], *command[3:]], env=runtime_env(), **kwargs)

    return MulticaTransport(binary, {**config, "profile": "runtime"}, runner=run)


def socket_open(client):
    # 固定 SDK 使用 websockets，健康检查只读连接状态枚举。
    connection = getattr(client, "_conn", None)
    return connection is not None and (getattr(connection, "open", False) is True or
                                       getattr(getattr(connection, "state", None), "name", "") == "OPEN")


def relay(remote, store, scope, inbox, event_id, event):
    record = {key: event[key] for key in ("sender", "message", "body", "time", "chat")}
    record.update(event=event_id, status="queued")
    content = (INBOUND + json.dumps(record, ensure_ascii=False, sort_keys=True)
               + f'\n[@Notification Assistant](mention://agent/{scope["assistant"]})')
    key = digest([inbox, event_id, "trial-relay"])

    def lookup():
        found = choose_unique([row for row in remote.comments(inbox) if row.get("content") == content
                               and row.get("author_type") == "agent" and row.get("author_id") == scope["assistant"]
                               and not row.get("deleted_at")])
        return {"id": uuid(found["id"])} if found else None

    return write_once(store, key, {"operation": "feishu-trial-relay", "issue": inbox, "contentDigest": digest(content)},
                      lambda: remote.comment(inbox, content, key), lookup)


def deliver(remote, store, scope, inbox, sender, active):
    book = Ledger(store)
    for key, event in store.read().get("inbound", {}).items():
        if event.get("command") != "trial" or event.get("body") not in TRIAL_MESSAGES:
            continue
        if event.get("channels", {}).get("receipt", {}).get("status") in {"confirmed", "unknown", "rejected"}:
            continue
        active()
        comment = event.get("assistantComment")
        if not comment:
            comment = relay(remote, store, scope, inbox, key, event)["id"]
            book.update("inbound", key, assistantComment=comment, state="relayed")
        runs = {r["id"]: r for r in remote.runs(inbox) if r.get("agent_id") == scope["assistant"]
                and r.get("started_at") and comment in (r.get("delivered_comment_ids") or [])}
        accepted = choose_unique([row for row in remote.comments(inbox) if row.get("source_task_id") in runs
                                  and row.get("author_id") == scope["assistant"] and row.get("author_type") == "agent"
                                  and row.get("parent_id") == comment and not row.get("deleted_at")
                                  and (row.get("content") or "").strip() == REPLY + key])
        if not accepted:
            continue
        book.update("inbound", key, replyRun=accepted["source_task_id"], state="agent-processed")
        active()
        if book.begin("inbound", key, "receipt", time()):
            result = sender.send("", TRIAL_MESSAGES[event["body"]], digest([key, event["message"], "agent-reply"]))
            book.finish("inbound", key, "receipt", result, time())


def reply_one(remote, store, scope, inbox, event_id, make_sender, active):
    require(isinstance(event_id, str) and REMOTE_ID.fullmatch(event_id),
            "invalid_event", "缺少获准事件 ID")
    remote.issue(inbox)
    owner = uuid(remote.call("agent", "get", scope["assistant"])["owner_id"])
    comment = choose_unique([row for row in remote.comments(inbox) if row.get("author_type") == "member"
                             and row.get("author_id") == owner and not row.get("deleted_at")
                             and (row.get("content") or "").partition("\n")[0] == MANUAL + event_id])
    require(comment, "approval_required", "缺少助手所有者对本事件的单次处理授权")
    run = choose_unique([row for row in remote.runs(inbox) if row.get("agent_id") == scope["assistant"]
                         and row.get("status") == "running" and row.get("started_at")
                         and comment["id"] in (row.get("delivered_comment_ids") or [])])
    require(run, "approval_required", "单次授权尚未由当前助手 Run 实际收到")
    event = store.read().get("inbound", {}).get(event_id)
    require(event and event.get("command") == "trial" and event.get("body") in TRIAL_MESSAGES,
            "invalid_event", "授权事件不在已核验的私聊台账")
    sender = make_sender()
    require(event["sender"] == digest([sender.app_id, sender.open_id]),
            "scope_denied", "运行时收件人与已核验发送者不一致")
    active()
    book = Ledger(store)
    if not event.get("channels", {}).get("receipt", {}).get("attempts") and book.begin(
            "inbound", event_id, "receipt", time()):
        book.update("inbound", event_id, replyRun=run["id"], replyMode="manual", state="agent-processed")
        result = sender.send("", TRIAL_MESSAGES[event["body"]], digest([event_id, event["message"], "agent-reply"]))
        book.finish("inbound", event_id, "receipt", result, time())
    receipt = store.read()["inbound"][event_id].get("channels", {}).get("receipt", {})
    return {"eventId": event_id, "messageId": event["message"], "runId": run["id"], "replyMode": "manual",
            "reply": {key: receipt[key] for key in ("status", "messageId", "code", "httpStatus") if key in receipt}}


def serve(store, scope, grant, active):
    logging.disable(logging.CRITICAL)
    import lark_oapi as sdk

    credentials = {key: os.getenv(key, "") for key in ENV_KEYS}
    names = {key: "configured" if value else "missing" for key, value in credentials.items()}
    if not all(credentials[key] for key in ENV_KEYS[:3]):
        return {"websocket": False, "status": "missing", "credentialStatus": names}
    sender = FeishuSender({**credentials, "LARK_NETWORK_MODE": os.getenv("LARK_NETWORK_MODE", "direct")})
    book = Ledger(store)
    book.recover(time())
    inbox = uuid(grant["inbox"])
    remote = runtime_remote(scope)
    remote.issue(inbox)
    wake, stop = Event(), Event()

    def count(kind):
        # 只保存固定计数，拒绝路径不保留身份值或原始消息。
        with store.transaction() as state:
            counters = state.setdefault("trialCounters", {})
            counters["callbacks"] = counters.get("callbacks", 0) + 1
            counters[kind] = counters.get(kind, 0) + 1

    def receive(data):
        active()
        event = inbound_event(data, sender, grant.get("tenant"))
        now = time()
        if event is None:
            count("filtered")
            return
        if event.command != "trial":
            count("otherText")
            return
        if not now - 600 <= event.sent <= now + 60:
            count("outsideWindow")
            return
        tenant_ref = digest([sender.app_id, data.header.tenant_key])
        with store.transaction() as state:
            same_tenant = state.setdefault("tenantRef", tenant_ref) == tenant_ref
        if not same_tenant:
            count("tenantChanged")
            return
        queued = book.enqueue(event, now)
        count("queued" if queued else "duplicates")
        if queued:
            wake.set()

    client = make_socket(sdk, sender, receive)

    def worker():
        while not stop.is_set():
            try:
                active()
            except (EnterpriseError, OSError, ValueError):
                os.kill(os.getpid(), signal.SIGTERM)
                return
            failure = None
            try:
                deliver(remote, store, scope, inbox, sender, active)
            except EnterpriseError as error:
                failure = error.code
            except (OSError, ValueError, KeyError, TypeError):
                failure = "relay_unavailable"
            with store.transaction() as state:
                state["trialHealth"] = {"status": "listening", "pid": os.getpid(), "at": time(),
                                        "websocket": socket_open(client), "relayError": failure}
            wake.wait(3)
            wake.clear()

    def stop_signal(*_):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, stop_signal)
    ending = {"status": "stopped", "websocket": False}
    thread = Thread(target=worker, daemon=True)
    thread.start()
    try:
        client.start()
    except KeyboardInterrupt:
        pass
    except Exception as error:
        ending["status"] = "websocket-failed"
        if type(getattr(error, "code", None)) is int:
            ending["code"] = error.code
    finally:
        stop.set()
        wake.set()
        thread.join(12)
        sdk_loop = getattr(sys.modules.get("lark_oapi.ws.client"), "loop", None)
        if sdk_loop and not sdk_loop.is_running() and socket_open(client):
            sdk_loop.run_until_complete(client._disconnect())
    return ending


def health(store):
    state = store.read()
    last = state.get("trialHealth", {})
    alive = False
    if last.get("status") == "listening" and time() - last.get("at", 0) <= 12:
        try:
            os.kill(last["pid"], 0)
            alive = True
        except OSError:
            pass
    rows = [{key: row[key] for key in ("event", "message", "state", "assistantComment", "replyRun", "replyMode")
             if key in row} | {"reply": row.get("channels", {}).get("receipt", {})}
            for row in state.get("inbound", {}).values()]
    return {**last, "alive": alive, "websocket": alive and bool(last.get("websocket")),
            "counters": state.get("trialCounters", {}), "events": rows}


def replace_listener(store, expected_pid):
    current = health(store)
    require(current["alive"] and current.get("pid") == expected_pid,
            "state_conflict", "现有监听实例与操作者指定 PID 不符")
    store.set_global(True)
    deadline = monotonic() + 25
    while monotonic() < deadline:
        try:
            with lock(store.path / ".listener.lock", blocking=False):
                require(health(store).get("status") == "stopped",
                        "state_conflict", "旧监听未记录正常结束")
                store.set_global(False)
                return
        except BlockingIOError:
            sleep(0.25)
    raise EnterpriseError("replacement_blocked", "旧监听尚未释放锁")


def launch_listener(args, store, active):
    with lock(store.path / ".listener-maintenance.lock", blocking=False):
        if args.replace_pid is not None:
            replace_listener(store, args.replace_pid)
            active()
        elif health(store)["alive"]:
            return health(store)
        command = [sys.executable, "-B", "-m", "scripts.enterprise.feishu.trial", "serve",
                   "--config", str(Path(args.config).resolve()), "--approval", str(Path(args.approval).resolve()),
                   "--state-dir", str(store.root)]
        env = {**runtime_env(), **{key: os.getenv(key, "") for key in (*ENV_KEYS, "LARK_NETWORK_MODE")}}
        if not env["LARK_NETWORK_MODE"]:
            env["LARK_NETWORK_MODE"] = "direct"
        child = subprocess.Popen(command, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, start_new_session=True)
        until = monotonic() + 14
        while monotonic() < until and child.poll() is None and not health(store)["websocket"]:
            sleep(0.5)
        state = health(store)
        if args.replace_pid is not None:
            state["previousStopped"] = args.replace_pid
        return state


def execute(args):
    scope = protected_json(args.config)
    require(set(scope) == set(SEND_SCOPE), "invalid_config", "验收只允许指定 Workspace、Project 和助手")
    grant = protected_json(args.approval)
    expiry = authorize(scope, grant, STAGE)
    require(uuid(grant["inbox"]) != uuid(grant["launcher"]) and uuid(grant["firstRun"])
            and REMOTE_ID.fullmatch(grant["firstMessage"]), "approval_required", "验收和已确认首发的记录不符")
    store = Store(args.state_dir, {"workspaceRef": scope["workspace"],
                                 "projectRef": "feishu-trial:" + scope["project"]}, create=True)

    def active():
        require(time() < expiry.timestamp() and protected_json(args.approval) == grant and not store.globally_stopped(),
                "approval_required", "当前验收授权已停止")

    if args.operation == "status":
        return health(store)
    if args.operation == "stop":
        store.set_global(True)
        return {"status": "stopping"}
    active()
    if args.operation == "reply-one":
        def make_sender():
            return FeishuSender({**{key: os.getenv(key, "") for key in ENV_KEYS},
                                 "LARK_NETWORK_MODE": os.getenv("LARK_NETWORK_MODE", "direct")})

        return reply_one(runtime_remote(scope), store, scope, uuid(grant["inbox"]), args.event_id, make_sender, active)
    if args.operation == "launch":
        return launch_listener(args, store, active)
    with lock(store.path / ".listener.lock", blocking=False):
        try:
            result = serve(store, scope, grant, active)
        except EnterpriseError as error:
            result = {"status": "unavailable", "code": error.code, "websocket": False}
        except (OSError, ValueError, KeyError, ImportError):
            result = {"status": "unavailable", "websocket": False}
        with store.transaction() as state:
            state["trialHealth"] = {**result, "at": time()}
        return result


def main():
    parser = argparse.ArgumentParser(description="飞书第二阶段专用监听验收")
    parser.add_argument("operation", choices=("launch", "serve", "status", "stop", "reply-one"))
    parser.add_argument("--config", required=True)
    parser.add_argument("--approval", required=True)
    parser.add_argument("--state-dir", required=True)
    parser.add_argument("--replace-pid", type=int, help="确认并停止此旧监听实例后才启动新版")
    parser.add_argument("--event-id", help="所有者单次授权处理的实际事件 ID")
    try:
        result = execute(parser.parse_args())
    except EnterpriseError as error:
        result = {"status": "unavailable", "code": error.code}
    except Exception:
        result = {"status": "unavailable"}
    print(json.dumps(result, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
