"""离线构建可复现 CLI 候选包与独立 Multica Skill ZIP。"""
import argparse
import hashlib
import json
import re
import subprocess
import zipfile
from pathlib import Path

from .contract import ROOT, require
from .feishu.supporting import NAME as FEISHU_SKILL, SOURCES as FEISHU_SOURCES, runtime_files

INDEX = "BUILD-INTEGRITY.json"
DOCS = {"README.md", "CHANGELOG.md", "docs/v1-mvp.md", "docs/v1.5-pilot.md", "docs/native-workflow.md",
        "docs/install-lifecycle.md", "docs/fusion-decision-matrix.md", "docs/figma-workflow.md",
        "docs/runtime-compatibility.md", "docs/feishu-integration.md", "docs/feishu-security.md"}
SETUP_DOCS = {"README.md", "agent-binding.example.json", "runtime-binding-guide.md",
              "squad-setup-guide.md", "standard-pilot-setup.md", "professional-skills.md", "notification-assistant.md"}
LICENSED_SKILLS = ("multica-review-backend", "multica-technical-design", "multica-frontend-impl",
                   "multica-backend-impl", "multica-test-t1-design")
PROFESSIONAL_SKILLS = ("enterprise-native-dispatch", "enterprise-delivery-evidence", "figma-ui-inspection",
                       "enterprise-feishu-notify", "enterprise-human-confirmation", *LICENSED_SKILLS)
SOURCE_EXTENSIONS = {".py", ".json", ".md", ".sh", ".html", ".js", ".mjs", ".css"}
INITIALIZER_MODULES = (
    "__init__", "assembly_apply", "assembly_inventory", "assembly_lifecycle", "company_assembly", "contract",
    "coordination", "figma_inspection", "figma_runtime", "figma_workflow", "initializer", "live_policy", "live_project",
    "live_runtime", "native", "pilot",
    "platform", "providers", "runtimes", "storage", "transport",
)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def tracked_base():
    result = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"],
                            capture_output=True, text=True, check=False, timeout=3)
    candidate = result.stdout.strip()
    if result.returncode == 0 and re.fullmatch(r"[a-f0-9]{40,64}", candidate):
        return candidate
    file = ROOT / INDEX
    return json.loads(file.read_text()).get("baseGitSha", "unknown") if file.is_file() else "unknown"


def source_files():
    files = {name for name in DOCS if (ROOT / name).is_file()}
    files.update(f"package/skills/{skill}/LICENSE" for skill in LICENSED_SKILLS)
    setup = ROOT / "docs" / "agent-setup"
    assembly = json.loads((setup / "professional-assembly.json").read_text())
    setup_names = SETUP_DOCS | {"professional-assembly.json", assembly["leaderCandidate"], assembly["squad"]}
    setup_names.update(assembly["baseline"].values())
    setup_names.update(role["instructions"] for role in assembly["roles"].values())
    files.update("docs/agent-setup/" + name for name in setup_names)
    files.update({"config/project.example.json", "config/live.example.json", "config/live-approval.example.json",
                  "config/feishu.example.json", "config/feishu.example.env"})
    files.update(FEISHU_SOURCES.values())
    for name in ("scripts", "schemas", "package", "templates", "tests"):
        for file in (ROOT / name).rglob("*"):
            if not (file.is_file() and not file.is_symlink() and file.suffix in SOURCE_EXTENSIONS):
                continue
            relative = file.relative_to(ROOT)
            if relative.parts[:2] == ("package", "skills"):
                require(relative.parts[2] in PROFESSIONAL_SKILLS,
                        "invalid_source", "候选包发现未经来源登记的 Skill")
            require(not any(p.startswith(".") and p != ".agents" for p in relative.parts),
                    "invalid_source", "候选包发现未批准的隐藏目录")
            require(not any(p.endswith((".local.json", ".private.json")) for p in relative.parts),
                    "invalid_source", "候选包不得包含私有配置")
            files.add(relative.as_posix())
    members = {}
    for name in sorted(files):
        path = ROOT / name
        require(path.is_file() and path.resolve() == path, "invalid_source", "候选包源文件缺失或为符号链接")
        members[name] = path.read_bytes()
    return members


def initializer_members():
    all_sources = source_files()
    includes = {"README.md", "CHANGELOG.md", "docs/install-lifecycle.md", "docs/figma-workflow.md", "package/enterprise/install.sh",
                "package/enterprise/SKILL.md", "package/enterprise/sources.json", "package/initializer/manifest.json",
                "docs/agent-setup/professional-assembly.json", "docs/agent-setup/professional-leader.md",
                "docs/agent-setup/professional-squad.md", "package/skills/enterprise-native-dispatch/SKILL.md",
                "package/skills/enterprise-delivery-evidence/SKILL.md", "package/skills/figma-ui-inspection/SKILL.md"}
    includes.update({"docs/native-workflow.md", "docs/runtime-compatibility.md"})
    includes.update({"docs/feishu-integration.md", "docs/feishu-security.md", "docs/agent-setup/notification-assistant.md",
                     "scripts/enterprise/feishu/__init__.py", "scripts/enterprise/feishu/provision.py",
                     "scripts/enterprise/feishu/supporting.py", *FEISHU_SOURCES.values()})
    includes.update(f"package/skills/{name}/SKILL.md" for name in ("enterprise-feishu-notify", "enterprise-human-confirmation"))
    includes.update(f"scripts/enterprise/{name}.py" for name in INITIALIZER_MODULES)
    members = {name: all_sources[name] for name in includes}
    members["SKILL.md"] = all_sources["package/initializer/SKILL.md"]
    return members


def build(output, skill=False, professional_skill=None, initializer=False):
    output = Path(output)
    require(output.suffix == ".zip" and output.parent.is_dir(), "invalid_output", "指定新 ZIP 文件")
    require(sum((bool(initializer), bool(skill), professional_skill is not None)) <= 1
            and (professional_skill is None or professional_skill in PROFESSIONAL_SKILLS),
            "invalid_source", "专业 Skill 必须是单个已登记来源")
    if initializer:
        members = initializer_members()
    elif professional_skill:
        source = ROOT / "package" / "skills" / professional_skill / "SKILL.md"
        members = {"SKILL.md": source.read_bytes()}
        if professional_skill in LICENSED_SKILLS:
            # 开源 Skill 独立分发时仍须携带原始版权与许可。
            members["LICENSE"] = (source.parent / "LICENSE").read_bytes()
        if professional_skill == FEISHU_SKILL:
            members.update({name: body.encode("utf-8") for name, body in runtime_files(professional_skill).items()})
    elif skill:
        members = {"SKILL.md": (ROOT / "package/enterprise/SKILL.md").read_bytes()}
    else:
        members = source_files()
    simple_skill_archive = skill or professional_skill is not None
    hashes = {name: sha(body) for name, body in members.items()}
    version = (json.loads(members["package/initializer/manifest.json"])["version"]
               if not simple_skill_archive else "1.5.0-candidate")
    report = {"version": version, "baseGitSha": tracked_base(), "files": hashes,
              "contentSha256": sha(json.dumps(hashes, sort_keys=True).encode()),
              "format": ("multica-initializer-skill" if initializer else
                         "multica-skill-candidate" if simple_skill_archive else "enterprise-cli-bundle")}
    if not simple_skill_archive:
        members[INDEX] = json.dumps(report, sort_keys=True, indent=2).encode()
    with output.open("xb") as target:
        with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for name, body in sorted(members.items()):
                meta = zipfile.ZipInfo(name)
                meta.compress_type = zipfile.ZIP_DEFLATED
                archive.writestr(meta, body)
    if not simple_skill_archive:
        verify(output)
    return {**report, "files": len(members), "archiveSha256": sha(output.read_bytes())}


def verify(path):
    with zipfile.ZipFile(path) as archive:
        members = archive.namelist()
        require(len(members) == len(set(members)), "integrity_failed", "归档存在同名条目")
        report = json.loads(archive.read(INDEX))
        hashes = report["files"]
        require(set(members) == set(hashes) | {INDEX} and
                all(sha(archive.read(name)) == checksum for name, checksum in hashes.items()) and
                report["contentSha256"] == sha(json.dumps(hashes, sort_keys=True).encode()),
                "integrity_failed", "归档内容或列表与完整性清单不一致")
        return {"version": report["version"], "valid": True, "members": len(members)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="离线构建和校验 Enterprise 候选包")
    parser.add_argument("output")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--skill", action="store_true")
    modes.add_argument("--initializer", action="store_true")
    modes.add_argument("--verify", action="store_true")
    modes.add_argument("--professional-skill", choices=PROFESSIONAL_SKILLS)
    args = parser.parse_args()
    result = verify(args.output) if args.verify else build(args.output, args.skill, args.professional_skill, args.initializer)
    print(json.dumps(result, ensure_ascii=False))
