"""Session-scoped temporary storage. Everything COOPER QA writes lives under one root."""
from __future__ import annotations

import os
import shutil
import stat
import tempfile
import time
import uuid
from pathlib import Path

PREFIX = "cooperqa_"


def _on_rm_error(func, path, _exc):
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except OSError:
        pass


def force_rmtree(path: Path) -> bool:
    """Remove a tree even when it holds read-only files (e.g. .git objects on Windows)."""
    path = Path(path)
    for _ in range(3):
        if not path.exists():
            return True
        shutil.rmtree(path, onerror=_on_rm_error)
        if not path.exists():
            return True
        time.sleep(0.3)
    return not path.exists()


def sweep_stale(max_age_hours: float = 12) -> int:
    """Remove temp roots left behind by a session that crashed before it could clean up."""
    removed = 0
    base = Path(tempfile.gettempdir())
    cutoff = time.time() - max_age_hours * 3600
    for entry in base.glob(PREFIX + "*"):
        try:
            if entry.is_dir() and entry.stat().st_mtime < cutoff and force_rmtree(entry):
                removed += 1
        except OSError:
            continue
    return removed


class TemporaryManager:
    def __init__(self) -> None:
        self.session_id = uuid.uuid4().hex[:10]
        self.root = Path(tempfile.mkdtemp(prefix=f"{PREFIX}{self.session_id}_"))

    def make(self, name: str) -> Path:
        path = self.root / f"{name}_{uuid.uuid4().hex[:6]}"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def remove(self, path: Path) -> None:
        path = Path(path)
        if path == self.root or self.root in path.parents:
            force_rmtree(path)

    def destroy(self) -> bool:
        return force_rmtree(self.root)
