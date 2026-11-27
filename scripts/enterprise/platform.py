"""只读 Multica 发现，现场未验证写入保持不可用。"""
import json
import platform
import plistlib
import shutil
from pathlib import Path

from .providers import registry
from .runtimes import discover, probe_command, version

DESKTOP = Path("/Applications/Multica.app/Contents")
BUNDLED = DESKTOP / "Resources/app.asar.unpacked/resources/bin/multica"

HELP = {
    "issue.dispatch": ["issue", "assign"],
    "dependency.wait": ["issue", "update"],
    "event.wakeup": ["issue", "wakeup"],
    "handoff.next": ["squad", "update"],
    "event.consume": ["issue", "runs"],
    "worktree.isolate": ["project", "resource", "update"],
    "package.recover": ["issue", "rerun-task"],
    "skill.load": ["skill", "list"],
    "quality.verify": [],
}
FLAGS = {"dependency.wait": "--blocked-by", "handoff.next": "--handoff-mode",
         "worktree.isolate": "--execution-mode", "issue.dispatch": "--to-id"}


def find_cli():
    return shutil.which("multica") or (str(BUNDLED) if BUNDLED.is_file() else None)


def inspect_platform(config, cli=None):
    cli = cli or find_cli()
    desktop = "unknown"
    metadata = DESKTOP / "Info.plist"
    if metadata.is_file():
        with metadata.open("rb") as stream:
            desktop = plistlib.load(stream).get("CFBundleShortVersionString", "unknown")
    daemon = {}
    evidence = {}
    cli_version = version(probe_command([cli, "--version"])) if cli else "unknown"
    if cli:
        status = probe_command([cli, "daemon", "status", "--output", "json"])
        try:
            daemon = json.loads(status or "{}")
            if not isinstance(daemon, dict):
                daemon = {}
        except ValueError:
            pass
        for cap, args in HELP.items():
            if not args:
                continue
            help_text = probe_command([cli, *args, "--help"])
            flag = FLAGS.get(cap)
            evidence[cap] = {"source": "cli-help" if help_text else "none",
                             "nativeSupported": True if help_text and (not flag or flag in help_text) else "unknown",
                             "reason": "unknown", "permissions": ["target-scope-unverified"]}
    result = {
        "os": platform.system(), "architecture": platform.machine(), "desktop": desktop,
        "server": "unknown", "cli": cli_version,
        "daemon": {"version": version(str(daemon.get("version", ""))),
                   "connection": daemon.get("status", "unknown") if daemon.get("status") in
                   {"running", "stopped", "connected", "disconnected"} else "unknown"},
        "authorizedScope": "synthetic-local-only", "actualMulticaScope": "unknown",
        "featureFlags": "unknown", "runtimes": discover(config),
    }
    result["capabilities"] = registry(
        evidence, {**result, "localScope": [config["workspaceRef"], config["projectRef"]]})
    return result


class MulticaReadProvider:
    """仅转发已经核验的只读命令；输出不进入诊断日志。"""

    def __init__(self, cli):
        self.cli = cli

    def read_issue(self, issue_id):
        return self._read(["issue", "get"], issue_id)

    def read_runs(self, issue_id):
        return self._read(["issue", "runs"], issue_id)

    def _read(self, command, issue_id):
        import re
        from .contract import require
        require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,63}", issue_id),
                "scope_denied", "Issue 标识无效")
        output = probe_command([self.cli, *command, issue_id, "--output", "json"])
        require(output is not None, "temporarily_unavailable", "原生读取失败")
        return json.loads(output)
