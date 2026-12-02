"""基于操作员本地公司仓生成只读装配差异。"""
import argparse
import hashlib
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

from .contract import ROOT, EnterpriseError, digest, require
from .live_runtime import instruction_block
from .native import UUID

SETUP = ROOT / "docs/agent-setup"
MANIFEST = SETUP / "professional-assembly.json"
SYNC = Path("scripts/multica-sync")
LANGUAGES = ("zh_CN", "en_US")
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
SHA = re.compile(r"[a-f0-9]{64}")


def git(repo, *args):
    result = subprocess.run(["git", "--no-optional-locks", "-C", str(repo), *args],
                            capture_output=True, timeout=5, check=False)
    require(result.returncode == 0, "invalid_source", "公司资产仓无法读取或目标资产存在未提交改动")
    return result.stdout.decode("utf-8").strip("\n")


def asset(repo, tracked, relative):
    path = repo / relative
    require(relative.as_posix() in tracked and path.is_file() and path.resolve() == path,
            "invalid_source", "公司资产必须来自当前 Git 快照中的常规文件")
    return path


def instruction_digest(path):
    return text_digest(instruction_block(path.read_text(encoding="utf-8")))


def text_digest(content):
    return hashlib.sha256(content.encode()).hexdigest()


def merged_instructions(path, target, manifest):
    original = instruction_block(path.read_text(encoding="utf-8"))
    overlay_path = SETUP / manifest["leaderCandidate" if target == "leader" else "squad"]
    overlay = instruction_block(overlay_path.read_text(encoding="utf-8"))
    if target == "leader":
        # 公司角色增强只绑定 Native。既有 Managed 继续由原指令和控制器执行。
        overlay = overlay.split("\n### Managed Workflow\n", 1)[0].strip()
    return ("# Enterprise Native 增量\n\n" + overlay +
            "\n\n# 公司版基线\n\n" + original +
            "\n\n执行时先应用本项目授权与 Enterprise Native 增量。"
            "公司基线中的外部写入、部署、通知与额外唤醒需要有效授权，且须与原生交接对账。\n")


def json_file(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def skill_index(tracked, tree):
    skills = {}
    for name in tracked:
        file = Path(name)
        if file.is_relative_to(tree / "skills") and file.name == "SKILL.md":
            key = file.parent.name
            require(key not in skills and SLUG.fullmatch(key), "invalid_source", "公司 Skill 标识重复或不合法")
            skills[key] = file.parent
    return skills


def content_digest(repo, tracked, directory):
    files = sorted(name for name in tracked if name.startswith(directory.as_posix() + "/"))
    return digest({name[len(directory.as_posix()) + 1:]:
                   hashlib.sha256(asset(repo, tracked, Path(name)).read_bytes()).hexdigest() for name in files})


def skill_closure(repo, tracked, skills, requested):
    ordered, visiting = {}, set()

    def visit(name):
        if name in ordered:
            return
        require(name in skills and name not in visiting, "invalid_source", "公司 Skill 依赖缺失或循环")
        visiting.add(name)
        path = asset(repo, tracked, skills[name] / "SKILL.md")
        frontmatter = path.read_text(encoding="utf-8").split("---", 2)[1]
        # 公司 Starter 的必需依赖只取 metadata 下的声明，正文工具名不构成安装依赖。
        metadata = re.search(r"(?m)^metadata:[ \t]*\n((?: +[^\n]*\n)*)", frontmatter)
        if metadata:
            for entry in re.finditer(r"(?m)^  (?:orchestrates|uses_platform): *([^\n]*)\n((?: {4,}- +[^\n]*\n)*)",
                                     metadata[1]):
                dependencies = [entry[1].strip(), *re.findall(r"(?m)^ +\- +(.*)$", entry[2])]
                for dependency in dependencies:
                    if dependency.strip("'\" "):
                        visit(dependency.strip("'\" "))
        visiting.remove(name)
        ordered[name] = None

    for name in requested:
        visit(name)
    return list(ordered)


def checked_inventory(inventory):
    if inventory is None:
        return {}, {}, None
    require(isinstance(inventory, dict) and set(inventory) == {"agents", "skills", "squad"},
            "invalid_inventory", "库存需包含显式 Agent、Skill 与 Squad 回读")
    agents, skills, squad = inventory["agents"], inventory["skills"], inventory["squad"]
    require(isinstance(agents, dict) and isinstance(skills, dict) and (squad is None or isinstance(squad, dict)),
            "invalid_inventory", "库存结构无效")
    fields = set().union(*(set(row) for row in agents.values() if isinstance(row, dict)))
    require(fields <= {"id", "sha256", "skills", "bound"},
            "invalid_inventory", "请提供精简库存，不含账户、Runtime 和模型详情")
    for key, row in [*agents.items(), *skills.items(), *([("squad", squad)] if squad is not None else [])]:
        require(SLUG.fullmatch(key) and isinstance(row, dict)
                and isinstance(row.get("id"), str) and UUID.fullmatch(row["id"])
                and isinstance(row.get("sha256"), str) and SHA.fullmatch(row["sha256"]),
                "invalid_inventory", "库存资源需提供唯一平台 ID 和已核验摘要")
    for row in agents.values():
        require(type(row.get("bound")) is bool and isinstance(row.get("skills"), list)
                and all(isinstance(value, str) and SLUG.fullmatch(value) for value in row["skills"]),
                "invalid_inventory", "Agent 回读需包含绑定状态和已挂载 Skill")
    for assets in (agents, skills):
        require(len({row["id"] for row in assets.values()}) == len(assets),
                "invalid_inventory", "同一平台资源不能映射到多个逻辑资产")
    if squad is not None:
        members = squad.get("members")
        require(isinstance(members, dict) and all(SLUG.fullmatch(key) and isinstance(value, str)
                and UUID.fullmatch(value) for key, value in members.items()),
                "invalid_inventory", "Squad 成员必须精确映射到平台 ID")
    return agents, skills, squad


def delta(source_sha, previous, known):
    if previous:
        action = "reuse" if previous["sha256"] == source_sha else "review-difference"
        return {"action": action, "id": previous["id"], "currentSha256": previous["sha256"]}
    return {"action": "add" if known else "discover"}


def overlay_delta(role, source, target, manifest, previous, known):
    overlay_sha = text_digest(merged_instructions(source, target, manifest))
    overlay = delta(overlay_sha, previous, known)
    role["enterpriseInstructionsSha256"] = overlay_sha
    role["overlayAction"] = overlay["action"]
    if overlay["action"] == "reuse":
        role["action"] = "reuse"


def preview(repository, starter, language="zh_CN", selected=(), inventory=None, revision=None):
    manifest = json_file(MANIFEST)
    policy = manifest["companyBaseline"]
    tree = Path("templates") / language
    require(language in LANGUAGES and starter in policy["starters"], "invalid_config", "未知语言或公司 Starter")
    repo = Path(repository).expanduser().resolve()
    require(Path(git(repo, "rev-parse", "--show-toplevel")).resolve() == repo, "invalid_source", "请指定公司仓根目录")
    head = git(repo, "rev-parse", "HEAD")
    require(revision is None or head == revision, "invalid_source", "公司仓 HEAD 与指定快照不一致")
    git(repo, "-c", "core.fsmonitor=false", "diff", "--quiet", "HEAD", "--", tree.as_posix(), SYNC.as_posix(), "LICENSE")
    tracked = set(git(repo, "ls-tree", "-r", "--name-only", "-z", head, "--", tree.as_posix(),
                      SYNC.as_posix(), "LICENSE").rstrip("\0").split("\0"))
    config_path = SYNC / policy["starters"][starter]
    config = json_file(asset(repo, tracked, config_path))
    squad_spec = config["squad"]
    expected_squad = tree / "squad" / starter / "squad.md"
    require(squad_spec["leader"] == "leader" and tree / squad_spec["instructions_file"] == expected_squad,
            "invalid_source", "公司 Starter 的 Leader 或 Squad 路径异常")
    specs = {row["stem"]: row for row in config["agents"]}
    require(len(specs) == len(config["agents"]) and "leader" in specs
            and all(SLUG.fullmatch(role) for role in specs), "invalid_source", "公司 Starter 角色标识异常")
    selection = set(selected) | {"leader"} if selected else set(specs)
    require(selection <= specs.keys(), "invalid_config", "选择的角色不在当前公司 Starter")
    agents, installed_skills, squad = checked_inventory(inventory)
    known = inventory is not None
    company_skills = skill_index(tracked, tree)
    wanted_skills, roles = {}, []
    for role, spec in specs.items():
        if role not in selection:
            continue
        directory = tree / "agents" / (role + ".md")
        source_file = asset(repo, tracked, directory)
        source_sha = instruction_digest(source_file)
        needed = skill_closure(repo, tracked, company_skills, spec["skills"])
        enhancements = policy["enhancements"].get(role, [])
        optional = policy.get("optionalEnhancements", {}).get(role, [])
        wanted_skills.update(dict.fromkeys([*needed, *enhancements, *optional]))
        current = agents.get(role)
        member = (squad or {}).get("members", {}).get(role)
        membership = ("reuse" if current and member == current["id"] else "conflict") if member else (
            "add" if known else "discover")
        fallback = manifest["roles"].get(role, {}).get("instructions") or (
            manifest["leaderCandidate"] if role == "leader" else manifest["baseline"].get(role))
        roles.append({"role": role, "companyRole": spec["role"], "source": directory.as_posix(),
                      "sha256": source_sha, **delta(source_sha, current, known),
                      "skills": needed, "enterpriseAdditions": enhancements, "optionalSkills": optional,
                      "missingBindings": sorted(set(needed + enhancements) - set((current or {}).get("skills", []))),
                      "modelBinding": "preserve" if current and current["bound"] else "manual",
                      "membership": membership, "publicFallbackInstructions": fallback})
        if role == "leader":
            overlay_delta(roles[-1], source_file, role, manifest, current, known)
    skills = []
    for name in wanted_skills:
        if name in company_skills:
            source = company_skills[name]
            source_sha = content_digest(repo, tracked, source)
            origin = "company-local"
        else:
            source = Path("package/enterprise" if name == "multica-enterprise" else "package/skills/" + name)
            source_sha = digest({"SKILL.md": hashlib.sha256((ROOT / source / "SKILL.md").read_bytes()).hexdigest()})
            origin = "enterprise"
        skills.append({"skill": name, "origin": origin, "source": source.as_posix(), "sha256": source_sha,
                       **delta(source_sha, installed_skills.get(name), known)})
    squad_file = asset(repo, tracked, expected_squad)
    squad_sha = instruction_digest(squad_file)
    squad_delta = {"source": expected_squad.as_posix(), "sha256": squad_sha, **delta(squad_sha, squad, known)}
    overlay_delta(squad_delta, squad_file, "squad", manifest, squad, known)
    entrypoints = {key: asset(repo, tracked, Path(value)).relative_to(repo).as_posix()
                   for key, value in policy["entrypoints"].items()}
    plan = {"dryRun": True, "companyRevision": head, "language": language, "starter": starter,
            "starterConfig": config_path.as_posix(), "entrypoints": entrypoints,
            "roles": roles, "skills": skills,
            "squad": squad_delta,
            "inventoryProvided": known, "apply": "manual", "rollback": "restore-reviewed-previous-values"}
    return {**plan, "planDigest": digest(plan)}


def discover_candidates(remote, plan):
    """发现候选供操作员核对。名称命中不能替代精确 ID 和内容摘要。"""
    remote.project()
    agents = remote.inventory("agent")
    skills = remote.inventory("skill")
    squads = remote.inventory("squad")
    workspace = remote.config["workspace"]

    def candidates(rows, matched):
        return sorted(row["id"] for row in rows if row.get("workspace_id") == workspace
                      and isinstance(row.get("id"), str) and UUID.fullmatch(row["id"])
                      and isinstance(row.get("name"), str) and matched(row["name"].lower()))

    def compact(name):
        return re.sub(r"[^a-z0-9]", "", name.lower())

    def agent_matches(name, role):
        # 公司实例名可有项目后缀，专审在 Squad 中也可能统一显示为 Reviewer。
        prefix = compact(name.split("-", 1)[0])
        role_names = {compact(role["role"])}
        if not role["role"].endswith("-reviewer"):
            role_names.add(compact(role["companyRole"]))
        return prefix in role_names or compact(name).removeprefix("enterprise") in role_names

    return {"authority": "configured-project-read-only",
            "agents": {role["role"]: candidates(agents, lambda name: agent_matches(name, role))
                       for role in plan["roles"]},
            "skills": {skill["skill"]: candidates(skills, lambda name: name == skill["skill"])
                       for skill in plan["skills"]},
            "squads": candidates(squads, lambda _: True)}


def write_instructions(repo, plan, target, output):
    import os

    repo, output = Path(repo).resolve(), Path(output).expanduser().absolute()
    output = output.parent.resolve() / output.name
    require(target in {"leader", "squad"}
            and not output.is_relative_to(repo) and not output.is_relative_to(ROOT),
            "invalid_output", "请为 Leader 或 Squad 指定仓外的全新私有文件")
    # 私有产物须置于仓库之外，防止其他相邻 Git 工作树被意外污染。
    for parent in [output.parent, *output.parent.parents]:
        require(not (parent / ".git").exists(), "invalid_output", "私有指令不得写入 Git 工作树")
    require(output.parent.is_dir() and output.parent.stat().st_uid == os.getuid()
            and output.parent.stat().st_mode & 0o077 == 0,
            "invalid_output", "私有指令目录需属于当前用户，权限为 0700")
    spec = plan["squad"] if target == "squad" else next(item for item in plan["roles"] if item["role"] == target)
    source = repo / spec["source"]
    instructions = merged_instructions(source, target, json_file(MANIFEST))
    require(git(repo, "rev-parse", "HEAD") == plan["companyRevision"]
            and text_digest(instructions) == spec["enterpriseInstructionsSha256"],
            "plan_changed", "指令源已变化，请重新预演")
    with os.fdopen(os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600),
                   "w", encoding="utf-8") as stream:
        stream.write(instructions)
    return {"target": target, "sha256": text_digest(instructions)}


def main():
    parser = argparse.ArgumentParser(description="生成私有公司资产装配预演")
    parser.add_argument("--company-repo", type=Path, required=True)
    parser.add_argument("--company-revision")
    parser.add_argument("--starter", default="software-development")
    parser.add_argument("--language", choices=LANGUAGES, default="zh_CN")
    parser.add_argument("--role", action="append", default=[])
    parser.add_argument("--inventory", type=Path)
    parser.add_argument("--platform-config", type=Path, help="读取现有配置指定项目中的平台候选")
    parser.add_argument("--instructions-target", choices=("leader", "squad"))
    parser.add_argument("--write-instructions", type=Path)
    args = parser.parse_args()
    try:
        inventory = json_file(args.inventory) if args.inventory else None
        require(not args.inventory or isinstance(inventory, dict), "invalid_inventory", "库存文件必须是 JSON 对象")
        require(bool(args.instructions_target) == bool(args.write_instructions),
                "invalid_config", "指令目标和私有输出路径须同时指定")
        result = preview(args.company_repo, args.starter, args.language, args.role, inventory, args.company_revision)
        if args.platform_config:
            from .live_policy import load_config
            from .platform import find_cli
            from .transport import MulticaTransport

            config = load_config(args.platform_config)
            cli = find_cli(config.get("cli"))
            require(cli, "temporarily_unavailable", "未发现用于只读装配的 Multica CLI")
            result["discoveredCandidates"] = discover_candidates(MulticaTransport(cli, config), result)
        if args.write_instructions:
            result["privateInstructions"] = write_instructions(args.company_repo, result, args.instructions_target,
                                                               args.write_instructions)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError, KeyError, IndexError, TypeError, subprocess.TimeoutExpired, EnterpriseError) as error:
        code = error.code if isinstance(error, EnterpriseError) else "invalid_input_or_source"
        message = str(error) if isinstance(error, EnterpriseError) else "无法读取本地公司资产或库存"
        print(json.dumps({"ok": False, "code": code, "message": message}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
