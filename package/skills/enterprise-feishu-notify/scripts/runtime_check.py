"""在通知助手 Run 内安装依赖并核验 Runtime。"""
import argparse
import importlib.metadata
import json
import os
import platform
import shutil
import socket
import ssl
import subprocess
import sys
from pathlib import Path
from urllib.request import urlopen

SKILL = Path(__file__).resolve().parents[1]
RUNTIME = Path.home() / ".multica-enterprise-feishu"
VENV = RUNTIME / "venv"


def prepare():
    os.umask(0o077)
    RUNTIME.mkdir(mode=0o700, exist_ok=True)
    env = {"PATH": os.defpath, "HOME": str(Path.home())}
    python = VENV / "bin" / "python"
    if not python.is_file():
        result = subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(VENV)], env=env,
                                capture_output=True, timeout=55)
        if result.returncode:
            return {"status": "venv-unavailable"}
    pip = subprocess.run([str(python), "-m", "pip", "--version"], env=env,
                         capture_output=True, timeout=15)
    if pip.returncode:
        # Linux Runtime 可能未安装 ensurepip，使用 PyPA 的官方引导程序。
        bootstrap = RUNTIME / "get-pip.py"
        try:
            with urlopen("https://bootstrap.pypa.io/get-pip.py", timeout=12) as response:
                source = response.read(6_000_001)
            if not 0 < len(source) <= 6_000_000:
                return {"status": "pip-bootstrap-failed"}
            bootstrap.write_bytes(source)
            pip = subprocess.run([str(python), "-I", str(bootstrap), "--isolated",
                                  "--index-url", "https://pypi.org/simple"], env=env,
                                 capture_output=True, timeout=52)
        finally:
            bootstrap.unlink(missing_ok=True)
        if pip.returncode:
            return {"status": "pip-bootstrap-failed"}
    command = [str(python), "-m", "pip", "--isolated", "install", "--disable-pip-version-check",
               "--index-url", "https://pypi.org/simple", "--retries", "1", "-r", str(SKILL / "requirements.txt")]
    result = subprocess.run(command, env=env, capture_output=True, timeout=100)
    if result.returncode:
        return {"status": "sdk-install-failed"}
    result = subprocess.run([str(python), "-B", str(Path(__file__).resolve()), "check"], env=env,
                            capture_output=True, text=True, timeout=18)
    return json.loads(result.stdout) if result.returncode == 0 else {"status": "sdk-check-failed"}


def check():
    import lark_oapi as sdk

    handler = sdk.EventDispatcherHandler.builder("", "")
    try:
        with socket.create_connection(("open.feishu.cn", 443), timeout=5) as connection:
            with ssl.create_default_context().wrap_socket(connection, server_hostname="open.feishu.cn") as tls:
                tls_ok = bool(tls.version())
    except OSError:
        tls_ok = False
    return {"status": "checked", "os": platform.system(), "python": sys.executable,
            "pythonVersion": platform.python_version(), "sdkVersion": importlib.metadata.version("lark-oapi"),
            "wsClient": callable(sdk.ws.Client), "messageHandler": callable(handler.register_p2_im_message_receive_v1),
            "tls": tls_ok, "workdir": str(Path.cwd()), "skillPath": str(SKILL)}


def main():
    parser = argparse.ArgumentParser(description="飞书 Skill 的 Runtime 核验")
    parser.add_argument("operation", choices=("prepare", "check"))
    args = parser.parse_args()
    try:
        result = prepare() if args.operation == "prepare" else check()
    except (OSError, ValueError, ImportError, subprocess.TimeoutExpired):
        result = {"status": "runtime-check-failed"}
    result["multicaCli"] = shutil.which("multica") is not None
    result.setdefault("basePython", sys.executable)
    result.setdefault("basePythonVersion", platform.python_version())
    result.setdefault("skillPath", str(SKILL))
    print(json.dumps(result, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
