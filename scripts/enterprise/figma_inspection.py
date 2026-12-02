"""专项 UI 走查的交接、浏览器证据和修复授权判定。"""
from .figma_workflow import DIGEST, INSPECTION_SKILL, SHA, run_capability

FINDING_FIELDS = {"ref", "severity", "page", "area", "element", "nodeId", "sourceLocation", "selector",
                  "property", "designValue", "declaredValue", "computedValue", "description", "cause",
                  "impact", "fixSuggestion", "designEvidenceRef", "browserEvidenceRef"}
ENVIRONMENT_FIELDS = {"browser", "dpr", "zoom", "font", "fontStatus", "data", "theme",
                      "interaction", "scroll", "timing", "dynamic"}
IMPACTS = {"local", "shared-component", "global-style", "theme", "design-conflict", "business-scope",
           "outside-authorization"}
SEVERITIES = {"P0", "P1", "P2", "P3"}


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def references(row, fields):
    return isinstance(row, dict) and all(nonempty(row.get(key)) for key in fields)


def list_of_strings(value):
    return isinstance(value, list) and all(nonempty(item) for item in value)


def target_viewports(design):
    return {(item["fileKey"], item["nodeId"], context.get("route") or context.get("page"),
             viewport)
            for item in design["resources"]
            for context in item["contexts"] or [{}]
            for viewport in context.get("viewports", []) or [None]}


def covers_targets(design, captures):
    if not isinstance(captures, list) or not captures:
        return False
    if not all(references(row, ("fileKey", "nodeId", "page", "viewport", "screenshotRef"))
               and (row.get("route") is None or nonempty(row["route"])) for row in captures):
        return False
    actual = {(r["fileKey"], r["nodeId"], page, viewport) for r in captures
              for page in (r["page"], r.get("route"), None) for viewport in (r["viewport"], None)}
    return target_viewports(design) <= actual


def development_evidence(design, proof, candidate, actor, run_id):
    if not references(proof, ("actorId", "candidateSha", "baselineDigest", "skillUseRef", "baselineRef",
                              "launchRef", "runtimePageRef", "functionalEvidenceRef", "changeRef")):
        return False
    if (proof["actorId"] != actor or proof["candidateSha"] != candidate or not SHA.fullmatch(candidate)
            or proof.get("designDigest") != design["designDigest"] or not DIGEST.fullmatch(proof["baselineDigest"])
            or not all(list_of_strings(proof.get(k)) for k in ("changedPaths", "knownDifferences", "pending"))
            or not proof["changedPaths"] or not covers_targets(design, proof.get("captures"))):
        return False
    binding = proof.get("binding")
    return (nonempty(run_id) and isinstance(binding, dict) and binding.get("agent") == actor
            and binding.get("runId") == run_id
            and run_capability(binding, proof.get("figmaEvidence"), design)["state"] == "ready")


def inspection_evidence(design, proof):
    """基础 SHA、身份和截图来源先由现有视觉证据门禁核对。"""
    report = proof.get("inspection")
    if (not references(report, ("reportRef", "skillUseRef", "inspectedAt"))
            or report.get("skill") != INSPECTION_SKILL
            or not references(report.get("environment"), ENVIRONMENT_FIELDS)):
        return False
    captures = proof["captures"]
    if not covers_targets(design, captures):
        return False
    counts = ("elements", "checked", "passed", "different", "unverified", "unchecked")
    for capture in captures:
        tally = capture.get("counts")
        if (not references(capture, ("computedStyleRef", "elementInventoryRef"))
                or not isinstance(tally, dict) or set(tally) != set(counts)
                or any(type(tally[key]) is not int or tally[key] < 0 for key in counts)
                or tally["elements"] < 1 or tally["checked"] < tally["elements"]
                or tally["checked"] != tally["passed"] + tally["different"]):
            return False
    differences = proof["differences"]
    refs = set()
    for finding in differences:
        if (not references(finding, FINDING_FIELDS)
                or finding["ref"] in refs or finding["severity"] not in SEVERITIES
                or not nonempty(finding.get("impactScope")) or finding["impactScope"] not in IMPACTS
                or type(finding.get("requiresConfirmation")) is not bool):
            return False
        refs.add(finding["ref"])
    regression = report.get("regression")
    return ((regression is None or (references(regression, ("visualRef", "functionalRef"))
                                   and list_of_strings(regression.get("checkedFindingRefs"))))
            and sum(r["counts"]["different"] for r in captures) == sum(row["status"] != "fixed" for row in differences)
            and list_of_strings(report.get("pending"))
            and bool(report["pending"]) == any(r["counts"]["unverified"] for r in captures))


def inspection_incomplete(proof):
    return any(row["counts"][key] for row in proof["captures"] for key in ("unverified", "unchecked"))


def regression_evidence(proof, previous, candidate):
    if not references(previous, ("candidateSha", "baselineDigest", "environmentRef")):
        return False
    if (candidate == previous["candidateSha"] or proof["baselineDigest"] != previous["baselineDigest"]
            or proof["environmentRef"] != previous["environmentRef"]):
        return False
    regression = proof["inspection"].get("regression")
    if not references(regression, ("visualRef", "functionalRef")):
        return False
    findings, retested = previous.get("openFindingRefs"), regression.get("checkedFindingRefs")
    return list_of_strings(findings) and list_of_strings(retested) and set(findings) <= set(retested)


def repair_findings(proof, approval, candidate, design_digest):
    """每一条返工候选都要被同一候选版本的授权覆盖。"""
    findings = [row for row in proof["differences"] if row["status"] == "open"]
    if (not references(approval, ("authorizationRef",)) or approval.get("candidateSha") != candidate
            or approval.get("designDigest") != design_digest or approval.get("mode") not in ("auto", "confirmed")):
        return [], [row["ref"] for row in findings]
    selected, pending = [], []
    allowed = approval.get("findingRefs")
    if not list_of_strings(allowed) and not (allowed is None and approval["mode"] == "auto"):
        return [], [row["ref"] for row in findings]
    for row in findings:
        eligible = allowed is None or row["ref"] in allowed
        local = row["impactScope"] == "local" and row["requiresConfirmation"] is False
        if eligible and (local or approval["mode"] == "confirmed"):
            selected.append(row["ref"])
        else:
            pending.append(row["ref"])
    return selected, pending
