"""Permission-controlled workspace tools with an optional WSL bubblewrap sandbox.

The WSL backend exposes only a read-only runtime and the selected workspace,
uses isolated namespaces, and disables network access for executed code.
"""
import os
from pathlib import Path
import re
import subprocess
import sys
import time


class WorkspaceError(RuntimeError):
    pass


class WorkspaceTools:
    MAX_FILE_BYTES = 256_000
    MAX_OUTPUT_CHARS = 20_000
    BLOCKED_PARTS = {".git", ".env", ".venv", "venv", "__pycache__", "secrets"}

    def __init__(
        self, root: str = "./workspace", allow_execution: bool = False,
        sandbox_backend: str = "none", wsl_distro: str = "Ubuntu",
        wsl_user: str = "root", test_runner=None,
    ):
        self.root = Path(root).expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.allow_execution = allow_execution
        self.sandbox_backend = sandbox_backend
        self.wsl_distro = wsl_distro
        self.wsl_user = wsl_user
        self.test_runner = test_runner
        if not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", wsl_distro):
            raise ValueError("Invalid WSL distribution name.")
        if not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", wsl_user):
            raise ValueError("Invalid WSL user name.")

    def _sandbox_command(self, safe_args: list[str]) -> list[str]:
        if self.sandbox_backend != "wsl-bwrap" or os.name != "nt":
            raise WorkspaceError(
                "OS sandbox is not configured. Set AETHER_SANDBOX_BACKEND=wsl-bwrap "
                "and install the configured WSL distribution with bubblewrap."
            )
        drive, tail = os.path.splitdrive(str(self.root))
        if not re.fullmatch(r"[A-Za-z]:", drive):
            raise WorkspaceError("The workspace must be on a local drive accessible to WSL.")
        wsl_workspace = "/mnt/" + drive[0].lower() + tail.replace("\\", "/")
        return [
            "wsl.exe", "-d", self.wsl_distro, "-u", self.wsl_user, "--",
            "bwrap", "--unshare-all", "--die-with-parent", "--new-session",
            "--clearenv",
            "--ro-bind", "/usr", "/usr",
            "--ro-bind", "/etc", "/etc",
            "--ro-bind", "/lib", "/lib",
            "--ro-bind", "/lib64", "/lib64",
            "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp",
            "--bind", wsl_workspace, "/workspace",
            "--chdir", "/workspace",
            "--uid", "65534", "--gid", "65534",
            "--setenv", "HOME", "/tmp",
            "--setenv", "PATH", "/usr/bin:/bin",
            "--setenv", "PYTHONDONTWRITEBYTECODE", "1",
            "--setenv", "PYTHONNOUSERSITE", "1",
            "--", "/usr/bin/python3", *safe_args,
        ]

    def _path(self, relative: str) -> Path:
        if not isinstance(relative, str) or not relative.strip():
            raise WorkspaceError("A non-empty relative path is required.")
        candidate = Path(relative)
        if candidate.is_absolute() or candidate.drive or candidate.anchor or any(part in ("..", "") for part in candidate.parts):
            raise WorkspaceError("Absolute paths and parent traversal are not allowed.")
        if any(part.lower() in self.BLOCKED_PARTS for part in candidate.parts):
            raise WorkspaceError("This path is protected by the workspace policy.")
        resolved = (self.root / candidate).resolve()
        try:
            resolved.relative_to(self.root)
        except ValueError as exc:
            raise WorkspaceError("Path escapes the configured workspace.") from exc
        if any(part.lower() in self.BLOCKED_PARTS for part in resolved.relative_to(self.root).parts):
            raise WorkspaceError("This path resolves to protected workspace content.")
        return resolved

    def read_file(self, path: str) -> dict:
        target = self._path(path)
        if not target.is_file():
            raise WorkspaceError("File does not exist.")
        if target.stat().st_size > self.MAX_FILE_BYTES:
            raise WorkspaceError("File exceeds the 256 KB read limit.")
        return {"path": path, "content": target.read_text(encoding="utf-8")}

    def write_file(self, path: str, content: str) -> dict:
        target = self._path(path)
        if not isinstance(content, str) or len(content.encode("utf-8")) > self.MAX_FILE_BYTES:
            raise WorkspaceError("Content must be text no larger than 256 KB.")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8", newline="\n")
        return {"path": path, "bytes_written": target.stat().st_size}

    def list_files(self, path: str = ".") -> dict:
        target = self.root if path == "." else self._path(path)
        if not target.is_dir():
            raise WorkspaceError("Directory does not exist.")
        items = []
        for entry in sorted(target.iterdir(), key=lambda item: item.name.lower()):
            if entry.name.lower() in self.BLOCKED_PARTS:
                continue
            items.append({
                "name": entry.name,
                "type": "directory" if entry.is_dir() else "file",
            })
            if len(items) >= 100:
                break
        return {"path": path, "entries": items}

    def _run(self, argv: list[str], timeout: int = 60) -> dict:
        if not self.allow_execution:
            raise WorkspaceError(
                "Code execution is disabled. Re-run the task with "
                "--allow-workspace-execution after reviewing the code."
            )
        if not isinstance(argv, list) or not argv or not all(
            isinstance(item, str) and item for item in argv
        ):
            raise WorkspaceError("Command must be a non-empty argument list.")
        if len(argv) > 12 or any("\x00" in item for item in argv):
            raise WorkspaceError("Command exceeds workspace limits.")
        timeout = max(1, min(int(timeout), 120))
        executable = Path(argv[0]).name.lower()
        args = argv[1:]
        if executable not in {"python", "python.exe", Path(sys.executable).name.lower()}:
            raise WorkspaceError("Only the configured Python interpreter is allowed.")
        if not args:
            raise WorkspaceError("A Python operation is required.")
        if args[0] == "-m" and len(args) >= 2 and args[1] in {"unittest", "pytest", "compileall"}:
            safe_args = args
            if args[1] == "compileall":
                if len(args) != 3:
                    raise WorkspaceError("compileall requires one workspace-relative path.")
                self._path(args[2])
            elif args[1] == "unittest":
                if args[2:] not in ([], ["discover", "-v"]):
                    if len(args) != 6 or args[2] != "discover" or args[3] != "-s" or args[4] in {"", "-v"} or args[5] != "-v":
                        raise WorkspaceError("Use unittest discovery with an optional -s path and -v.")
                    self._path(args[4])
                safe_args = ["-m", "unittest", "discover", "-v"] if not args[2:] else args
            elif args[1] == "pytest":
                if len(args) > 3:
                    raise WorkspaceError("pytest accepts at most one workspace-relative path.")
                if len(args) == 3:
                    self._path(args[2])
        elif len(args) == 1 and not args[0].startswith("-"):
            self._path(args[0])
            safe_args = args
        else:
            raise WorkspaceError(
                "Allowed operations: run a workspace Python file, "
                "python -m unittest, python -m pytest, or python -m compileall."
            )
        command = [sys.executable, *safe_args] if self.test_runner else self._sandbox_command(safe_args)
        started = time.monotonic()
        env = {
            "PATH": os.environ.get("PATH", ""),
            "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
            "WINDIR": os.environ.get("WINDIR", ""),
            "TEMP": os.environ.get("TEMP", str(self.root)),
            "TMP": os.environ.get("TMP", str(self.root)),
            "PYTHONIOENCODING": "utf-8",
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        try:
            if self.test_runner:
                result = self.test_runner(command, self.root, env, timeout)
            else:
                result = subprocess.run(
                    command, cwd=None, env=env, shell=False,
                    capture_output=True, text=True, timeout=timeout,
                    errors="replace",
                )
        except OSError as exc:
            raise WorkspaceError(f"Could not start the configured OS sandbox: {exc}") from exc
        except subprocess.TimeoutExpired as exc:
            stdout = (exc.stdout or "")
            stderr = (exc.stderr or "")
            return {
                "returncode": -1, "timed_out": True,
                "stdout": str(stdout)[-self.MAX_OUTPUT_CHARS:],
                "stderr": str(stderr)[-self.MAX_OUTPUT_CHARS:],
                "duration_seconds": round(time.monotonic() - started, 3),
            }
        return {
            "returncode": result.returncode,
            "timed_out": False,
            "stdout": result.stdout[-self.MAX_OUTPUT_CHARS:],
            "stderr": result.stderr[-self.MAX_OUTPUT_CHARS:],
            "duration_seconds": round(time.monotonic() - started, 3),
        }

    def run_python(self, path: str, timeout: int = 60) -> dict:
        target = self._path(path)
        if target.suffix.lower() != ".py" or not target.is_file():
            raise WorkspaceError("run_python requires an existing .py file in the workspace.")
        return self._run([sys.executable, path], timeout)

    def run_tests(self, framework: str = "unittest", path: str = ".", timeout: int = 90) -> dict:
        if framework == "unittest":
            if path != ".":
                self._path(path)
                return self._run([sys.executable, "-m", "unittest", "discover", "-s", path, "-v"], timeout)
            return self._run([sys.executable, "-m", "unittest"], timeout)
        if framework == "pytest":
            if path != ".":
                self._path(path)
            return self._run([sys.executable, "-m", "pytest", path], timeout)
        raise WorkspaceError("Supported test frameworks are unittest and pytest.")

    def compile_python(self, path: str = ".") -> dict:
        if path != ".":
            self._path(path)
        return self._run([sys.executable, "-m", "compileall", path], 60)

    def call(self, name: str, arguments: dict, capabilities: set[str]) -> dict:
        permissions = {
            "read_file": "workspace.read",
            "list_files": "workspace.read",
            "write_file": "workspace.write",
            "run_python": "workspace.execute",
            "run_tests": "workspace.execute",
            "compile_python": "workspace.execute",
        }
        if name not in permissions:
            raise WorkspaceError(f"Unknown workspace tool: {name}")
        if permissions[name] not in capabilities:
            raise WorkspaceError(f"Agent lacks permission: {permissions[name]}")
        if not isinstance(arguments, dict):
            raise WorkspaceError("Tool arguments must be an object.")
        methods = {
            "read_file": self.read_file,
            "list_files": self.list_files,
            "write_file": self.write_file,
            "run_python": self.run_python,
            "run_tests": self.run_tests,
            "compile_python": self.compile_python,
        }
        return methods[name](**arguments)
