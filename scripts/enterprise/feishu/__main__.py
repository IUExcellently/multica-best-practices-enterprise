"""由通知助手 Runtime 启动的飞书自建应用通信程序。"""
import argparse
import hmac
import json
import logging
import os
import signal
import sys
from datetime import datetime, timezone
from pathlib import Path
from threading import Event, Thread
from time import time

from ..contract import EnterpriseError, digest, require
from ..live_policy import uuid
from ..storage import Store, lock
from .notify_feishu import ENV_KEYS, FeishuSender
from .policy import SEND_SCOPE, authorize, check_config, protected_json
from .protocol import Ledger

TEST_MESSAGE = "Multica Enterprise 飞书通知连接测试。此消息不包含业务数据。"
TEST_TITLE = "【通知】【通知助手】"


def bounded(name, default, low, high):
    value = float(os.environ.get(name, default))
    require(low <= value <= high, "invalid", "服务时间配置不符")
    return value


def service_options(stage, grant):
    if stage != "send-test":
        require(os.environ.get("FEISHU_NOTIFY_ENABLED") == "1", "unavailable", "通知未启用")
    if stage not in ("send-test", "notify"):
        require(os.environ.get("FEISHU_LISTENER_ENABLED") == "1", "unavailable", "监听未启用")
    if stage in ("closure-test", "live"):
        require(os.environ.get("FEISHU_CONFIRMATION_ENABLED") == "1", "unavailable", "人工确认未启用")
    since = datetime.fromisoformat(grant["notBefore"].replace("Z", "+00:00"))
    require(since.tzinfo, "invalid", "授权时间须带时区")
    return {"stage": stage, "confirmation": stage in ("closure-test", "live"),
            "relay": stage != "notify" and bool(grant.get("nativeBehaviorRef")),
            "nudge": stage == "live" and os.environ.get("FEISHU_NUDGE_ENABLED") == "1",
            "since": since.timestamp(), "ttl": 3600 * bounded("FEISHU_CONFIRMATION_TTL_HOURS", "72", 1, 168),
            "nudgeAfter": 3600 * bounded("FEISHU_NUDGE_AFTER_HOURS", "24", 1, 168),
            "fallback": bounded("FEISHU_FALLBACK_SECONDS", "1800", 60, 7200),
            "poll": bounded("FEISHU_POLL_SECONDS", "900", 10, 3600)}


def make_socket(sdk, sender, callback):
    handler = sdk.EventDispatcherHandler.builder("", "").register_p2_im_message_receive_v1(callback).build()
    return sdk.ws.Client(sender.app_id, sender.secret, event_handler=handler, auto_reconnect=True,
                         log_level=sdk.LogLevel.ERROR)


def test_send(store, sender, check_active, identity, stdin=False, *, message=None):
    title, body = (TEST_TITLE, TEST_MESSAGE) if message is None else ("", message)
    require(isinstance(body, str) and 0 < len(body) <= 255 and body.isprintable() and body == body.strip(),
            "invalid", "首发正文须为批准的一行非空文字")
    if stdin:
        require(sys.stdin.read(256).strip() == body, "invalid", "标准输入须与批准的首发正文一致")
    key = digest([identity, "one-self-test"])
    book = Ledger(store)
    content_digest = digest([title, body])
    with store.transaction() as state:
        entry = state.setdefault("setupTests", {}).setdefault(key, {})
        # 旧台账只能含默认文案。沿用同一个发送键，文案变化不能生成第二条消息。
        previous = entry.get("contentDigest", digest([TEST_TITLE, TEST_MESSAGE]) if entry.get("channels") else content_digest)
        require(previous == content_digest, "state_conflict", "已有首发记录，须核对已批准正文")
        entry["contentDigest"] = content_digest
    check_active()
    if book.begin("setupTests", key, "feishu", time()):
        receipt = sender.send(title, body, key)
        book.finish("setupTests", key, "feishu", receipt, time())
    result = store.read()["setupTests"][key].get("channels", {}).get("feishu", {})
    if result.get("status") == "confirmed":
        with store.transaction() as state:
            state.setdefault("proofs", {})["send"] = identity
    return {key: result[key] for key in ("status", "messageId", "code", "httpStatus") if key in result}


def observe_test(store, remote, config, stage, identity):
    state = store.read()
    proofs = {}
    if stage == "listener-test":
        candidates = [event["assistantComment"] for event in state.get("inbound", {}).values()
                      if event["command"] == "ping" and event.get("assistantComment")]
        if candidates and any(row.get("agent_id") == config["assistant"] and row.get("started_at")
                              and set(candidates) & set(row.get("delivered_comment_ids") or [])
                              for row in remote.runs(config["inbox"])):
            proofs["listener"] = identity
    if stage == "closure-test" and any(row["issue"] == config["testIssue"] and row["resume"] == "resumed"
                                      for row in state.get("notices", {}).values()):
        proofs["closure"] = identity
    if proofs:
        with store.transaction() as data:
            data.setdefault("proofs", {}).update(proofs)


def require_test_stage(store, identity, stage):
    expected = {"send-test": (), "notify": ("send",), "listener-test": ("send",),
                "closure-test": ("send", "listener"), "live": ("send", "listener", "closure")}[stage]
    seen = store.read().get("proofs", {})
    require(all(seen.get(name) == identity for name in expected),
            "approval_required", "同一配置的前序真实验收尚未通过")


def serve(bridge, remote, store, config, options, identity, expiry):
    logging.disable(logging.CRITICAL)
    import lark_oapi as sdk

    wake, stop = Event(), Event()

    def callback(data):
        try:
            if bridge.ingest(data):
                wake.set()
        except (OSError, EnterpriseError, ValueError):
            # 让 SDK 按失败应答处理，只传固定错误码。
            raise RuntimeError("inbox-unavailable") from None

    def worker():
        while not stop.is_set():
            try:
                bridge.check_active()
            except (EnterpriseError, OSError, ValueError):
                os.kill(os.getpid(), signal.SIGTERM)
                return
            try:
                bridge.tick()
                observe_test(store, remote, config, options["stage"], identity)
                health = "running"
            except (EnterpriseError, OSError, ValueError, KeyError, TypeError):
                health = "unavailable"
            with store.transaction() as state:
                state["health"] = {"worker": health, "at": time()}
            interval = min(options["poll"], 30) if options["stage"] != "live" else options["poll"]
            wake.wait(max(0, min(interval, expiry.timestamp() - time())))
            wake.clear()

    def end(*_):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, end)
    thread = Thread(target=worker, daemon=True)
    thread.start()
    try:
        make_socket(sdk, bridge.sender, callback).start()
    finally:
        stop.set()
        wake.set()
        thread.join(timeout=25)


def execute(args):
    config = check_config(protected_json(args.config), minimal=args.command in ("health", "send-test"))
    state_dir = Path(args.state_dir)
    if args.command != "health":
        require(args.approval is not None, "approval_required", "等待人工配置确认")
        grant = protected_json(args.approval)
        stage = args.stage if args.command == "serve" else args.command
        expiry = authorize(config, grant, stage)
        if stage == "notify":
            issue_id = uuid(args.issue)
    store = Store(state_dir, {"workspaceRef": config["workspace"], "projectRef": "feishu:" + config["project"]},
                  create=args.command != "health")
    if args.command == "health":
        state = store.read()
        return {"credentialStatus": "unavailable", "worker": state.get("health", {}),
                "verifiedStages": sorted(state.get("proofs", {})), "coverage": state.get("coverage")}

    def check_active():
        require(datetime.now(timezone.utc) < expiry and protected_json(args.approval) == grant
                and not store.globally_stopped(), "approval_required", "授权已失效或服务已停止")

    with lock(store.path / ".enterprise-feishu.lock", blocking=False):
        check_active()
        options = service_options(stage, grant)
        # 仅在程序内部读取所需键，回执只传配置状态。
        credentials = {key: os.getenv(key, "") for key in ENV_KEYS}
        names = {key: "configured" if value else "missing" for key, value in credentials.items()}
        if not all(credentials[key] for key in ENV_KEYS[:3]):
            return {"credentialStatus": names, "status": "missing"}
        if os.environ.get("LARK_NETWORK_MODE", "direct") == "direct":
            for key in ("http_proxy", "https_proxy", "all_proxy"):
                os.environ.pop(key, None)
                os.environ.pop(key.upper(), None)
        sender = FeishuSender({**credentials, "LARK_NETWORK_MODE": os.getenv("LARK_NETWORK_MODE", "direct"),
                               "LARK_REQUEST_TIMEOUT": os.getenv("LARK_REQUEST_TIMEOUT", "8")})
        # 首发和长连接共享发送作用域。旧配置继续沿用原有首发防重键。
        send_scope = config if "aiUids" in config else {key: config[key] for key in SEND_SCOPE}
        binding = digest([send_scope, sender.app_id, sender.open_id, sender.receiver_user])
        identity = hmac.digest(sender.secret.encode(), binding.encode(), "sha256").hex()
        Ledger(store).recover(time())
        require_test_stage(store, identity, stage)
        if stage == "send-test":
            return {"credentialStatus": names, **test_send(store, sender, check_active, identity, args.stdin,
                                                           message=grant.get("testMessage"))}
        # 首发可在只包含发送模块的 Runtime 工作目录运行。
        from .multica import identities, transport
        from .service import Bridge

        remote = transport(config)
        remote.before_write = check_active
        identities(remote, config)
        require(not options["relay"] or grant.get("scope") == [config["workspace"], config["project"]],
                "approval_required", "通知助手原生触发尚未核实")
        bridge = Bridge(remote, store, sender, config, options, check_active)
        if stage == "notify":
            return bridge.send_issue(issue_id)
        serve(bridge, remote, store, config, options, identity, expiry)
        return {"status": "stopped"}


def main():
    parser = argparse.ArgumentParser(description="Enterprise 独立飞书通信进程")
    parser.add_argument("command", choices=("health", "send-test", "notify", "serve"))
    parser.add_argument("--config", required=True)
    parser.add_argument("--state-dir", required=True)
    parser.add_argument("--approval")
    parser.add_argument("--issue", help="主动发送时使用的原始 Issue UUID")
    parser.add_argument("--stdin", action="store_true", help="首发验收从标准输入核对已批准的测试正文")
    parser.add_argument("--stage", choices=("listener-test", "closure-test", "live"), default="listener-test")
    args = parser.parse_args()
    try:
        result = execute(args)
    except KeyboardInterrupt:
        result = {"status": "stopped"}
    except EnterpriseError as error:
        print(json.dumps({"status": "unavailable", "code": error.code}, ensure_ascii=False), file=sys.stderr)
        return 2
    except Exception:
        # 第三方错误正文可能包含敏感数据，不跨进程边界输出。
        print('{"status":"unavailable"}', file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
