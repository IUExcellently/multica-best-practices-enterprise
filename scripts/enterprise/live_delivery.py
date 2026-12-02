"""真实研发交付的结构化约束。成品文档放在受保护账本及父 Issue。"""
from .contract import digest, require

PLAN_FIELDS = ("understanding", "scope", "nonGoals", "risks", "functionalDesign", "interaction",
               "technicalDesign", "components", "impact", "compatibility", "tasks", "verification")
DOCUMENT_FIELDS = {
    "background": "需求背景与实现目标", "functionality": "最终功能", "design": "最终功能设计",
    "interaction": "实际交互流程", "implementation": "技术实现", "components": "模块与组件",
    "interfaces": "数据与接口", "impact": "实际变更与影响范围", "usage": "使用说明",
    "traceability": "原始需求对应关系", "limitations": "已知限制", "conclusion": "交付结论",
}


def sections(value, fields, label):
    require(isinstance(value, dict) and set(value) == set(fields)
            and all(isinstance(text, str) and 0 < len(text.strip()) <= 1200 for text in value.values()),
            "schema_invalid", label)
    return {key: value[key].strip() for key in fields}


def lifecycle_plan(result):
    return sections(result.get("design"), PLAN_FIELDS, "缺需求理解、功能或技术设计、拆解或验证方案")


def observations(value, check_ids):
    require(isinstance(value, dict) and set(value) == set(check_ids), "evidence_denied", "验证明细不完整")
    for entry in value.values():
        require(isinstance(entry, dict) and set(entry) == {"method", "observed", "status"}
                and entry["status"] in {"passed", "failed", "not_run"}
                and all(isinstance(entry[k], str) and 0 < len(entry[k].strip()) <= 750
                        for k in ("method", "observed")), "evidence_denied", "验证明细必须记录方法、观察及状态")
    return value


def document(result, sha, evidence_digest):
    require(result.get("outcome") == "passed" and result.get("candidateSha") == sha
            and result.get("evidenceDigest") == evidence_digest,
            "stale_evidence", "成品文档必须引用当前候选与验证证据")
    return sections(result.get("document"), DOCUMENT_FIELDS, "成品文档缺必需章节")


def markdown(package):
    bundle = package["deliveryDocument"]
    lines = ["# 成品交付", "", "代码及交付 SHA：`" + package["candidateSha"] + "`",
             "", "需求引用：父 Issue " + package["issue"], ""]
    for key, label in DOCUMENT_FIELDS.items():
        lines.extend(["## " + label, "", bundle["sections"][key], ""])
    lines.extend(["## 测试与回归", ""])
    for key, row in package["verification"].items():
        lines.extend([f"- {key} [{row['status']}] {row['method']}。{row['observed']}"])
    lines.extend(["", "成品文档摘要：`" + digest(bundle) + "`", ""])
    return "\n".join(lines)


def verify_execution(config, package, repo, sha):
    """调用操作员固定的独立判卷入口，候选内容绝不作为命令。"""
    import hashlib
    import json
    import os
    from pathlib import Path
    import subprocess

    from .contract import EnterpriseError

    spec = config["trustedVerifier"]
    script = Path(spec["path"])
    project = Path(config.get("repositoryRoot", config["repo"]))
    require(script.is_file() and script.resolve() == script and not script.is_relative_to(project)
            and not script.is_relative_to(repo) and script.stat().st_size <= 1_000_000
            and not script.stat().st_mode & 0o022 and script.stat().st_uid == os.getuid()
            and hashlib.sha256(script.read_bytes()).hexdigest() == spec["sha256"],
            "evidence_denied", "独立验证入口缺失或摘要、所有者及位置不符")
    binding = {"project": config["project"], "package": package["id"], "revision": package["revision"],
               "attempt": package["attempt"], "sha": sha, "verificationIds": config["verificationIds"]}
    request = {**binding, "repository": str(repo)}
    try:
        outcome = subprocess.run([str(script)], input=json.dumps(request), capture_output=True, text=True,
                                 cwd=str(script.parent), env={"PATH": os.defpath, "LANG": "C"},
                                 timeout=spec.get("timeoutSeconds", 90), check=False)
        require(outcome.returncode == 0 and len(outcome.stdout) <= 18000, "evidence_denied", "独立验证入口执行失败")
        result = json.loads(outcome.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        raise EnterpriseError("evidence_denied", "独立验证入口未返回有效回证") from error
    require(isinstance(result, dict) and result.get("binding") == binding,
            "stale_evidence", "独立验证未匹配项目、工作包、尝试或候选版本")
    return observations(result.get("verification"), binding["verificationIds"])
