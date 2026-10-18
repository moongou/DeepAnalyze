#!/usr/bin/env python3
"""Project-scoped process stopper for local dashboard scripts.

A PID is eligible only when it is not this helper or one of its parent
processes, and either its cwd is the project root (or a child path) or its
command line contains the absolute project root.
"""

from __future__ import annotations

import argparse
import os
import shlex
import signal
import subprocess
import sys
import time
from pathlib import Path

RUN_ERRORS: list[str] = []
STOP_FAILURES: list[str] = []


def run_text(args: list[str]) -> str:
    try:
        return subprocess.run(args, check=False, capture_output=True, text=True).stdout.strip()
    except Exception as exc:
        RUN_ERRORS.append(f"{args!r}: {exc}")
        return ""


def pid_int(value: str | int | None) -> int | None:
    try:
        pid = int(str(value).strip())
    except (TypeError, ValueError):
        return None
    return pid if pid > 1 else None


def parent_chain() -> set[int]:
    chain = {os.getpid()}
    current = os.getppid()
    while current and current > 1 and current not in chain:
        chain.add(current)
        next_parent = pid_int(run_text(["ps", "-p", str(current), "-o", "ppid="]))
        if next_parent is None:
            break
        current = next_parent
    return chain


def command_for(pid: int) -> str:
    return run_text(["ps", "-p", str(pid), "-o", "command="])


def cwd_for(pid: int) -> str:
    output = run_text(["lsof", "-a", "-p", str(pid), "-d", "cwd", "-Fn"])
    for line in output.splitlines():
        if line.startswith("n"):
            return line[1:]
    return ""


def is_under(path: str, root: Path) -> bool:
    if not path:
        return False
    try:
        Path(path).resolve().relative_to(root)
        return True
    except Exception:
        return False


def command_tokens(command: str) -> list[str]:
    try:
        return shlex.split(command)
    except ValueError:
        return command.split()


def path_candidates_from_token(token: str) -> list[str]:
    candidates = [token]
    if "=" in token:
        candidates.append(token.split("=", 1)[1])
    return [
        candidate
        for candidate in candidates
        if candidate.startswith("/")
    ]


def command_has_project_path(command: str, root: Path) -> bool:
    for token in command_tokens(command):
        for candidate in path_candidates_from_token(token):
            if is_under(candidate, root):
                return True
    return False


def owned(pid: int, root: Path, protected: set[int]) -> tuple[bool, str]:
    if pid in protected:
        return False, "protected ancestor/self"
    cmd = command_for(pid)
    cwd = cwd_for(pid)
    if is_under(cwd, root):
        return True, f"cwd={cwd}"
    if command_has_project_path(cmd, root):
        return True, "command argv contains project path"
    return False, f"cwd={cwd or '-'} command={cmd or '-'}"


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def stop_pid(pid: int, root: Path, protected: set[int], label: str, term_only: bool = False) -> bool:
    ok, reason = owned(pid, root, protected)
    if not ok:
        print(f"[ownership] skip {label} PID {pid}: {reason}", file=sys.stderr)
        return False
    try:
        os.kill(pid, signal.SIGTERM)
        print(f"[ownership] SIGTERM {label} PID {pid}: {reason}")
    except ProcessLookupError:
        return True
    except PermissionError as exc:
        STOP_FAILURES.append(f"cannot SIGTERM {label} PID {pid}: {exc}")
        print(f"[ownership] cannot SIGTERM {label} PID {pid}: {exc}", file=sys.stderr)
        return False
    if term_only:
        return True
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline:
        if not alive(pid):
            return True
        time.sleep(0.1)
    if alive(pid):
        ok, reason = owned(pid, root, protected)
        if not ok:
            print(f"[ownership] skip SIGKILL {label} PID {pid}: {reason}", file=sys.stderr)
            return False
        try:
            os.kill(pid, signal.SIGKILL)
            print(f"[ownership] SIGKILL {label} PID {pid}: {reason}")
        except ProcessLookupError:
            return True
        except PermissionError as exc:
            STOP_FAILURES.append(f"cannot SIGKILL {label} PID {pid}: {exc}")
            print(f"[ownership] cannot SIGKILL {label} PID {pid}: {exc}", file=sys.stderr)
            return False
    return True


def pids_for_port(port: str) -> list[int]:
    output = run_text(["lsof", "-tiTCP:" + str(port), "-sTCP:LISTEN"])
    return [pid for pid in (pid_int(line) for line in output.splitlines()) if pid is not None]


def pids_for_fragment(fragment: str) -> list[int]:
    output = run_text(["pgrep", "-f", fragment])
    return [pid for pid in (pid_int(line) for line in output.splitlines()) if pid is not None]


def child_pids(pid: int) -> list[int]:
    output = run_text(["pgrep", "-P", str(pid)])
    return [child for child in (pid_int(line) for line in output.splitlines()) if child is not None]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True)
    parser.add_argument("action", choices=["pid", "pid-file", "port", "fragment", "children"])
    parser.add_argument("values", nargs="+")
    parser.add_argument("--term-only", action="store_true")
    args = parser.parse_args()

    root = Path(args.root).resolve()
    protected = parent_chain()
    stopped = False

    for value in args.values:
        if args.action == "pid":
            pid = pid_int(value)
            if pid is not None:
                stopped = stop_pid(pid, root, protected, "pid", args.term_only) or stopped
        elif args.action == "pid-file":
            path = Path(value)
            if path.exists():
                pid = pid_int(path.read_text(errors="ignore"))
                if pid is not None:
                    stopped = stop_pid(pid, root, protected, str(path), args.term_only) or stopped
        elif args.action == "port":
            for pid in pids_for_port(value):
                stopped = stop_pid(pid, root, protected, f"port {value}", args.term_only) or stopped
        elif args.action == "fragment":
            for pid in pids_for_fragment(value):
                stopped = stop_pid(pid, root, protected, f"fragment {value}", args.term_only) or stopped
        elif args.action == "children":
            parent = pid_int(value)
            if parent is not None:
                for pid in child_pids(parent):
                    stopped = stop_pid(pid, root, protected, f"child of {parent}", args.term_only) or stopped
    if RUN_ERRORS or STOP_FAILURES:
        for message in RUN_ERRORS + STOP_FAILURES:
            print(f"[ownership] error: {message}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
