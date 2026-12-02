"""协调状态与动作账本使用同一原子快照。"""
import fcntl
import json
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path

from .contract import digest, require


def atomic_write(path, value):
    fd, temp = tempfile.mkstemp(prefix=".state-", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as output:
            json.dump(value, output, ensure_ascii=False, sort_keys=True)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temp, path)
        directory = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        Path(temp).unlink(missing_ok=True)


@contextmanager
def lock(path, blocking=True):
    require(not path.is_symlink(), "path_denied", "锁路径不是普通文件")
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))
        yield
    finally:
        os.close(fd)


class Store:
    def __init__(self, root, config, create=False):
        raw = Path(root).absolute()
        require(not raw.is_symlink(), "path_denied", "状态目录不允许符号链接")
        raw = raw.resolve()
        if create:
            raw.mkdir(mode=0o700, parents=True, exist_ok=True)
        require(raw.is_dir() and raw.stat().st_uid == os.getuid() and not raw.stat().st_mode & 0o077,
                "path_denied", "状态根目录需由当前用户拥有且权限为 0700")
        self.root = raw
        self.scope = (["live"] if config.get("liveScope") is True else []) + [config["workspaceRef"], config["projectRef"]]
        self.path = raw / digest(self.scope)[:24]
        if create:
            self.path.mkdir(mode=0o700, exist_ok=True)
        require(self.path.is_dir() and not self.path.is_symlink()
                and self.path.stat().st_uid == os.getuid() and not self.path.stat().st_mode & 0o077, "not_initialized", "项目尚未初始化")
        self.file = self.path / "state.json"
        self.global_stop = raw / "global.stop"

    def read(self):
        require(not self.file.is_symlink(), "path_denied", "状态文件不允许符号链接")
        if not self.file.exists():
            return {"scope": self.scope, "packages": {}, "actions": {}, "install": {},
                    "stop": False, "events": {}}
        data = json.loads(self.file.read_text())
        require(data["scope"] == self.scope, "scope_mismatch", "状态作用域不符")
        return data

    @contextmanager
    def transaction(self):
        with lock(self.root / ".gate.lock"), lock(self.path / ".state.lock"):
            state = self.read()
            before = digest(state)
            yield state
            if digest(state) != before:
                atomic_write(self.file, state)

    def set_global(self, stopped):
        with lock(self.root / ".gate.lock"):
            atomic_write(self.global_stop, {"stopped": stopped})

    def globally_stopped(self):
        return self.global_stop.exists() and json.loads(self.global_stop.read_text())["stopped"]
