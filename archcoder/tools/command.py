"""Run development commands without a shell, with a time limit, and only from a short list."""

from __future__ import annotations

import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

from .workspace import ToolError

PROGRAMS = {"node", "npm", "npx", "python", "python3", "pip", "pytest", "docker"}
SECRET = re.compile(r"KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL|AUTH", re.I)
WINDOWS = sys.platform == "win32"


def available() -> dict[str, str]:
    """Which of the allowed programs this computer has, with their versions."""
    found = {}
    for name in ("node", "npm", "python", "docker"):
        path = shutil.which(name)
        if not path:
            continue
        try:
            result = _start([path, "--version"], None).communicate(timeout=15)[0]
            version = result.decode("utf-8", "replace").strip().split("\n")[0][:60]
        except (OSError, subprocess.SubprocessError):
            continue
        # Windows ships a "python" stub that only opens the Microsoft Store.
        if re.search(r"\d+\.\d+", version):
            found[name] = version
    return found


def _environment() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not SECRET.search(k)}
    if not WINDOWS and os.geteuid() == 0:
        env["ELECTRON_DISABLE_SANDBOX"] = "1"  # Electron refuses to start as root otherwise
    env.update(CI="1", NO_COLOR="1", npm_config_fund="false", npm_config_audit="false",
               npm_config_update_notifier="false", PYTHONIOENCODING="utf-8")
    return env


def _start(argv: list[str], cwd: Path | None) -> subprocess.Popen:
    extra: dict = {"creationflags": subprocess.CREATE_NO_WINDOW} if WINDOWS else {"start_new_session": True}
    return subprocess.Popen(argv, cwd=cwd, env=_environment(), stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **extra)


def _kill(process: subprocess.Popen) -> None:
    """End the program and everything it started (npm starts node, node starts tests)."""
    try:
        if WINDOWS:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True,
                           creationflags=subprocess.CREATE_NO_WINDOW, timeout=15)
        else:
            os.killpg(process.pid, signal.SIGKILL)
    except (OSError, subprocess.SubprocessError):
        process.kill()


def parse(command: str) -> list[str]:
    if re.search(r"(&&|\|\||[;|<>`]|\$\()", re.sub(r"'[^']*'|\"[^\"]*\"", "", command)):
        raise ToolError("Run one program at a time. Shell operators such as && | > ; are not available.")
    try:
        argv = shlex.split(command, posix=True)
    except ValueError as error:
        raise ToolError(f"The command could not be read: {error}") from None
    if not argv:
        raise ToolError("The command is empty.")
    program = argv[0].lower().removesuffix(".exe").removesuffix(".cmd")
    if program not in PROGRAMS:
        raise ToolError(f"'{argv[0]}' is not allowed. Allowed programs: {', '.join(sorted(PROGRAMS))}. "
                        "Use the file tools to read, write and search.")
    if program in ("npm", "npx", "pip") and re.search(r"(^|\s)(-g|--global|publish|login|adduser|token)(\s|$)", command):
        raise ToolError("Global installs, publishing and account commands are not allowed.")
    path = shutil.which(program)
    if not path:
        raise ToolError(f"{program} is not installed on this computer, so this cannot be run here.")
    return [path, *argv[1:]]


def run(command: str, cwd: Path, timeout: int, cancel: threading.Event) -> tuple[int | None, str]:
    """Return (exit code, output). The exit code is None when the time limit was reached."""
    argv = parse(command)
    try:
        process = _start(argv, cwd)
    except OSError as error:
        raise ToolError(f"The command could not be started: {error}") from None
    chunks: list[bytes] = []
    reader = threading.Thread(target=lambda: chunks.extend(iter(lambda: process.stdout.read1(65536), b"")), daemon=True)
    reader.start()
    deadline = time.monotonic() + timeout
    code: int | None = None
    while True:
        code = process.poll()
        if code is not None:
            break
        if cancel.is_set() or time.monotonic() > deadline:
            _kill(process)
            break
        time.sleep(0.1)
    try:
        process.wait(5)  # collect the ended process
    except subprocess.TimeoutExpired:
        pass
    reader.join(5)
    if not reader.is_alive():
        process.stdout.close()
    text = b"".join(chunks).decode("utf-8", "replace")
    return code, re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", text)
