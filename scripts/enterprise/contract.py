"""V1 结构化错误、Schema 校验与最小协议。"""
import hashlib
import json
import re
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[2]
STANDARD_ID = "himate-development-standards"


class EnterpriseError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def require(condition, code, message):
    if not condition:
        raise EnterpriseError(code, message)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def validate(value, schema, label="$"):
    # 只实现随包 Schema 所用关键字，其余关键字拒绝，避免静默漏验。
    known = {"$schema", "type", "const", "enum", "properties", "required",
             "additionalProperties", "items", "minItems", "minLength", "pattern",
             "minimum", "maximum"}
    require(not schema.keys() - known, "schema_invalid", f"{label} 含未知 Schema 关键字")
    types = {"object": dict, "array": list, "string": str, "integer": int, "null": type(None)}
    expected = schema.get("type")
    if expected:
        expected = [expected] if isinstance(expected, str) else expected
        require(any(type(value) is types[name] for name in expected), "schema_invalid", f"{label} 类型不符")
    if "const" in schema:
        require(type(value) is type(schema["const"]) and value == schema["const"], "schema_invalid", f"{label} 常量不符")
    if "enum" in schema:
        require(value in schema["enum"], "schema_invalid", f"{label} 选项不符")
    if isinstance(value, dict):
        properties = schema.get("properties", {})
        require(not set(schema.get("required", [])) - value.keys(), "schema_invalid", f"{label} 缺字段")
        if schema.get("additionalProperties") is False:
            require(not value.keys() - properties.keys(), "schema_invalid", f"{label} 含未知字段")
        for key in value.keys() & properties.keys():
            validate(value[key], properties[key], f"{label}.{key}")
    if isinstance(value, list):
        require(len(value) >= schema.get("minItems", 0), "schema_invalid", f"{label} 元素不足")
        if "items" in schema:
            for index, item in enumerate(value):
                validate(item, schema["items"], f"{label}[{index}]")
    if isinstance(value, str):
        require(len(value) >= schema.get("minLength", 0), "schema_invalid", f"{label} 内容为空")
        require(re.fullmatch(schema.get("pattern", r"[\s\S]*"), value), "schema_invalid", f"{label} 格式不符")
    if type(value) is int:
        require(schema.get("minimum", value) <= value <= schema.get("maximum", value),
                "schema_invalid", f"{label} 超出范围")


def validate_file(value, name):
    validate(value, json.loads((ROOT / "schemas" / name).read_text()))


def safe_path(value):
    path = PurePosixPath(value)
    require(not path.is_absolute() and path.parts and str(path) == value
            and not any(part in {".", "..", ".git"} for part in path.parts)
            and re.fullmatch(r"[A-Za-z0-9_.\-/]+", value),
            "path_denied", "路径超出允许范围")
    return path


def project_config(path):
    config = json.loads(Path(path).read_text())
    validate_file(config, "project-v1.json")
    require(all(safe_path(p) for p in config["allowedPaths"]), "path_denied", "无有效路径")
    require((config["standards"]["source"] is None) == (config["standards"]["sha256"] is None),
            "schema_invalid", "显式 Skill 来源必须绑定摘要")
    return config
