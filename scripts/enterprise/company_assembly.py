"""基于操作员本地公司仓生成只读装配差异。"""
import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

from .contract import ROOT, EnterpriseError, digest, require, safe_path
from .figma_workflow import role_instruction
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


def role_instructions(path, role, manifest):
    original = instruction_block(path.read_text(encoding="utf-8"))
    if role == "leader":
        prompt = merged_instructions(path, role, manifest)
    else:
        prompt = (original + "\n\n# Enterprise Native 增量\n\n"
                  "先核对父子 Issue、Project、Git 基线及路径授权。按职责自动发现并加载独立的 "
                  "himate-development-standards，核对项目自身规则和实际加载记录。"
                  "按公司角色原有契约产出交付物，回传实际候选、验证结果和交接对象。"
                  "外部写入、部署及通知需要有效授权。规则或门禁冲突时暂停对应操作并回传双方来源。"
                  "在 Enterprise Native 模式只提交本子任务回证，由 Leader 对账后推进。")
    if addition := role_instruction(role):
        prompt += "\n\n" + addition
    return prompt


def merged_instructions(path, target, manifest):
    original = instruction_block(path.read_text(encoding="utf-8"))
    overlay_path = SETUP / manifest["leaderCandidate" if target == "leader" else "squad"]
    overlay = instruction_block(overlay_path.read_text(encoding="utf-8"))
    if target == "leader":
        # 公司角色增强只绑定 Native。既有 Managed 继续由原指令和控制器执行。
        overlay = overlay.split("\n### Managed Workflow\n", 1)[0].strip()
    return ("# Enterprise Native 增量\n\n" + overlay +
            "\n\n# 公司版基线\n\n" + original +
            "\n\n保留公司基线的职责、输入输出和质量门禁。"
            "公司基线中的外部写入、部署、通知与额外唤醒需要有效授权，且须与原生交接对账。"
            "指令或门禁有实质冲突时，暂停对应步骤并交由用户裁决。\n")


def json_file(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def skill_index(tracked, tree):
    skills = {}
    for name in tracked:
        file = Path(name)
        if file.is_relative_to(tree / "skills") and file.name == "SKILL.md" and "_lib" not in file.parts:
            key = file.parent.name
            require(key not in skills and SLUG.fullmatch(key), "invalid_source", "公司 Skill 标识重复或不合法")
            skills[key] = file.parent
    return skills


def content_digest(repo, tracked, directory):
    files = sorted(name for name in tracked if name.startswith(directory.as_posix() + "/"))
    return digest({name[len(directory.as_posix()) + 1:]:
                   hashlib.sha256(asset(repo, tracked, Path(name)).read_bytes()).hexdigest() for name in files})


def supporting_files(repo, tracked, directory):
    files, skipped = {}, {}
    for name in sorted(tracked):
        path = Path(name)
        if not path.is_relative_to(directory) or path == directory / "SKILL.md":
            continue
        relative = path.relative_to(directory).as_posix()
        if (path.name.lower() in {"license", "license.md", "license.txt", ".ds_store", ".env", "config.local.json"}
                or path.name.startswith(".env.") and path.name != ".env.example"
                or path.name.endswith((".local.json", ".private.json", ".pyc"))
                or any(part in {".git", "__pycache__", "node_modules", ".venv", "__MACOSX", "_lib"}
                       for part in path.relative_to(directory).parts[:-1])):
            skipped[relative] = "source-only"
            continue
        source = asset(repo, tracked, path)
        try:
            safe_path(relative)
            files[relative] = source.read_text(encoding="utf-8")
        except (UnicodeDecodeError, EnterpriseError):
            skipped[relative] = "native-import-unsupported"
    return files, skipped


def skill_dependencies(document):
    header = re.match(r"\A---[ \t]*\n(.*?)\n---[ \t]*(?:\n|$)", document, re.S)
    require(header, "invalid_source", "公司 Skill 缺少可解析的 frontmatter")
    metadata = re.search(r"(?m)^metadata:[ \t]*\n((?:[ \t]+[^\n]*\n?)*)", header[1])
    dependencies = {}
    if metadata:
        for entry in re.finditer(r"(?m)^  (?:orchestrates|uses_platform): *([^\n]*)(?:\n|$)((?: {4,}[^\n]*\n?)*)",
                                 metadata[1]):
            values = [entry[1], *re.findall(r"(?m)^ +\- +(.*)$", entry[2])]
            for raw in values:
                value = raw.split(" #", 1)[0].strip("'\" ")
                if value:
                    require(SLUG.fullmatch(value), "invalid_source", "公司 Skill 依赖字段不符合 Bootstrap 契约")
                    dependencies[value] = None
    return list(dependencies)


def skill_closure(repo, tracked, skills, requested):
    ordered, visiting = {}, set()

    def visit(name):
        if name in ordered:
            return
        require(name in skills and name not in visiting, "invalid_source", "公司 Skill 依赖缺失或循环")
        visiting.add(name)
        path = asset(repo, tracked, skills[name] / "SKILL.md")
        for dependency in skill_dependencies(path.read_text(encoding="utf-8")):
            visit(dependency)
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


def overlay_delta(role, instructions, previous, known):
    overlay_sha = text_digest(instructions)
    overlay = delta(overlay_sha, previous, known)
    role["enterpriseInstructionsSha256"] = overlay_sha
    role["overlayAction"] = overlay["action"]
    if overlay["action"] == "reuse":
        role["action"] = "reuse"


def source_tree(repository, language, revision):
    require(language in LANGUAGES, "invalid_config", "未知公司资产语言")
    tree = Path("templates") / language
    repo = Path(repository).expanduser().resolve()
    require(Path(git(repo, "rev-parse", "--show-toplevel")).resolve() == repo, "invalid_source", "请指定公司仓根目录")
    head = git(repo, "rev-parse", "HEAD")
    require(revision is None or head == revision, "invalid_source", "公司仓 HEAD 与指定快照不一致")
    git(repo, "-c", "core.fsmonitor=false", "diff", "--quiet", "HEAD", "--", tree.as_posix(), SYNC.as_posix(), "LICENSE")
    tracked = set(git(repo, "ls-tree", "-r", "--name-only", "-z", head, "--", tree.as_posix(),
                      SYNC.as_posix(), "LICENSE").rstrip("\0").split("\0"))
    return repo, head, tree, tracked


def starter_specs(repo, tree, tracked, policy, starter):
    config_path = SYNC / policy["starters"][starter]
    config = json_file(asset(repo, tracked, config_path))
    squad_spec = config["squad"]
    expected_squad = tree / "squad" / starter / "squad.md"
    require(squad_spec["leader"] == "leader" and tree / squad_spec["instructions_file"] == expected_squad,
            "invalid_source", "公司 Starter 的 Leader 或 Squad 路径异常")
    specs = {row["stem"]: {**row, "displayName": row.get("name", row["role"]).removesuffix("-demo-u0000"),
                          "starters": [starter]} for row in config["agents"]}
    require(len(specs) == len(config["agents"]) and "leader" in specs
            and all(SLUG.fullmatch(role) for role in specs), "invalid_source", "公司 Starter 角色标识异常")
    sources = {"squad": expected_squad.as_posix(), "config": config_path.as_posix()}
    for key, name in (("issue", "issue.md"), ("guide", "README.md")):
        path = expected_squad.with_name(name)
        if path.as_posix() in tracked:
            sources[key] = asset(repo, tracked, path).relative_to(repo).as_posix()
    return specs, sources, squad_spec.get("name", starter)


def pool_specs(repo, tree, tracked, policy):
    roles, starters = {}, {}
    for starter in policy["starters"]:
        specs, files, name = starter_specs(repo, tree, tracked, policy, starter)
        starters[starter] = {"name": name, "roles": list(specs), "sources": files,
                             "sha256": {key: hashlib.sha256(asset(repo, tracked, Path(path)).read_bytes()).hexdigest()
                                        for key, path in files.items()}}
        for role, spec in specs.items():
            combined = roles.setdefault(role, {**spec, "skills": [], "starters": []})
            require(combined["role"] == spec["role"], "invalid_source", "公司 Starter 的同一角色存在职责标识冲突")
            combined["skills"] = list(dict.fromkeys([*combined["skills"], *spec["skills"]]))
            combined["starters"].append(starter)
    for role, spec in policy.get("onDemandRoles", {}).items():
        require(role not in roles, "invalid_source", "按需公司角色已经进入 Starter，请核对角色配置")
        roles[role] = {**spec, "displayName": spec["role"], "starters": []}
    sources = {Path(name).stem for name in tracked if Path(name).parent == tree / "agents" and name.endswith(".md")}
    require(sources == roles.keys(), "invalid_source", "公司 Agent 源文件与 Starter、按需角色登记不一致")
    return roles, starters


def skill_references(document, company_skills):
    return sorted(set(re.findall(r"\bmultica-[a-z0-9-]+\b", document)) & company_skills.keys())


def role_description(document, original):
    section = re.search(r"(?m)^【我是谁】\n([^\n]+)", original)
    return section[1].strip() if section else document.splitlines()[0].removeprefix("# ").removesuffix(" Agent Instructions")


def contract_conflicts(repo, roles, company_skills, squad):
    sources = [row["source"] for row in roles if row["role"] == "leader"]
    if squad:
        sources.append(squad["source"])
    wakeups = [name for name in sources if "WC-HANDOFF-3" in (repo / name).read_text(encoding="utf-8")]
    conflicts = []
    if wakeups:
        conflicts.append({"key": "completion-wakeup", "sources": wakeups, "roles": ["leader"],
                          "impact": "公司预登记完成事件与 Enterprise 原生子任务完成事件可能重复推进。",
                          "decision": "Native 完成条件按本节执行。保留公司原有交接、人工待办和回证。"
                          "先核对 Multica 实际版本及当前作用域内的能力证据。已验证支持内置完成事件时仅使用原生。"
                          "明确不支持时，才可由 Leader 使用已验证并单独获准的公司预登记兼容机制。"
                          "同一完成条件只保留一个有效渠道。能力未知、权限不足或无法对账时暂停。"
                          "写入结果未知时先只读回读，确认既有子任务、Run 和阶段标识后再继续。"
                          "后继研发阶段由 Leader 统一推进。"})
    figma = company_skills.get("multica-platform-figma")
    affected = [row["role"] for row in roles if row["role"] in {"leader", "frontend-developer", "tester"}]
    if figma and affected:
        conflicts.append({"key": "figma-provider", "sources": [(figma / "SKILL.md").as_posix()],
                          "roles": affected, "impact": "公司 Figma 专项使用独立凭据，Enterprise 高保真链路使用官方 MCP/OAuth。",
                          "decision": "高保真场景使用现有 Figma 官方 Remote MCP 与 OAuth。"
                          "前端按需加载独立 figma-ui-restore，QA 独立加载 figma-ui-inspection，使用 Chrome DevTools MCP 核查实际页面。"
                          "公司 PAT 路径只保留给已明确授权且适用的独立兼容任务。同一次设计读取只选择一种方式。"
                          "OAuth 失败时暂停并按原认证流程恢复。不得通过 PAT 绕过认证，凭据只由获准环境注入，"
                          "不进入 Instructions、Issue、日志、归档或公开仓库。"})
    return conflicts


def preview(repository, starter, language="zh_CN", selected=(), inventory=None, revision=None):
    manifest = json_file(MANIFEST)
    policy = manifest["companyBaseline"]
    require(starter is None or starter in policy["starters"], "invalid_config", "未知公司 Starter")
    repo, head, tree, tracked = source_tree(repository, language, revision)
    if starter is None:
        specs, starters = pool_specs(repo, tree, tracked, policy)
        sources, squad_name = None, None
    else:
        specs, sources, squad_name = starter_specs(repo, tree, tracked, policy, starter)
        starters = None
    selection = set(selected) | ({"leader"} if starter and selected else set()) if selected else set(specs)
    require(selection <= specs.keys(), "invalid_config", "选择的角色不在当前公司 Starter")
    agents, installed_skills, squad = checked_inventory(inventory)
    known = inventory is not None
    company_skills = skill_index(tracked, tree)
    wanted_skills, roles = {}, []
    if starter is None and not selected:
        wanted_skills.update(dict.fromkeys(skill_closure(repo, tracked, company_skills, sorted(company_skills))))
    for role, spec in specs.items():
        if role not in selection:
            continue
        directory = tree / "agents" / (role + ".md")
        source_file = asset(repo, tracked, directory)
        document = source_file.read_text(encoding="utf-8")
        original = instruction_block(document)
        source_sha = text_digest(original)
        needed = skill_closure(repo, tracked, company_skills, spec["skills"])
        enhancements = policy["enhancements"].get(role, [])
        optional = policy.get("optionalEnhancements", {}).get(role, [])
        company_optional = [name for name in skill_closure(repo, tracked, company_skills, spec.get("optionalSkills", []))
                            if name not in needed]
        optional = [*company_optional, *optional]
        wanted_skills.update(dict.fromkeys([*needed, *enhancements, *optional]))
        current = agents.get(role)
        member = (squad or {}).get("members", {}).get(role)
        membership = ("reuse" if current and member == current["id"] else "conflict") if member else (
            "add" if known else "discover")
        fallback = manifest["roles"].get(role, {}).get("instructions") or (
            manifest["leaderCandidate"] if role == "leader" else manifest["baseline"].get(role))
        roles.append({"role": role, "companyRole": spec["role"], "source": directory.as_posix(),
                      "displayName": spec["displayName"], "starters": spec["starters"],
                      "description": role_description(document, original),
                      "directSkills": spec["skills"], "referencedSkills": skill_references(original, company_skills),
                      "environmentKeys": sorted(set(re.findall(r"\b[A-Z][A-Z0-9]+(?:_[A-Z0-9]+){1,}\b", original))),
                      "sha256": source_sha, **delta(source_sha, current, known),
                      "skills": needed, "enterpriseAdditions": enhancements, "optionalSkills": optional,
                      "missingBindings": sorted(set(needed + enhancements) - set((current or {}).get("skills", []))),
                      "modelBinding": "preserve" if current and current["bound"] else "manual",
                      "membership": membership, "publicFallbackInstructions": fallback})
        overlay_delta(roles[-1], role_instructions(source_file, role, manifest), current, known)
    skills = []
    for name in wanted_skills:
        if name in company_skills:
            source = company_skills[name]
            source_sha = content_digest(repo, tracked, source)
            origin = "company-local"
            supporting, skipped = supporting_files(repo, tracked, source)
            document = asset(repo, tracked, source / "SKILL.md").read_text(encoding="utf-8")
            assets = {"requiredDependencies": skill_dependencies(document),
                      "referencedSkills": skill_references(document, company_skills),
                      "supportingFiles": list(supporting), "excludedFiles": skipped}
        else:
            source = Path("package/enterprise" if name == "multica-enterprise" else "package/skills/" + name)
            source_sha = digest({"SKILL.md": hashlib.sha256((ROOT / source / "SKILL.md").read_bytes()).hexdigest()})
            origin = "enterprise"
            assets = {}
        skills.append({"skill": name, "origin": origin, "source": source.as_posix(), "sha256": source_sha,
                       **assets, **delta(source_sha, installed_skills.get(name), known)})
    squad_delta = None
    if sources:
        squad_file = asset(repo, tracked, Path(sources["squad"]))
        squad_sha = instruction_digest(squad_file)
        squad_delta = {"source": sources["squad"], "sha256": squad_sha, "displayName": squad_name,
                       **delta(squad_sha, squad, known)}
        overlay_delta(squad_delta, merged_instructions(squad_file, "squad", manifest), squad, known)
    entrypoints = {key: asset(repo, tracked, Path(value)).relative_to(repo).as_posix()
                   for key, value in policy["entrypoints"].items()}
    plan = {"dryRun": True, "companyRevision": head, "language": language, "starter": starter,
            "starterConfig": sources["config"] if sources else None, "starterSources": sources, "starterCatalog": starters,
            "entrypoints": entrypoints,
            "roles": roles, "skills": skills,
            "squad": squad_delta,
            "contractConflicts": contract_conflicts(repo, roles, company_skills, squad_delta),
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
        "squads": candidates(squads, lambda _: True) if plan["squad"] else []}


def write_instructions(repo, plan, target, output):
    import os

    repo, output = Path(repo).resolve(), Path(output).expanduser().absolute()
    output = output.parent.resolve() / output.name
    spec = plan["squad"] if target == "squad" else next((item for item in plan["roles"] if item["role"] == target), None)
    require(spec is not None
            and not output.is_relative_to(repo) and not output.is_relative_to(ROOT),
            "invalid_output", "请为计划中的角色或 Squad 指定仓外的全新私有文件")
    # 私有产物须置于仓库之外，防止其他相邻 Git 工作树被意外污染。
    for parent in [output.parent, *output.parent.parents]:
        require(not (parent / ".git").exists(), "invalid_output", "私有指令不得写入 Git 工作树")
    require(output.parent.is_dir() and output.parent.stat().st_uid == os.getuid()
            and output.parent.stat().st_mode & 0o077 == 0,
            "invalid_output", "私有指令目录需属于当前用户，权限为 0700")
    source = repo / spec["source"]
    manifest = json_file(MANIFEST)
    instructions = (merged_instructions(source, target, manifest) if target == "squad" else
                    role_instructions(source, target, manifest))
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
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--starter", default="software-development")
    scope.add_argument("--resource-pool", action="store_true")
    parser.add_argument("--language", choices=LANGUAGES, default="zh_CN")
    parser.add_argument("--role", action="append", default=[])
    parser.add_argument("--inventory", type=Path)
    parser.add_argument("--platform-config", type=Path, help="读取现有配置指定项目中的平台候选")
    parser.add_argument("--instructions-target")
    parser.add_argument("--write-instructions", type=Path)
    args = parser.parse_args()
    try:
        inventory = json_file(args.inventory) if args.inventory else None
        require(not args.inventory or isinstance(inventory, dict), "invalid_inventory", "库存文件必须是 JSON 对象")
        require(bool(args.instructions_target) == bool(args.write_instructions),
                "invalid_config", "指令目标和私有输出路径须同时指定")
        starter = None if args.resource_pool else args.starter
        result = preview(args.company_repo, starter, args.language, args.role, inventory, args.company_revision)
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
