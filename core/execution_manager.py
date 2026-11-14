"""Owns every temporary resource of a session: project copies, processes, containers, volumes.

Untrusted project code is only ever executed through ``docker_run`` (restricted container).
``run`` is for trusted host tools (git, docker, node --check, static analysers).
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Callable, Optional

from core.project_scanner import IGNORE_DIRS
from utils.security import safe_extract_zip, sanitized_env
from utils.temporary_manager import TemporaryManager, force_rmtree

LineCallback = Optional[Callable[[str], None]]
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class ExecutionError(Exception):
    pass


class ExecutionManager:
    CPU_LIMIT = "2"
    MEMORY_LIMIT = "2g"
    PIDS_LIMIT = "512"

    def __init__(self) -> None:
        self.temp = TemporaryManager()
        self.label = f"cooperqa.session={self.temp.session_id}"
        self.project_dir: Optional[Path] = None
        self._holder: Optional[Path] = None
        self._procs: set[subprocess.Popen] = set()
        self._containers: set[str] = set()
        self._volumes: set[str] = set()
        self._run_dirs: list[Path] = []
        self._lock = threading.Lock()
        self._cancel = threading.Event()
        self._docker: Optional[tuple[bool, str]] = None

    # ------------------------------------------------------------------
    # Project intake: always work on a disposable copy, never the original
    # ------------------------------------------------------------------
    def discard_project(self) -> None:
        if self._holder:
            self.temp.remove(self._holder)
        self._holder = None
        self.project_dir = None

    def prepare_from_directory(self, source: str) -> Path:
        self.discard_project()
        holder = self._holder = self.temp.make("project")
        dest = holder / (Path(source).name or "project")

        def ignore(directory: str, names: list[str]) -> list[str]:
            skipped = []
            for n in names:
                full = os.path.join(directory, n)
                if os.path.islink(full) or (n.lower() in IGNORE_DIRS and os.path.isdir(full)):
                    skipped.append(n)
            return skipped

        shutil.copytree(source, dest, ignore=ignore)
        self.project_dir = dest
        return dest

    def prepare_from_zip(self, zip_path: str) -> Path:
        self.discard_project()
        holder = self._holder = self.temp.make("project")
        dest = holder / Path(zip_path).stem
        dest.mkdir()
        safe_extract_zip(Path(zip_path), dest)
        entries = [e for e in dest.iterdir() if e.name != "__MACOSX"]
        if len(entries) == 1 and entries[0].is_dir():
            dest = entries[0]  # archive wraps a single top-level folder
        self.project_dir = dest
        return dest

    def prepare_from_git(self, source: str, on_line: LineCallback = None) -> Path:
        if not shutil.which("git"):
            raise ExecutionError("Git is not installed or not on PATH.")
        self.discard_project()
        holder = self._holder = self.temp.make("project")
        name = source.rstrip("/\\").replace("\\", "/").rsplit("/", 1)[-1].removesuffix(".git") or "repository"
        dest = holder / name
        hooks_off = "NUL" if os.name == "nt" else "/dev/null"
        cmd = ["git", "-c", f"core.hooksPath={hooks_off}", "clone", "--depth", "1", "--no-tags",
               "--single-branch", "--", source, str(dest)]
        rc, out, _ = self.run(cmd, timeout=600, on_line=on_line)
        if rc != 0:
            raise ExecutionError("git clone failed:\n" + out[-1500:])
        force_rmtree(dest / ".git")
        self.project_dir = dest
        return dest

    def make_run_dir(self, name: str) -> Path:
        path = self.temp.make(name)
        self._run_dirs.append(path)
        return path

    # ------------------------------------------------------------------
    # Process execution
    # ------------------------------------------------------------------
    def reset_cancel(self) -> None:
        self._cancel.clear()

    def cancel_running(self) -> None:
        self._cancel.set()
        self._kill_all()

    @property
    def cancelled(self) -> bool:
        return self._cancel.is_set()

    def run(self, cmd: list[str], cwd: Optional[Path] = None, timeout: float = 300,
            env: Optional[dict[str, str]] = None, on_line: LineCallback = None) -> tuple[int, str, bool]:
        """Run a trusted host tool with a scrubbed environment. Returns (rc, output, timed_out)."""
        try:
            proc = subprocess.Popen(
                cmd, cwd=str(cwd) if cwd else None, env=sanitized_env(env),
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                text=True, encoding="utf-8", errors="replace", creationflags=_NO_WINDOW,
            )
        except (OSError, ValueError) as exc:
            return 127, f"Could not start {cmd[0]}: {exc}", False
        with self._lock:
            self._procs.add(proc)
        lines: list[str] = []

        def pump() -> None:
            assert proc.stdout is not None
            for line in proc.stdout:
                line = line.rstrip("\r\n")
                lines.append(line)
                if on_line:
                    try:
                        on_line(line)
                    except Exception:  # noqa: BLE001
                        pass

        reader = threading.Thread(target=pump, daemon=True)
        reader.start()
        deadline = time.monotonic() + timeout
        timed_out = False
        while proc.poll() is None:
            if self._cancel.is_set():
                self._kill(proc)
                break
            if time.monotonic() > deadline:
                timed_out = True
                self._kill(proc)
                break
            time.sleep(0.15)
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            pass
        reader.join(timeout=5)
        with self._lock:
            self._procs.discard(proc)
        rc = proc.returncode if proc.returncode is not None else -1
        return rc, "\n".join(lines), timed_out

    @staticmethod
    def _kill(proc: subprocess.Popen) -> None:
        if proc.poll() is not None:
            return
        try:
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True,
                               creationflags=_NO_WINDOW, timeout=15)
            else:
                proc.kill()
        except (OSError, subprocess.SubprocessError):
            try:
                proc.kill()
            except OSError:
                pass

    def _kill_all(self) -> None:
        with self._lock:
            procs = list(self._procs)
            containers = list(self._containers)
        for name in containers:
            self._docker_quiet(["rm", "-f", name])
        for proc in procs:
            self._kill(proc)

    # ------------------------------------------------------------------
    # Docker isolation
    # ------------------------------------------------------------------
    def docker_available(self, refresh: bool = False) -> tuple[bool, str]:
        if self._docker is not None and not refresh:
            return self._docker
        if not shutil.which("docker"):
            self._docker = (False, "Docker is not installed or not on PATH.")
            return self._docker
        try:
            p = subprocess.run(["docker", "info", "--format", "{{.ServerVersion}}"], capture_output=True, text=True,
                               timeout=20, env=sanitized_env(), creationflags=_NO_WINDOW)
            ok = p.returncode == 0 and bool(p.stdout.strip())
            self._docker = (True, f"Docker {p.stdout.strip()}") if ok else (
                False, "Docker is installed but the daemon is not running. Start Docker Desktop and retry.")
        except (OSError, subprocess.SubprocessError):
            self._docker = (False, "Docker did not respond.")
        return self._docker

    def _docker_quiet(self, args: list[str], timeout: float = 30) -> tuple[int, str]:
        try:
            p = subprocess.run(["docker", *args], capture_output=True, text=True, timeout=timeout,
                               env=sanitized_env(), creationflags=_NO_WINDOW)
            return p.returncode, (p.stdout or "") + (p.stderr or "")
        except (OSError, subprocess.SubprocessError) as exc:
            return 1, str(exc)

    def docker_image_present(self, image: str) -> bool:
        return self._docker_quiet(["image", "inspect", image])[0] == 0

    def create_volume(self) -> str:
        name = f"cooperqa_{self.temp.session_id}_{uuid.uuid4().hex[:6]}"
        rc, out = self._docker_quiet(["volume", "create", "--label", self.label, name])
        if rc != 0:
            raise ExecutionError("Could not create a temporary Docker volume: " + out.strip())
        self._volumes.add(name)
        return name

    def docker_run(self, image: str, command: str, *, mounts: list[tuple[str, str, str]] = (),
                   volumes: list[tuple[str, str]] = (), network: bool = False,
                   env: Optional[dict[str, str]] = None, workdir: str = "/work",
                   timeout: float = 600, on_line: LineCallback = None,
                   entrypoint_shell: bool = True, extra_args: list[str] = ()) -> tuple[int, str, bool]:
        """Run a command in a locked-down, throwaway container.

        No privileges, no capabilities, read-only root filesystem, CPU / memory / PID limits,
        a hard timeout and - unless explicitly requested - no network.
        """
        name = f"cooperqa_{self.temp.session_id}_{uuid.uuid4().hex[:8]}"
        cmd = [
            "docker", "run", "--rm", "--name", name, "--label", self.label,
            "--network", "bridge" if network else "none",
            "--cpus", self.CPU_LIMIT, "--memory", self.MEMORY_LIMIT, "--memory-swap", self.MEMORY_LIMIT,
            "--pids-limit", self.PIDS_LIMIT,
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "--read-only", "--tmpfs", "/tmp:rw,exec,size=1g",
            "-e", "HOME=/tmp", "-w", workdir,
        ]
        for host, target, mode in mounts:
            cmd += ["-v", f"{host}:{target}:{mode}"]
        for vol, target in volumes:
            cmd += ["-v", f"{vol}:{target}"]
        for k, v in (env or {}).items():
            cmd += ["-e", f"{k}={v}"]
        cmd += list(extra_args)
        cmd += ["--entrypoint", "sh", image, "-c", command] if entrypoint_shell else [image, *command.split()]
        with self._lock:
            self._containers.add(name)
        try:
            rc, out, timed_out = self.run(cmd, timeout=timeout, on_line=on_line)
        finally:
            self._docker_quiet(["rm", "-f", name])
            with self._lock:
                self._containers.discard(name)
        return rc, out, timed_out

    # ------------------------------------------------------------------
    # Cleanup
    # ------------------------------------------------------------------
    def cleanup_run(self) -> None:
        """After an assessment: stop processes and containers, drop volumes and run artifacts."""
        self._kill_all()
        if self._volumes or self._containers:
            for name in list(self._containers):
                self._docker_quiet(["rm", "-f", name])
            self._containers.clear()
            for vol in list(self._volumes):
                self._docker_quiet(["volume", "rm", "-f", vol])
            self._volumes.clear()
        for path in self._run_dirs:
            self.temp.remove(path)
        self._run_dirs.clear()

    def cleanup_all(self) -> None:
        """End of session: nothing may be left behind."""
        self.cleanup_run()
        if self._docker and self._docker[0]:
            rc, out = self._docker_quiet(["ps", "-aq", "--filter", f"label={self.label}"])
            for cid in out.split() if rc == 0 else []:
                self._docker_quiet(["rm", "-f", cid])
            rc, out = self._docker_quiet(["volume", "ls", "-q", "--filter", f"label={self.label}"])
            for vol in out.split() if rc == 0 else []:
                self._docker_quiet(["volume", "rm", "-f", vol])
        self.project_dir = None
        self.temp.destroy()


def python_executable() -> str:
    """A real Python interpreter for helper tools. In a packaged .exe, sys.executable is the app itself."""
    if getattr(sys, "frozen", False):
        return shutil.which("python") or shutil.which("py") or "python"
    return sys.executable
