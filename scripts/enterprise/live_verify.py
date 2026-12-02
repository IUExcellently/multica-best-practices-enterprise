"""编排账号侧的独立 Git 和静态验收。不会执行候选工作树里的代码。"""
import hashlib
import os
from html.parser import HTMLParser
from pathlib import Path

from .contract import digest, require, safe_path
from .live_project import git_association, read_git, verified_directory


class Controls(HTMLParser):
    def __init__(self, document):
        super().__init__()
        self.by_id = {}
        self.feed(document)

    def handle_starttag(self, tag, attrs):
        data = dict(attrs)
        if data.get("id"):
            self.by_id.setdefault(data["id"], []).append((tag, data))

    def one(self, key):
        found = self.by_id.get(key, [])
        return found[0] if len(found) == 1 else ("", {})


def repo_at(config):
    return git_association(config)[0]


def is_directory(config):
    return config.get("projectResource", {}).get("git") is False


def snapshot_directory(repo):
    entries = {}
    for root, dirs, files in os.walk(repo, followlinks=False):
        directory = Path(root)
        for name in dirs + files:
            path = directory / name
            require(not path.is_symlink() and path.resolve() == path, "scope_denied", "本地目录存在重定向")
        for name in files:
            path = directory / name
            relative = path.relative_to(repo).as_posix()
            require(safe_path(relative) and path.is_file() and path.stat().st_size <= 2_000_000
                    and len(entries) < 2000, "scope_denied", "本地目录快照超出安全范围")
            entries[relative] = hashlib.sha256(path.read_bytes()).hexdigest()
    return entries


def begin_tree(config):
    if is_directory(config):
        entries = snapshot_directory(verified_directory(config["repo"]))
        require(digest(entries) == config["baseSha"], "stale_evidence", "本地目录基线摘要不符")
        return entries
    repo = repo_at(config)
    require(read_git(repo, "rev-parse", "HEAD") == config["baseSha"]
            and not read_git(repo, "status", "--porcelain", "--ignore-submodules=all"),
            "stale_evidence", "请恢复干净试点基线")
    return None


def candidate_tree(config, sha, permitted, baseline=None):
    if is_directory(config):
        repo = verified_directory(config["repo"])
        current = snapshot_directory(repo)
        require(isinstance(baseline, dict) and digest(baseline) == config["baseSha"] and digest(current) == sha,
                "stale_evidence", "本地目录快照与基线或回证不符")
        changed = sorted(path for path in baseline.keys() | current.keys() if baseline.get(path) != current.get(path))
        require(all(path in current for path in changed), "scope_denied", "本地目录交付禁止删除")
    else:
        repo = repo_at(config)
        require(read_git(repo, "rev-parse", "HEAD") == sha
                and not read_git(repo, "status", "--porcelain", "--untracked-files=all", "--ignore-submodules=all"),
                "stale_evidence", "当前 SHA 或工作树状态与回证不符")
        base = config["baseSha"]
        read_git(repo, "merge-base", "--is-ancestor", base, sha)
        changed = [path for path in read_git(repo, "diff", "--name-only", "-z", "--no-renames", base, sha, "--").split("\0") if path]
        for name in changed:
            require(read_git(repo, "ls-tree", sha, "--", name).startswith("100644 blob "),
                    "scope_denied", "拒收删除、可执行文件、符号链接和子模块")
    require(changed and set(changed) <= set(permitted) <= set(config["allowedPaths"]),
            "scope_denied", "候选内容存在未经批准的路径变更")
    return repo, changed


def verify(config, package, sha):
    baseline = package.get("directoryBaseline")
    permitted = package["plan"]["allowedPaths"]
    repo, changed = candidate_tree(config, sha, permitted, baseline)
    assertions = config.get("trustedAssertions")
    if assertions is not None:
        checks = {}
        for key in package["checks"]:
            rule = assertions[key]
            path = rule["path"]
            body = ((repo / path).read_text() if is_directory(config) else
                    read_git(repo, "show", f"{sha}:{path}")) if path in changed else ""
            checks[key] = all(body.count(fragment) == 1 for fragment in rule["containsOnce"])
        candidate_tree(config, sha, permitted, baseline)
        return proof(config, package, sha, changed, checks)
    html = Controls(read_git(repo, "show", f"{sha}:index.html"))
    filter_tag, filter_data = html.one("member-filter")
    empty_tag, empty_data = html.one("empty-state")
    email_tag, email_data = html.one("email")
    status_tag, status_data = html.one("status")
    available = {
        "filter-control": filter_tag == "input" and (filter_data.get("aria-label") or filter_data.get("aria-labelledby")),
        "empty-state": bool(empty_tag and empty_data.get("role") == "status"),
        "email-type": email_tag == "input" and email_data.get("type") == "email" and "required" in email_data,
        "status-announcement": bool(status_tag and status_data.get("aria-live") == "polite"),
    }
    checks = {key: bool(available[key]) for key in package["checks"]}
    candidate_tree(config, sha, permitted, baseline)
    return proof(config, package, sha, changed, checks)


def proof(config, package, sha, changed, checks):
    return {"source": "trusted-static-verifier-v1.5", "baseSha": config["baseSha"], "sha": sha,
            "versionKind": "directory-digest" if is_directory(config) else "git-sha",
            "paths": changed, "checks": checks, "passed": all(checks.values()),
            "acceptanceDigest": digest(package["plan"]["acceptance"])}
