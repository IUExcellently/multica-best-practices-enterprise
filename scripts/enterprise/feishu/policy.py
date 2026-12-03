"""飞书阶段授权和项目作用域。"""
import json
import os
import re
import stat
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from ..contract import digest, require
from ..live_policy import uuid
from .protocol import SCOPES

CONFIRM = "环境变量已配置完成，可以开始测试"
STAGES = ("send-test", "notify", "listener-test", "listener-trial", "closure-test", "live")
SEND_SCOPE = ("workspace", "project", "assistant")


def protected_json(path):
    path = Path(path).absolute()
    require(path.parent == path.parent.resolve(), "path_denied", "服务配置目录须使用实际路径")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as file:
        info = os.fstat(file.fileno())
        require(stat.S_ISREG(info.st_mode) and info.st_uid == os.geteuid()
                and not info.st_mode & 0o077 and info.st_size <= 4000000,
                "path_denied", "配置须为当前用户所有且仅该用户可读写")
        return json.load(file)


def check_config(config, *, minimal=False):
    if minimal and isinstance(config, dict) and config.keys() == set(SEND_SCOPE):
        for key in SEND_SCOPE:
            uuid(config[key])
        return config
    keys = {*SEND_SCOPE, "leader", "requesters", "inbox", "member", "user",
            "bridgeAuthor", "bridgeUser", "tenant", "issueBase", "profile", "cli", "serviceHome",
            "testIssue", "nativeOnly", "managedState", "allowed"}
    require(isinstance(config, dict) and config.keys() - {"aiUids"} == keys, "invalid_config", "服务配置字段不符")
    for key in (*SEND_SCOPE, "leader", "inbox", "member", "user", "bridgeAuthor", "bridgeUser", "testIssue"):
        uuid(config[key])
    require(isinstance(config["requesters"], list) and all(uuid(value) for value in config["requesters"])
            and config["leader"] != config["assistant"] and config["testIssue"] != config["inbox"],
            "invalid_config", "请求者或验收载体配置不符")
    url = urlsplit(config["issueBase"])
    require(url.scheme == "https" and url.hostname and not (url.username or url.password or url.query or url.fragment)
            and re.fullmatch(r"[A-Za-z0-9_.-]{1,160}", config["profile"])
            and re.fullmatch(r"[A-Za-z0-9_-]{1,160}", config["tenant"])
            and type(config["nativeOnly"]) is bool, "invalid_config", "平台身份或链接来源配置无效")
    require(isinstance(config["allowed"], dict) and config["allowed"].keys() <= SCOPES.keys()
            and all(isinstance(values, list) and set(values) <= SCOPES[key]
                    for key, values in config["allowed"].items()), "invalid_config", "批准动作表不符")
    for key in ("cli", "serviceHome", "managedState"):
        require(isinstance(config[key], str) and Path(config[key]).is_absolute(),
                "invalid_config", "服务文件必须使用绝对路径")
    return config


def authorize(config, grant, stage, *, now=None):
    check_config(config, minimal=stage in ("send-test", "listener-trial"))
    require(isinstance(grant, dict) and stage in STAGES and grant.get("stage") == stage
            and grant.get("operatorConfirmation") in (CONFIRM, CONFIRM + "。")
            and grant.get("configDigest") == digest(config),
            "approval_required", "等待人工配置确认和当前阶段授权")
    try:
        start, expiry = (datetime.fromisoformat(grant[key].replace("Z", "+00:00"))
                         for key in ("notBefore", "expiresAt"))
    except (AttributeError, KeyError, ValueError):
        start = expiry = None
    require(start and expiry and start.tzinfo and expiry.tzinfo and start <= (now or datetime.now(timezone.utc)) < expiry,
            "approval_required", "阶段授权尚未生效或已经过期")
    if stage in ("closure-test", "live"):
        require(grant.get("nativeBehaviorRef") and grant.get("scope") == [config["workspace"], config["project"]],
                "approval_required", "当前工作区的 Multica 原生评论行为和授权尚未核实")
    return expiry
