"""合成 Developer 与独立判卷器。仅修改包内固定夹具。"""
import json
import os
import subprocess
import sys
import tempfile
from html.parser import HTMLParser
from pathlib import Path

from .contract import ROOT, EnterpriseError, digest, require, safe_path
from .runtimes import compare_project_rules

FIXTURE = ROOT / "tests" / "fixtures" / "pilot"
RULE_FILES = ("AGENTS.md", "CLAUDE.md", ".agents/skills/project-rule/SKILL.md")
BASE_FILES = ("index.html", "app.js", "server.py", *RULE_FILES)
TARGET = "index.html"
ACCEPTANCE = ("button-end-alignment", "required-email", "project-rules-unchanged")
DEVELOPER = "synthetic-developer"
REVIEWER = "synthetic-independent-reviewer"


def git(repo, *args):
    env = {"PATH": os.defpath, "HOME": str(repo), "LANG": "C",
           "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
           "GIT_TERMINAL_PROMPT": "0", "GIT_ALLOW_PROTOCOL": "",
           "GIT_AUTHOR_DATE": "2026-01-01T00:00:00Z",
           "GIT_COMMITTER_DATE": "2026-01-01T00:00:00Z"}
    command = ["git", "-c", "core.hooksPath=/dev/null", "-c", "user.name=Enterprise Synthetic",
               "-c", "user.email=synthetic@example.invalid", "-C", str(repo), *args]
    result = subprocess.run(command, env=env, capture_output=True, text=True, timeout=5, check=False)
    require(result.returncode == 0, "git_failed", "合成仓 Git 命令失败")
    return result.stdout.rstrip("\n")


def prepare(directory):
    repo = Path(directory)
    require(not repo.is_symlink(), "path_denied", "合成仓路径不能是符号链接")
    if repo.exists():
        require(repo.is_dir() and (repo / ".git").is_dir() and not (repo / ".git").is_symlink(),
                "scope_denied", "已有目录不是本地合成仓")
        return repo, git(repo, "rev-list", "--max-parents=0", "HEAD")
    # 就绪前不发布目录，异常退出不会留下半初始化仓库挡住下一次尝试。
    with tempfile.TemporaryDirectory(prefix=".fixture-", dir=repo.parent) as staging:
        candidate = Path(staging) / "repo"
        candidate.mkdir(mode=0o700)
        for name in BASE_FILES:
            target = candidate / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes((FIXTURE / name).read_bytes())
        git(candidate, "init", "--quiet", "--initial-branch=main")
        git(candidate, "add", "--", *BASE_FILES)
        git(candidate, "commit", "--quiet", "-m", "合成基线")
        base = git(candidate, "rev-parse", "HEAD")
        candidate.rename(repo)
    return repo, base


def develop(repo, request, inject_defect=False):
    path = safe_path(TARGET)
    require(str(path) in request["allowedPaths"], "path_denied", "Developer 无权修改目标")
    target = repo / path
    require(target.is_file() and target.resolve() == target, "path_denied", "目标不能经符号链接")
    base = git(repo, "show", request["baseSha"] + ":" + TARGET) + "\n"
    require(git(repo, "status", "--porcelain") in {"", " M index.html"},
            "path_denied", "合成工作区含意外变更")
    updated = base.replace('class="actions"', 'class="actions" style="display:flex;justify-content:flex-end"')
    if not inject_defect:
        updated = updated.replace('type="text"', 'type="email" required')
    actual_sha = git(repo, "rev-parse", "HEAD")
    if actual_sha != request["baseSha"]:
        require(git(repo, "show", f"{actual_sha}:{TARGET}") + "\n" == updated
                and git(repo, "status", "--porcelain") == "", "state_conflict", "旧工作树结果不一致")
        return actual_sha
    target.write_text(updated)
    git(repo, "add", "--", TARGET)
    git(repo, "commit", "--quiet", "-m", "完成合成登记表修改")
    return git(repo, "rev-parse", "HEAD")


class Form(HTMLParser):
    def __init__(self, source):
        super().__init__()
        self.inputs = []
        self.action_styles = []
        self.feed(source)

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "input":
            self.inputs.append(values)
        if tag == "div" and values.get("class") == "actions":
            self.action_styles.append(values.get("style"))


def check_candidate(repo, request, candidate):
    require(candidate == git(repo, "rev-parse", "HEAD"), "stale_evidence", "SHA 已变更")
    require(git(repo, "status", "--porcelain") == "", "stale_evidence", "工作树未清洁")
    baseline = request["baseSha"]
    changed = git(repo, "diff", "--name-only", "--no-renames", baseline, candidate).splitlines()
    require(bool(changed) and set(changed) <= set(request["allowedPaths"]),
            "path_denied", "变更涉及未授权路径")
    original_rules = {p: git(repo, "show", f"{baseline}:{p}") for p in RULE_FILES}
    staged_rules = {p: git(repo, "show", f"{candidate}:{p}") for p in RULE_FILES}
    compare_project_rules(digest(original_rules), digest(staged_rules))
    return changed


def review(repo, request, candidate):
    require(request["role"] == "reviewer", "role_denied", "仅 Reviewer 可签发独立证据")
    check_candidate(repo, request, candidate)
    form = Form(git(repo, "show", f"{candidate}:{TARGET}"))
    tests = {
        "button-end-alignment": "display:flex;justify-content:flex-end" in form.action_styles,
        "required-email": any(i.get("id") == "email" and i.get("type") == "email" and "required" in i
                              for i in form.inputs),
        "project-rules-unchanged": True,
    }
    require(set(request["acceptance"]) <= tests.keys(), "evidence_denied", "存在未知验收条目")
    report = {criterion: tests[criterion] for criterion in request["acceptance"]}
    return {"sha": candidate, "checks": report, "issuer": REVIEWER,
            "digest": digest({"request": request, "sha": candidate, "checks": report}),
            "outcome": "passed" if all(report.values()) else "failed"}


def run_role(repo, request, candidate=None, inject_defect=False):
    # Developer 与 Reviewer 的调用和签发器分开；本地只执行固定夹具，无任意命令入口。
    fields = {name: request[name] for name in ("packageId", "revision", "attempt", "role", "actionKey")}
    try:
        if request["role"] == "developer":
            result = {"outcome": "passed", "sha": develop(repo, request, inject_defect), "issuer": DEVELOPER}
        else:
            result = independent_review(repo, request, candidate)
    except EnterpriseError as error:
        result = {"outcome": "failed", "reason": error.code,
                  "issuer": DEVELOPER if request["role"] == "developer" else REVIEWER}
    if request.get("standardsRef"):
        result["standardsDigest"] = request["standardsRef"]["sha256"]
    return {**fields, **result}


def independent_review(repo, request, candidate):
    # 判据位于受控代码路径。验证子进程只读 Git，不加载工作树内的脚本或环境。
    result = subprocess.run([sys.executable, "-B", "-m", "scripts.enterprise.pilot"],
                            input=json.dumps({"repo": str(repo), "request": request, "candidate": candidate}),
                            cwd=ROOT, env={"PATH": os.defpath, "HOME": str(repo), "LANG": "C"},
                            capture_output=True, text=True, timeout=12, check=False)
    message = json.loads(result.stdout) if result.returncode == 0 else {}
    require(message.get("outcome") in {"passed", "failed"}, "verification_unavailable", "独立判卷未返回结果")
    return message


if __name__ == "__main__":
    payload = json.load(sys.stdin)
    try:
        report = review(Path(payload["repo"]), payload["request"], payload["candidate"])
    except EnterpriseError as error:
        report = {"issuer": REVIEWER, "outcome": "failed", "reason": error.code}
    print(json.dumps(report))
