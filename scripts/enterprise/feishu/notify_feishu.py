"""受控发送器。仅由通过部署门禁的通信进程实例化。"""
import json
import re
import ssl
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, HTTPSHandler, ProxyHandler, Request, build_opener
from uuid import NAMESPACE_URL, uuid5

from ..contract import EnterpriseError, digest, require
from .protocol import Inbound, TRIAL_MESSAGES, parse_message

ORIGIN = "https://open.feishu.cn"
ENV_KEYS = ("LARK_APP_ID", "LARK_APP_SECRET", "LARK_OPEN_ID", "LARK_USER_ID")
REMOTE_ID = re.compile(r"[A-Za-z0-9_-]{1,160}")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):
        return None


def system_ca():
    context = ssl.create_default_context()
    # 部分 macOS Python 未加载系统 PEM，保留校验并补用系统 CA。
    pem = Path("/etc/ssl/cert.pem")
    if not context.get_ca_certs() and pem.is_file():
        context.load_verify_locations(str(pem))
    return context


class FeishuSender:
    def __init__(self, env, *, opener=None, clock=time.monotonic):
        app_id, secret, open_id, user_id = (env.get(name, "") for name in ENV_KEYS)
        require(app_id and secret and (open_id or user_id), "missing", "缺少发送配置")
        require(all(not value or REMOTE_ID.fullmatch(value) for value in (app_id, open_id, user_id))
                and len(secret) <= 512, "invalid", "发送配置不符")
        timeout = float(env.get("LARK_REQUEST_TIMEOUT", "8"))
        mode = env.get("LARK_NETWORK_MODE", "direct")
        require(0 < timeout <= 20 and mode in {"direct", "system"}, "invalid", "网络配置不符")
        proxies = ProxyHandler({}) if mode == "direct" else ProxyHandler()
        self.open = opener or build_opener(proxies, HTTPSHandler(context=system_ca()), NoRedirect()).open
        self.app_id, self.secret, self.open_id = app_id, secret, open_id
        self.receiver = ("open_id", open_id) if open_id else ("user_id", user_id)
        self.receiver_user = user_id
        self.timeout, self.clock = timeout, clock
        self.cached = None

    def post(self, path, payload, token=None):
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = "Bearer " + token
        message = Request(ORIGIN + path, data=json.dumps(payload).encode(), headers=headers, method="POST")
        with self.open(message, timeout=self.timeout) as response:
            raw = response.read(65537)
            require(len(raw) <= 65536, "unknown_outcome", "响应长度超限")
            value = json.loads(raw)
        require(isinstance(value, dict) and type(value.get("code")) is int, "unknown_outcome", "飞书回执格式不符")
        return value

    def token(self):
        if self.cached and self.clock() < self.cached[1]:
            return self.cached[0]
        value = self.post("/open-apis/auth/v3/tenant_access_token/internal",
                          {"app_id": self.app_id, "app_secret": self.secret})
        if value["code"]:
            raise EnterpriseError(value["code"], "飞书认证被拒绝")
        token, lifetime = value.get("tenant_access_token"), value.get("expire")
        require(isinstance(token, str) and re.fullmatch(r"[!-~]{1,512}", token)
                and type(lifetime) is int and lifetime > 0, "invalid", "飞书认证失败")
        self.cached = (token, self.clock() + max(0, min(lifetime, 7200) - 60))
        return token

    def send(self, title, body, key):
        require(isinstance(title, str) and isinstance(body, str) and 0 < len(title) + len(body) <= 4000,
                "invalid_notification", "通知文字超出受控范围")
        try:
            token = self.token()
        except (OSError, ValueError, EnterpriseError) as error:
            code = getattr(error, "code", None)
            result = {"status": "rejected" if code == "invalid" or type(code) is int else "retryable",
                      "reason": "authentication"}
            if type(code) is int:
                result["code"] = code
            return result
        kind, recipient = self.receiver
        payload = {"receive_id": recipient, "msg_type": "text",
                   "content": json.dumps({"text": (title + "\n\n" + body).strip()}, ensure_ascii=False),
                   "uuid": str(uuid5(NAMESPACE_URL, key))}
        try:
            value = self.post("/open-apis/im/v1/messages?" + urlencode({"receive_id_type": kind}), payload, token)
        except HTTPError as error:
            return {"status": "unknown", "httpStatus": int(error.code)}
        except (OSError, ValueError, EnterpriseError):
            return {"status": "unknown"}
        if value["code"]:
            return {"status": "rejected", "code": value["code"]}
        data = value.get("data")
        message = data.get("message_id") if isinstance(data, dict) else None
        return {"status": "confirmed", "messageId": message} if isinstance(message, str) and REMOTE_ID.fullmatch(message) else {
            "status": "unknown"}


def trial_body(text, mentions):
    if not isinstance(text, str) or len(text) > 512:
        return None
    candidate = text.strip()
    # 仅移除飞书在事件 metadata 中确认的一个前置提及。
    tag = re.match(r"@_user_[1-9][0-9]*", candidate)
    if tag and any(getattr(mention, "key", None) == tag.group() for mention in mentions or ()):
        candidate = candidate[tag.end():]
    candidate = "".join(candidate.split())
    return candidate if candidate in TRIAL_MESSAGES else None


def inbound_event(data, sender, tenant):
    """只接受官方长连接回调中的单一用户身份，用户正文不提供权限。"""
    try:
        header, event = data.header, data.event
        person, message = event.sender, event.message
        if (header.app_id != sender.app_id or not header.tenant_key or person.tenant_key != header.tenant_key
                or (tenant is not None and header.tenant_key != tenant)
                or header.event_type != "im.message.receive_v1" or person.sender_type != "user"
                or not sender.open_id or person.sender_id.open_id != sender.open_id
                or (sender.receiver_user and person.sender_id.user_id not in (None, sender.receiver_user))
                or message.chat_type != "p2p" or message.message_type != "text"):
            return None
        if not all(isinstance(value, str) and REMOTE_ID.fullmatch(value)
                   for value in (header.event_id, message.message_id)):
            return None
        stamp = str(message.create_time) if type(message.create_time) is int else message.create_time
        if not isinstance(stamp, str) or not re.fullmatch(r"[0-9]{13}", stamp):
            return None
        parent = message.parent_id
        if parent and (not isinstance(parent, str) or not REMOTE_ID.fullmatch(parent)):
            return None
        if not isinstance(message.content, str) or len(message.content) > 4096:
            return None
        body = json.loads(message.content)
        if not isinstance(body, dict) or set(body) != {"text"}:
            return None
        text = body["text"]
        approved_trial = trial_body(text, getattr(message, "mentions", None))
        code, command = (None, "trial") if approved_trial else parse_message(text)
        return Inbound(header.event_id, message.message_id, parent, code, command, int(stamp) / 1000,
                       digest([sender.app_id, sender.open_id]) if approved_trial else None,
                       approved_trial, message.chat_type if approved_trial else None)
    except (AttributeError, TypeError, ValueError):
        return None
