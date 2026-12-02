"""核对项目资源和 Git 元数据。此模块不修改目录、远端或凭据。"""
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

from .contract import digest, require
from .pilot import git

CORE = {"repositoryformatversion", "filemode", "bare", "logallrefupdates", "ignorecase",
        "precomposeunicode", "symlinks", "autocrlf", "eol", "safecrlf"}
REMOTE = {"url", "pushurl", "fetch", "push", "tagopt", "prune", "prunetags", "mirror"}
BRANCH = {"remote", "merge", "rebase", "pushremote", "description"}
RULES = ("AGENTS.md", "CLAUDE.md", ".kiro/steering", ".qoder/rules", ".cursor/rules",
         ".agents/skills", ".claude/skills", "openspec")


def remote_identity(value):
    require(isinstance(value, str) and len(value) <= 2048, "scope_denied", "远端地址缺失或过长")
    match = re.fullmatch(r"git@([\w.-]+):([\w./-]+)", value)
    if match:
        value = "ssh://git@" + match[1] + "/" + match[2]
    try:
        url = urlsplit(value)
        port = url.port
    except ValueError:
        require(False, "scope_denied", "远端地址格式无效")
    require(url.scheme in {"https", "ssh"} and url.hostname and not url.password
            and url.username in ({None, "git"} if url.scheme == "ssh" else {None})
            and not url.query and not url.fragment and re.fullmatch(r"[\w.-]+(?::[0-9]+)?",
                url.netloc.removeprefix("git@"), re.ASCII),
            "scope_denied", "只接受不含凭据的 HTTPS 或 SSH 仓库地址")
    path = url.path.strip("/").removesuffix(".git")
    parts = path.split("/")
    require(len(parts) >= 2 and all(re.fullmatch(r"[\w.-]+", p, re.ASCII) and p not in {".", ".."} for p in parts),
            "scope_denied", "无法确认远端仓库归属")
    if url.hostname == "github.com":
        require(len(parts) == 2 and port in {None, 22 if url.scheme == "ssh" else 443},
                "scope_denied", "GitHub 资源必须明确到仓库")
        return "github.com/" + path.lower()
    return url.hostname.lower() + (f":{port}" if port else "") + "/" + path


def regular(path, limit=65536):
    return path.is_file() and path.resolve() == path and path.stat().st_size <= limit


def verified_directory(value):
    path = Path(value)
    require(path.is_absolute() and path.is_dir() and path.resolve() == path
            and path not in {Path("/"), Path.home(), Path.home().parent},
            "scope_denied", "项目目录必须是已获准的独立真实路径")
    return path


def read_git(repo, *args):
    return git(repo, "--no-optional-locks", "--literal-pathspecs", *args)


def metadata_at(repo, root):
    common = root / ".git"
    require(common.is_dir() and common.resolve() == common, "scope_denied", "缺获准主仓 Git 元数据")
    if repo == root:
        return common, common
    pointer = repo / ".git"
    require(regular(pointer, 4096), "scope_denied", "Worktree 缺 Git 指针")
    prefix, sep, target = pointer.read_text().strip().partition(": ")
    require(prefix == "gitdir" and sep and target, "scope_denied", "Worktree Git 指针无效")
    private = (repo / target).resolve()
    require(private.parent == common / "worktrees" and private.is_dir(), "scope_denied", "Worktree 不属于获准主仓")
    backlink, commonlink = private / "gitdir", private / "commondir"
    require(regular(backlink, 4096) and regular(commonlink, 4096)
            and (private / backlink.read_text().strip()).resolve() == pointer
            and (private / commonlink.read_text().strip()).resolve() == common,
            "scope_denied", "Worktree 双向绑定不匹配")
    return common, private


def config_pairs(path):
    require(regular(path), "scope_denied", "Git 配置缺失、过大或被重定向")
    # 在仓外读取显式配置。禁止 include，避免让 Git 解析项目指向的其他文件。
    raw = read_git(Path("/"), "config", "--file", str(path), "--no-includes", "--null", "--list")
    return [row.split("\n", 1) if "\n" in row else (row, None) for row in raw.split("\0") if row]


def git_association(config):
    repo = verified_directory(config["repo"])
    root = verified_directory(config.get("repositoryRoot", str(repo)))
    common, private = metadata_at(repo, root)
    for folder in {common, private}:
        require(not any(os.path.lexists(folder / item) for item in
                        ("objects/info/alternates", "objects/info/http-alternates"))
                and (folder != common or not os.path.lexists(folder / "commondir")),
                "scope_denied", "拒绝外部 Git 对象库或元数据重定向")
    for folder, names in ((common, ("objects", "refs", "packed-refs")),
                          (private, ("HEAD", "index", "logs"))):
        require(all(not (folder / name).is_symlink() for name in names),
                "scope_denied", "Git 元数据不得重定向")
    pairs = config_pairs(common / "config")
    overrides = private / "config.worktree"
    if os.path.lexists(overrides):
        per_tree = config_pairs(overrides)
        require(all(key in {"core." + item for item in CORE - {"bare", "repositoryformatversion"}}
                    for key, _ in per_tree), "scope_denied", "Worktree 配置含未获准选项")
        pairs += per_tree
    urls = {}
    remote_pairs = []
    core = {}
    for key, value in pairs:
        section, _, option = key.partition(".")
        name, _, field = option.rpartition(".")
        require((section == "core" and option in CORE) or key == "extensions.worktreeconfig"
                or (section == "remote" and name and field in REMOTE)
                or (section == "branch" and name and field in BRANCH),
                "scope_denied", "Git 配置超出固定初始化配置与允许的分支、远端元数据")
        if section == "core":
            core[option] = value
        if section == "remote":
            remote_pairs.append([key, value])
            urls.setdefault(name, {})
            if field in {"url", "pushurl"}:
                urls[name].setdefault(field, []).append(remote_identity(value))
    require(core.get("bare") == "false", "scope_denied", "试点必须使用非 bare Git 仓库")
    require(all("url" in fields for fields in urls.values()), "scope_denied", "远端缺少获准仓库地址")
    expected = config.get("expectedRemotes", {})
    approved = {name: remote_identity(value) for name, value in expected.items()}
    require(set(approved) == set(urls) and all(
        set(fields["url"] + fields.get("pushurl", [])) == {approved[name]} for name, fields in urls.items()),
        "scope_denied", "本地 Git 远端与获准归属不匹配")
    require(read_git(repo, "rev-parse", "--show-toplevel") == str(repo), "scope_denied", "本地 Git 根目录不符")
    return repo, {"root": str(root), "remotes": approved, "remoteDigest": digest(remote_pairs),
                  "worktree": root != repo}


def rules_at(repo):
    return [name for name in RULES if (repo / name).exists()
            and (repo / name).resolve().is_relative_to(repo)]


def project_context(config, resources):
    spec = config["projectResource"]
    matches = [row for row in resources if row.get("id") == spec["id"]]
    require(len(matches) == 1, "scope_denied", "获准的 Project 资源不存在或不唯一")
    row = matches[0]
    require(row.get("project_id") == config["project"] and row.get("workspace_id") == config["workspace"],
            "scope_denied", "Project 资源作用域不符")
    ref = row.get("resource_ref")
    require(isinstance(ref, dict), "unknown_interface", "Project 资源引用格式无法验证")
    repo = verified_directory(config["repo"])
    if spec["type"] == "local_directory":
        require(row.get("resource_type") == "local_directory" and ref.get("daemon_id") == spec["daemonId"]
                and ref.get("execution_mode", "in_place") == spec["executionMode"],
                "scope_denied", "本地资源类型、Daemon 或执行模式不符")
        root = verified_directory(config.get("repositoryRoot", str(repo)))
        require(ref.get("local_path") == str(root), "scope_denied", "本地资源实际目录不符")
    else:
        require(row.get("resource_type") == "github_repo" and spec["executionMode"] == "worktree"
                and remote_identity(ref.get("url")) == remote_identity(spec["url"]),
                "scope_denied", "GitHub Project 资源与获准仓库不符")
    if spec.get("git", True):
        _, association = git_association(config)
        if spec["type"] == "github_repo":
            require(remote_identity(spec["url"]) in association["remotes"].values(),
                    "scope_denied", "本地检出与 GitHub Project 不同源")
        kind = ("github-repository" if spec["type"] == "github_repo" else
                "local-git-with-remote" if association["remotes"] else "local-git")
    else:
        require(spec["type"] == "local_directory" and spec["executionMode"] == "in_place"
                and not any(os.path.lexists(parent / ".git") for parent in (repo, *repo.parents)),
                "scope_denied", "非 Git 目录仅能在独立本地目录串行运行")
        association = {}
        kind = "local-directory"
    return {"projectId": config["project"], "resourceId": spec["id"], "resourceType": kind,
            "directory": str(repo), "daemonId": spec["daemonId"], "executionMode": spec["executionMode"],
            "git": association or None, "rules": rules_at(repo), "gitPush": False}


def native_candidate_config(config, run_id):
    """使用已验证的 Daemon 目录索引定位本次 Developer 的 Worktree。"""
    import hashlib
    import json

    from .contract import EnterpriseError, safe_path
    from .live_policy import uuid

    spec = config.get("nativeWorktree")
    if not spec:
        return config
    root = verified_directory(spec["workspacesRoot"])
    key = hashlib.sha256((config["workspace"] + "\0" + uuid(run_id)).encode()).hexdigest()[:32]
    index = root / ".task_roots" / key / "root.json"
    require(regular(index, 8192), "stale_evidence", "Daemon 缺独立可验证的 Run 目录记录")
    try:
        row = json.loads(index.read_text())
    except (ValueError, OSError) as error:
        raise EnterpriseError("stale_evidence", "Daemon 的 Run 目录记录不可读") from error
    require(isinstance(row, dict) and row.get("workspace_id") == config["workspace"]
            and row.get("task_id") == run_id and isinstance(row.get("relative_path"), str),
            "scope_denied", "Daemon 的 Run 目录不属于当前 Workspace 与 Run")
    relative = safe_path(row["relative_path"])
    require(len(relative.parts) == 2, "scope_denied", "Daemon 的 Run 目录层级无效")
    path = verified_directory(root / relative / "worktree")
    selected = {**config, "repo": str(path), "repositoryRoot": config.get("repositoryRoot", config["repo"])}
    _, association = git_association(selected)
    require(association["worktree"] is True, "scope_denied", "实际 Run 不在已授权仓的 Worktree 中")
    return selected
