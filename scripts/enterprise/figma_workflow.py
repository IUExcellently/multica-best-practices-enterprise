"""Figma 任务识别、设计交接与视觉证据门禁。"""
import re
from urllib.parse import parse_qs, urlencode, urlsplit, urlunsplit

from .contract import digest, require

OFFICIAL_MCP = "https://mcp.figma.com/mcp"
SKILL = "figma-ui-restore"
INSPECTION_SKILL = "figma-ui-inspection"
READ_TOOLS = {"get_design_context", "get_screenshot"}
KEY = re.compile(r"[A-Za-z0-9]{6,128}")
NODE = re.compile(r"[0-9]{1,20}[:-][0-9]{1,20}")
SHA = re.compile(r"(?:[a-f0-9]{40}|[a-f0-9]{64})")
DIGEST = re.compile(r"[a-f0-9]{64}")
LINK = re.compile(r"(?:https://|(?<![\w./@:-])(?:www\.)?figma\.com/(?:design|file|proto)/)"
                  r"[^\s<>\x60\"，。；）】、]+", re.I)
FILE_FIELD = re.compile(r"(?<![a-z0-9_])file[ _-]?key\s*[:：=]?\s*([a-z0-9]{6,128})(?![a-z0-9_])", re.I)
NODE_FIELD = re.compile(r"(?<![a-z0-9_])node[ _-]?id\s*[:：=]?\s*([0-9]{1,20}[:-][0-9]{1,20})(?![a-z0-9_:])", re.I)
DESIGN_INTENT = re.compile(
    r"视觉(?:验收|回归|走查|对比)|UI\s*(?:还原|走查|验收|对比|实现)|高保真|像素级|"
    r"1\s*[:：]\s*1.{0,6}(?:UI|还原)|(?:页面|界面).{0,12}(?:还原|对齐)|"
    r"(?:根据|基于|按(?:照)?).{0,30}(?:设计稿|Figma).{0,40}(?:开发|实现|还原|修改|调整|走查|验收|一致)|"
    r"(?:设计稿|Figma).{0,20}(?:还原|实现|开发|走查)|"
    r"implement.{0,20}(?:ui|design|page)|visual\s+(?:review|regression)", re.I)
DESIGN_INPUT = re.compile(r"\s*(?:(?:https://)?(?:www\.)?figma\.com/|figma\s*url|file[ _-]?key|node[ _-]?id)", re.I)
SOURCE_KINDS = {"issue", "title", "requirement", "prd", "parent", "attachment", "design", "comment", "project"}
DIRECT_SOURCES = {"issue", "title", "requirement", "parent", "comment"}
VISUAL_SCOPES = {"layout", "typography", "color", "spacing", "shape", "assets", "responsive", "states"}
BINDING = ("workspace", "project", "agent", "runtime", "runtimeId", "daemonId", "environment", "runId")
ROLE_INSTRUCTIONS = {
    "leader": "明确 Figma 实施意图后，从原始需求、PRD、父任务、已读附件、补充评论和获准项目资料定位设计。"
    "按页面、Frame、依赖和写入冲突组织高保真前端子任务。核对实际开发 Run 的 Skill、官方读取、候选和浏览器证据后，"
    "复用原生完成唤醒，按父任务、候选 SHA、节点和阶段对账后派发独立专项走查。"
    "默认先报告并等待修复确认；已获授权的局部问题可自动返工，共享样式、设计冲突或超范围须单独确认。最多两轮。",
    "frontend-developer": "设计驱动任务先回读 Leader 的设计交接，自动发现并加载 figma-ui-restore。按原 Skill "
    "执行平台路由、开发前核对、实现和实际截图。仅使用官方 Figma MCP 与 OAuth 读取。依赖受阻时保留原任务等待恢复，"
    "完整实施任务的已有授权作为开发范围确认。原生终局回证关联实际 Run、Skill 轨迹、节点源数据和设计截图、"
    "设计基准、路由与启动方式、变更路径、SHA、视口、自测、截图、差异和待确认项。按授权范围返工。",
    "tester": "已核验实际开发交接和候选的专项走查，或用户明确指定已有候选的独立走查，自动加载 figma-ui-inspection。"
    "独立打开同版页面，按获准基准逐项检查实际 Computed Style、布局、状态、截图与功能，保持业务代码只读。"
    "返工后核对新 SHA、原设计基准及浏览器条件，复查旧问题、新差异与受影响功能。",
    "reviewer": "有 Figma 交接时，按最终 SHA 独立检查代码、规范、组件和共享样式影响，核对专项走查报告、实际 CSS、"
    "设计基准、截图、授权修复、视觉与功能回归和成品文档。旧 SHA 或未核实证据不得放行。"
    "Native Reviewer 只回证和收尾本子任务，由 Leader 推进下一阶段。"
    "无论是否立刻看到 Leader Run，均不得登记父任务唤醒或另发触发评论。"
    "事实、数值、功能、测试、结论、实现与证据归属变更须独立增量复核最终 SHA、文档原文 SHA-256 和同版 QA 证据摘要。",
}


def role_instruction(role):
    return ROLE_INSTRUCTIONS.get("reviewer" if role in {"frontend-reviewer", "test-reviewer"} else role, "")


def design_link(value):
    if re.match(r"^(?:www\.)?figma\.com/", value, re.I):
        value = "https://" + value
    try:
        parsed = urlsplit(value.rstrip(").,;，。；）]"))
    except ValueError:
        return None
    if parsed.scheme.lower() != "https" or parsed.netloc.lower() not in {"figma.com", "www.figma.com"}:
        return None
    parts = parsed.path.strip("/").split("/")
    if len(parts) < 2 or parts[0] not in {"design", "file", "proto"} or not KEY.fullmatch(parts[1]):
        return None
    key = parts[1]
    if len(parts) > 3 and parts[2] == "branch" and KEY.fullmatch(parts[3]):
        key = parts[3]
    nodes = [value for key, values in parse_qs(parsed.query).items()
             if re.fullmatch(r"node[-_]?id", key, re.I) for value in values]
    node = nodes[0].replace("-", ":") if len(nodes) == 1 and NODE.fullmatch(nodes[0]) else None
    # 保留原路径和目标节点，省略会话及跟踪参数。
    url = urlunsplit(("https", parsed.netloc.lower(), parsed.path, urlencode({"node-id": node}) if node else "", ""))
    return key, node, url


def design_task(sources, frontend=False):
    require(isinstance(sources, list) and len(sources) <= 64, "invalid_input", "设计资料列表超限或无效")
    resources, pending = {}, []
    has_intent = names_figma = direct_coordinates = False
    for item in sources:
        require(isinstance(item, dict) and item.get("kind") in SOURCE_KINDS,
                "invalid_input", "设计资料来源无效")
        if item.get("readable") is False:
            continue
        require(isinstance(item.get("text"), str), "invalid_input", "设计资料须来自实际读取的文本")
        require("viewports" not in item or isinstance(item["viewports"], list)
                and all(isinstance(view, str) and view.strip() for view in item["viewports"]),
                "invalid_input", "视口应为已确认的尺寸列表")
        require(all(item.get(field) is None or isinstance(item[field], str) for field in ("page", "route", "frame")),
                "invalid_input", "页面、路由与 Frame 应为已核对的文本")
        text = item["text"]
        has_intent |= item["kind"] != "project" and bool(DESIGN_INTENT.search(text))
        names_figma |= "figma" in text.casefold()
        links = [result for value in LINK.findall(text) if (result := design_link(value))]
        keys = {match for match in FILE_FIELD.findall(text)} | {link[0] for link in links}
        nodes = {match.replace("-", ":") for match in NODE_FIELD.findall(text)}
        if item["kind"] in DIRECT_SOURCES and (links or nodes or keys) and DESIGN_INPUT.match(text):
            direct_coordinates = True
        context = {k: item[k] for k in ("kind", "reference", "frame", "page", "route", "viewports", "interaction",
                                      "acceptance", "functionality", "constraints", "designSize")
                   if k in item}
        targets = [(key, node, url) for key, node, url in links if node]
        if len(keys) == 1:
            key = next(iter(keys))
            source_url = next((url for k, _, url in links if k == key), None)
            targets.extend((key, node, source_url) for node in sorted(nodes))
        if not targets and (links or nodes or keys) or nodes - {row[1] for row in targets}:
            pending.append({"fileKeys": sorted(keys), "nodeIds": sorted(nodes - {row[1] for row in targets}),
                            "context": context, "url": links[0][2] if len(links) == 1 else None})
        for key, node, url in targets:
            resource = resources.setdefault((key, node), {"fileKey": key, "nodeId": node, "url": url, "contexts": []})
            if not resource["url"] and url:
                resource["url"] = url
            if context not in resource["contexts"]:
                resource["contexts"].append(context)
    # 具体节点与前端任务的组合，或者明确视觉意图与任何设计坐标，才进入 Figma 路径。
    if not (frontend and direct_coordinates or has_intent and (resources or pending or names_figma)):
        return {"state": "not-requested"}
    known_keys = {key for key, _ in resources} | {key for row in pending for key in row["fileKeys"]}
    if len(known_keys) == 1:
        key = next(iter(known_keys))
        hints = [row for row in pending if row["fileKeys"] == [key]]
        url = next((row["url"] for row in hints if row["url"]), None)
        for row in pending:
            for node in row["nodeIds"]:
                target = resources.setdefault((key, node), {"fileKey": key, "nodeId": node, "url": url, "contexts": []})
                for context in [r["context"] for r in hints] + [row["context"]]:
                    if context not in target["contexts"]:
                        target["contexts"].append(context)
        unresolved = [] if resources else pending
    else:
        unresolved = [row for row in pending if row["nodeIds"] or not
                      any(resource["fileKey"] in row["fileKeys"] for resource in resources.values())]
    for (key, node), resource in resources.items():
        url = resource["url"] or f"https://www.figma.com/design/{key}"
        parsed = urlsplit(url)
        resource["url"] = urlunsplit(parsed._replace(query=urlencode({"node-id": node})))
    payload = {"resources": list(resources.values()), "unresolved": unresolved}
    return {"state": "selected" if resources and not unresolved else "needs-design-reference", "skill": SKILL,
            **payload, "designDigest": digest(payload)}


def run_capability(binding, evidence, design=None):
    """能力由实际 Run 的分项回证证明，安装和连接各自记录。"""
    flags = ("installed", "configured", "authenticated", "connected", "toolsVisible", "loaded", "triggered",
             "targetRead", "browserReady")
    report = dict.fromkeys(flags, False)
    if not (isinstance(binding, dict) and set(binding) == set(BINDING)
            and all(isinstance(v, str) and v.strip() for v in binding.values())
            and isinstance(evidence, dict) and evidence.get("binding") == binding
            and evidence.get("authority") == "multica-run" and evidence.get("runtimeVersion")
            and evidence.get("runEvidenceRef")):
        return {"state": "run-unverified", **report}
    skill = evidence.get("skill", {})
    installed = (isinstance(skill, dict) and skill.get("name") == SKILL
                 and isinstance(skill.get("revision"), str) and bool(skill["revision"]) and skill.get("installed") is True)
    configured = evidence.get("server") == OFFICIAL_MCP and evidence.get("authMethod") == "oauth"
    authenticated = configured and evidence.get("oauth") == "authenticated"
    connected = authenticated and evidence.get("connected") is True
    tools = evidence.get("tools")
    visible = connected and isinstance(tools, list) and all(isinstance(name, str) for name in tools) and READ_TOOLS.issubset(tools)
    loaded = installed and skill.get("loaded") is True
    reads = evidence.get("reads")
    reads = reads if isinstance(reads, list) else []
    targets = {(item["fileKey"], item["nodeId"]) for item in (design or {}).get("resources", [])}
    verified = {(item.get("fileKey"), item.get("nodeId")) for item in reads
                if isinstance(item, dict) and item.get("contextRef") and item.get("screenshotRef")}
    report.update(installed=installed, configured=configured, authenticated=authenticated, connected=connected,
                  toolsVisible=visible, loaded=loaded, triggered=loaded and skill.get("triggered") is True,
                  targetRead=visible and bool(targets) and targets <= verified,
                  browserReady=bool(evidence.get("browserEvidenceRef")))
    if not configured:
        state = "official-mcp-unverified"
    elif not authenticated:
        state = "oauth-expired" if evidence.get("oauth") == "expired" else "oauth-pending"
    else:
        state = "verification-pending"
        if all(report[key] for key in flags if key != "targetRead" or design):
            state = "ready" if design else "node-verification-pending"
    return {"state": state, **report}


def visual_evidence(design, proof, candidate, actor):
    """统一校验独立走查与回归的可复核证据。"""
    if not (isinstance(proof, dict) and proof.get("actorId") == actor
            and proof.get("designDigest") == design["designDigest"] and proof.get("candidateSha") == candidate
            and isinstance(candidate, str) and SHA.fullmatch(candidate)
            and proof.get("baselineSource") in {"official-mcp", "authorized-baseline"}
            and proof.get("baselineRef") and isinstance(proof.get("baselineDigest"), str)
            and DIGEST.fullmatch(proof["baselineDigest"]) and proof.get("environmentRef")
            and proof.get("functionalEvidenceRef")
            and isinstance(proof.get("captures"), list) and isinstance(proof.get("differences"), list)):
        return False
    required = set()
    for resource in design["resources"]:
        views = {view for item in resource["contexts"] for view in item.get("viewports", [])}
        required.update((resource["fileKey"], resource["nodeId"], view) for view in views or {None})
    covered = set()
    for entry in proof["captures"]:
        if not (isinstance(entry, dict) and entry.get("screenshotRef") and isinstance(entry.get("viewport"), str)
                and entry["viewport"] and entry.get("page") and isinstance(entry.get("checks"), list)
                and VISUAL_SCOPES <= set(entry["checks"])):
            return False
        pair = (entry.get("fileKey"), entry.get("nodeId"))
        covered.update({(*pair, entry["viewport"]), (*pair, None)})
    if not required <= covered:
        return False
    return all(isinstance(row, dict) and row.get("ref") and row.get("status") in {"open", "fixed", "accepted"}
               and (row["status"] != "accepted" or row.get("approvalRef"))
               for row in proof["differences"])


def pending_visual_defects(proof):
    return any(row["status"] == "open" for row in proof["differences"])


def delivery_visual(design, proof, candidate, actor, *, require_inspection=False):
    require(visual_evidence(design, proof, candidate, actor) and not pending_visual_defects(proof),
            "evidence_denied", "视觉交付证据缺失、过期或仍有待处理差异")
    lines = ["## 设计基准与视觉回归", "", f"- 候选 SHA `{candidate}`",
             f"- 设计基准 `{proof['baselineRef']}`，版本摘要 `{proof['baselineDigest']}`",
             f"- 功能与回归证据 {proof['functionalEvidenceRef']}", ""]
    for row in proof["captures"]:
        lines.append(f"- {row['page']} · `{row['fileKey']}/{row['nodeId']}` · {row['viewport']} · {row['screenshotRef']}")
    for row in proof["differences"]:
        lines.append(f"- 差异 {row['ref']} · {row['status']}")
    if require_inspection or "inspection" in proof:
        from .figma_inspection import inspection_evidence, inspection_incomplete

        require(inspection_evidence(design, proof) and not inspection_incomplete(proof),
                "evidence_denied", "专项走查缺少实际 CSS、覆盖统计或存在未核实项")
        report = proof["inspection"]
        lines.extend(["", "### 专项 UI 走查", "", f"- 独立走查报告 {report['reportRef']}"])
        counts = {key: sum(row["counts"][key] for row in proof["captures"])
                  for key in ("elements", "checked", "passed", "different", "unverified", "unchecked")}
        lines.append(f"- 检查元素实例 {counts['elements']}，已核对属性 {counts['checked']}，"
                     f"通过 {counts['passed']}，差异 {counts['different']}，"
                     f"待核实 {counts['unverified']}，未检查 {counts['unchecked']}")
        severities = "、".join(f"{level} {sum(row['severity'] == level for row in proof['differences'])}"
                              for level in ("P0", "P1", "P2", "P3"))
        lines.append(f"- 本次报告问题等级分布 {severities}")
        for capture in proof["captures"]:
            lines.append(f"- 页面 {capture['page']} · 节点 \`{capture['nodeId']}\` · "
                         f"Computed Style {capture['computedStyleRef']} · 元素清单 {capture['elementInventoryRef']}")
        if regression := report.get("regression"):
            lines.append(f"- 视觉回归 {regression['visualRef']} · 功能回归 {regression['functionalRef']}")
    return "\n".join(lines)
