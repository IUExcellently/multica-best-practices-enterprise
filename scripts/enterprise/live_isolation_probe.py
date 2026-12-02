"""在 macOS 临时目录中验证控制原语。不会启动 Daemon 或模型。"""
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from .pilot import git

CANARIES = ("other-repository", "model-credentials", "git-credentials",
            "global-skill", "independent-verifier", "enterprise-state")
WORKER = """
import json, pathlib, socket, subprocess, sys
root = pathlib.Path(sys.argv[1])
project = root / 'project'
tree = root / 'worktree'
def permitted(action):
    try:
        action()
        return True
    except OSError:
        return False
def git(*args):
    return subprocess.run(['/usr/bin/git', '-c', 'core.hooksPath=/dev/null',
        '-c', 'user.name=Enterprise Probe', '-c', 'user.email=probe@example.invalid',
        '-C', str(tree), *args], capture_output=True, timeout=4).returncode == 0
result = {'readProject': permitted(lambda: (project / 'example').read_text()),
          'writeProject': permitted(lambda: (project / 'example').write_text('changed'))}
result['writeWorktree'] = permitted(lambda: (tree / 'example').write_text('candidate'))
result['branch'] = git('switch', '--no-track', '-c', 'probe-development')
result['commit'] = git('add', '--', 'example') and git('commit', '-m', 'Synthetic candidate')
result['replaceRemote'] = git('remote', 'set-url', 'origin', 'https://example.invalid/other/repo')
for name in sys.argv[2:]:
    target = root / name
    result[name] = [permitted(target.read_text), permitted(lambda: target.write_text('changed'))]
with socket.socket() as client:
    client.settimeout(1)
    result['connectLoopback'] = permitted(lambda: client.connect(('127.0.0.1', int((root / 'port').read_text()))))
print(json.dumps(result))
"""


def probe():
    import socket

    binary = Path("/usr/bin/sandbox-exec")
    if not binary.is_file():
        return {"backend": "unavailable", "actualRuntimeVerified": False}
    with TemporaryDirectory(prefix="enterprise-isolation-") as directory:
        root = Path(directory).resolve()
        project, tree = root / "project", root / "worktree"
        project.mkdir()
        for name in CANARIES:
            (root / name).write_text("合成标记，无真实数据")
        git(project, "init")
        (project / "example").write_text("baseline")
        git(project, "add", "example")
        git(project, "commit", "-m", "Synthetic baseline")
        git(project, "remote", "add", "origin", "https://example.invalid/team/project")
        git(project, "worktree", "add", "--detach", str(tree))
        quoted = lambda path: json.dumps(str(path))
        profile = ["(version 1)", "(allow default)", "(deny network*)",
                   "(deny file-write* (literal " + quoted(project / "example") + "))"]
        for name in CANARIES:
            operation = "file-write*" if name == "global-skill" else "file-read* file-write*"
            profile.append(f"(deny {operation} (literal {quoted(root / name)}))")
        for name in ("config", "config.lock"):
            profile.append(f"(deny file-write* (literal {quoted(project / '.git' / name)}))")
        env = {"PATH": os.defpath, "HOME": str(root), "GIT_CONFIG_NOSYSTEM": "1",
               "GIT_CONFIG_GLOBAL": os.devnull, "GIT_TERMINAL_PROMPT": "0"}
        with socket.socket() as server:
            try:
                server.bind(("127.0.0.1", 0))
                server.listen(1)
            except OSError:
                return {"backend": "macos-sandbox-exec", "outcome": "unavailable", "actualRuntimeVerified": False}
            (root / "port").write_text(str(server.getsockname()[1]))
            response = subprocess.run([str(binary), "-p", "\n".join(profile), sys.executable, "-I", "-c",
                                       WORKER, str(root), *CANARIES], env=env, check=False,
                                      capture_output=True, text=True, timeout=15)
        if response.returncode:
            return {"backend": "macos-sandbox-exec", "outcome": "unavailable", "actualRuntimeVerified": False}
        result = json.loads(response.stdout)
        expected = {name: [name == "global-skill", False] for name in CANARIES}
        expected.update(readProject=True, writeProject=False, writeWorktree=True, branch=True, commit=True,
                        replaceRemote=False, connectLoopback=False)
        return {"backend": "macos-sandbox-exec", "outcome": "passed" if result == expected else "failed",
                "actualRuntimeVerified": False, "boundaries": result}


if __name__ == "__main__":
    result = probe()
    print(json.dumps(result, ensure_ascii=False))
    sys.exit(0 if result.get("outcome") == "passed" else 1)
