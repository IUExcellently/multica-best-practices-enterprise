"""只读 Multica 发现，现场未验证写入保持不可用。"""
import json
import os
import platform
import plistlib
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .providers import registry
from .runtimes import EXTENSIONS, discover, probe_command, version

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
ASSEMBLY_HELP = {
    "agent.discover": (["agent", "list"], None),
    "agent.create": (["agent", "create"], "--name"),
    "agent.instructions.update": (["agent", "update"], "--instructions"),
    "squad.discover": (["squad", "list"], None),
    "squad.create": (["squad", "create"], "--leader"),
    "squad.instructions.update": (["squad", "update"], "--instructions"),
    "squad.member.add": (["squad", "member", "add"], "--member-id"),
    "squad.member.remove": (["squad", "member", "remove"], "--member-id"),
    "skill.import": (["skill", "import"], "--file"),
    "skill.revision.update": (["skill", "update"], "--base-revision"),
    "skill.remove": (["skill", "delete"], "--yes"),
    "skill.bind": (["agent", "skills", "add"], "--skill-ids"),
    "skill.bindings.restore": (["agent", "skills", "set"], "--skill-ids"),
    "issue.create": (["issue", "create"], "--title"),
    "issue.status.write": (["issue", "update"], "--status"),
    "project.discover": (["project", "resource", "list"], None),
    "project.associate": (["project", "resource", "add"], "--type"),
}


def find_cli(explicit=None):
    if explicit:
        from .contract import require
        binary = Path(explicit).expanduser()
        require(binary.is_absolute() and binary.is_file() and os.access(binary, os.X_OK),
                "invalid_config", "指定 CLI 必须是可执行的绝对路径")
        return str(binary.resolve())
    candidates = (BUNDLED, Path.home() / "Applications" / "Multica.app" / "Contents" /
                  "Resources/app.asar.unpacked/resources/bin/multica",
                  Path("/opt/homebrew/bin/multica"), Path("/usr/local/bin/multica"))
    return shutil.which("multica") or next(
        (str(path) for path in candidates if path.is_file() and os.access(path, os.X_OK)), None)



def help_evidence(cli, args, flag, require_usage=False):
    help_text = probe_command([cli, *args, "--help"])
    supported = bool(help_text and (not flag or flag in help_text)
                     and (not require_usage or "multica " + " ".join(args) in help_text))
    return {"source": "cli-help" if help_text else "none", "nativeSupported": True if supported else "unknown",
            "reason": "unknown", "permissions": ["target-scope-unverified"]}


def inspect_platform(config, cli=None):
    cli = cli or find_cli()
    desktop = "unknown"
    metadata = DESKTOP / "Info.plist"
    if metadata.is_file():
        with metadata.open("rb") as stream:
            desktop = plistlib.load(stream).get("CFBundleShortVersionString", "unknown")
    daemon = {}
    evidence = {}
    assembly_evidence = {}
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
            if args:
                evidence[cap] = help_evidence(cli, args, FLAGS.get(cap))
        with ThreadPoolExecutor(max_workers=4) as executor:
            checks = {cap: executor.submit(help_evidence, cli, args, flag, True)
                      for cap, (args, flag) in ASSEMBLY_HELP.items()}
            assembly_evidence = {cap: check.result() for cap, check in checks.items()}
    runtimes = discover(config, include_extensions=True)
    result = {
        "os": platform.system(), "architecture": platform.machine(), "desktop": desktop,
        "server": "unknown", "cli": cli_version,
        "daemon": {"version": version(str(daemon.get("version", ""))),
                   "connection": daemon.get("status", "unknown") if daemon.get("status") in
                   {"running", "stopped", "connected", "disconnected"} else "unknown"},
        "authorizedScope": "synthetic-local-only", "actualMulticaScope": "unknown",
        "featureFlags": "unknown", "runtimes": {key: item for key, item in runtimes.items() if key not in EXTENSIONS},
        "extensionRuntimes": {key: item for key, item in runtimes.items() if key in EXTENSIONS},
    }
    scope = {**result, "localScope": [config["workspaceRef"], config["projectRef"]]}
    result["capabilities"] = registry(evidence, scope)
    result["assemblyCapabilities"] = registry(assembly_evidence, scope, capabilities=ASSEMBLY_HELP)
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
