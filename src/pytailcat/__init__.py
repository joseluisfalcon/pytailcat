"""pytailcat - Python port and distribution of tailcat.

Tailscale without Tailscale, for Python.
Peer-to-peer WireGuard tunnels with NAT traversal and zero coordination server.
"""

from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import IO, Any, List, Optional, Sequence, Union

__version__ = "0.1.3"
__all__ = [
    "__version__",
    "get_bin_path",
    "run",
    "ServerProcess",
    "HAS_NATIVE_CFFI",
]

# Feature flag for Phase 2 (Option A: native in-memory CFFI bindings)
HAS_NATIVE_CFFI: bool = False


def _is_executable_binary(path: Path) -> bool:
    """Check if the given path points to a compiled native machine binary.
    
    If it is a valid binary on POSIX that was unpacked without execute bits,
    this function ensures the executable permissions are set.
    """
    if not path.is_file():
        return False
    try:
        with open(path, "rb") as f:
            header = f.read(4)
        is_binary = (
            header.startswith(b"\x7fELF")
            or header.startswith(b"MZ")
            or header in (
                b"\xfe\xed\xfa\xce",
                b"\xfe\xed\xfa\xcf",
                b"\xce\xfa\xed\xfe",
                b"\xcf\xfa\xed\xfe",
                b"\xca\xfe\xba\xbe",
            )
        )
        if not is_binary:
            return False

        # Ensure executable permissions on POSIX systems (pip wheels often strip +x)
        if not sys.platform.startswith("win") and not os.access(path, os.X_OK):
            try:
                path.chmod(path.stat().st_mode | 0o755)
            except Exception:
                pass

        return os.access(path, os.X_OK if not sys.platform.startswith("win") else os.F_OK)
    except Exception:
        pass
    return False


def _is_python_launcher(path: Path) -> bool:
    """Check if the path points to a Python console script launcher (in Scripts/ or bin/)."""
    try:
        resolved = path.resolve()
        # If it's inside site-packages, it's a bundled package file, NOT a launcher!
        if any(p.name.lower() == "site-packages" for p in resolved.parents):
            return False
        prefixes = [
            Path(p).resolve()
            for p in (sys.prefix, sys.base_prefix, sys.exec_prefix)
            if p
        ]
        for prefix in prefixes:
            if resolved.parent in (prefix / "Scripts", prefix / "bin", prefix):
                return True
    except Exception:
        pass
    return False


def get_bin_path() -> str:
    """Return the absolute path to the bundled tailcat binary.

    Raises:
        FileNotFoundError: If the tailcat binary cannot be located for the
            current platform.
    """
    is_windows = sys.platform.startswith("win")
    bin_name = "tailcat.exe" if is_windows else "tailcat"

    # 1. Check in package bin directory
    pkg_bin = Path(__file__).resolve().parent / "bin" / bin_name
    if _is_executable_binary(pkg_bin):
        return str(pkg_bin)

    # 2. Check in project build directory if running in development mode
    dev_bin = Path(__file__).resolve().parents[2] / "tailcat" / bin_name
    if _is_executable_binary(dev_bin):
        return str(dev_bin)

    # 3. Check in system PATH (excluding any Python environment launcher stubs)
    found = shutil.which(bin_name)
    if found:
        found_path = Path(found).resolve()
        if not _is_python_launcher(found_path) and _is_executable_binary(found_path):
            return str(found_path)

    # 4. If in development mode and Go is installed, auto-compile local binary
    repo_root = Path(__file__).resolve().parents[2]
    go_cmd_dir = repo_root / "tailcat" / "cmd" / "tailcat"
    if not go_cmd_dir.is_dir() and (repo_root / ".git").is_dir() and shutil.which("git"):
        sys.stderr.write("Initializing tailcat git submodule...\n")
        sys.stderr.flush()
        try:
            subprocess.run(
                ["git", "submodule", "update", "--init", "--recursive"],
                cwd=repo_root,
                check=False,
            )
        except Exception:
            pass

    if go_cmd_dir.is_dir() and shutil.which("go"):
        sys.stderr.write("Compiling local tailcat binary for development (first run downloads modules and compiles ~500 packages, takes ~1-2 min)...\n")
        sys.stderr.flush()
        pkg_bin.parent.mkdir(parents=True, exist_ok=True)
        env = os.environ.copy()
        env["CGO_ENABLED"] = "0"
        res = subprocess.run(
            ["go", "build", "-ldflags=-s -w", "-o", str(pkg_bin), "./cmd/tailcat"],
            cwd=repo_root / "tailcat",
            env=env,
        )
        if res.returncode == 0 and _is_executable_binary(pkg_bin):
            return str(pkg_bin)

    system_desc = f"{platform.system()} ({platform.machine()})"
    raise FileNotFoundError(
        f"tailcat binary ({bin_name}) not found for platform {system_desc}. "
        "Run 'python scripts/build_binaries.py --local' to build it, or install a precompiled wheel."
    )


def run(
    args: Sequence[str],
    *,
    capture_output: bool = False,
    text: bool = True,
    check: bool = False,
    input: Optional[Union[str, bytes]] = None,
    **kwargs: Any,
) -> subprocess.CompletedProcess[Any]:
    """Execute the bundled tailcat binary with arguments.

    Args:
        args: Command-line arguments passed to tailcat.
        capture_output: Whether to capture stdout and stderr.
        text: Return output as string rather than bytes.
        check: Raise CalledProcessError on non-zero exit code.
        input: Input string or bytes to pass to stdin.
        **kwargs: Additional arguments passed to subprocess.run.

    Returns:
        subprocess.CompletedProcess instance.
    """
    bin_path = get_bin_path()
    cmd = [bin_path, *args]
    return subprocess.run(
        cmd,
        capture_output=capture_output,
        text=text,
        check=check,
        input=input,
        **kwargs,
    )


class ServerProcess:
    """Helper to manage a tailcat server process in the background.

    Example:
        server = ServerProcess(serve="8080")
        token = server.start()
        print(f"Listening on token: {token}")
        ...
        server.stop()
    """

    def __init__(
        self,
        serve: Optional[Union[str, int, Sequence[Union[str, int]]]] = None,
        *,
        key: Optional[str] = None,
        allow: Optional[Sequence[str]] = None,
        verbose: bool = False,
        extra_args: Optional[Sequence[str]] = None,
    ) -> None:
        self.serve = serve
        self.key = key
        self.allow = allow
        self.verbose = verbose
        self.extra_args = list(extra_args) if extra_args else []
        self._proc: Optional[subprocess.Popen[str]] = None
        self._token: Optional[str] = None

    @property
    def token(self) -> Optional[str]:
        """Return the connection token (ConnBlob) once started."""
        return self._token

    @property
    def is_running(self) -> bool:
        """Report whether the server process is currently running."""
        return self._proc is not None and self._proc.poll() is None

    def start(self, timeout: float = 20.0) -> str:
        """Start the tailcat server and return its connection token.

        Args:
            timeout: Maximum seconds to wait for the server to bind and
                emit its connection address token.

        Returns:
            The connection token string (starts with 'tc...').

        Raises:
            TimeoutError: If the server fails to emit a token within timeout.
            RuntimeError: If the server process terminates unexpectedly.
        """
        if self.is_running:
            return self._token or ""

        cmd: List[str] = [get_bin_path(), "--json"]
        if self.serve is not None:
            if isinstance(self.serve, (int, str)):
                cmd.append(f"--serve={self.serve}")
            else:
                cmd.append(f"--serve={','.join(str(s) for s in self.serve)}")

        if self.key:
            cmd.append(f"--key={self.key}")
        if self.allow:
            cmd.append(f"--allow={','.join(self.allow)}")
        if self.verbose:
            cmd.append("--verbose")

        cmd.extend(self.extra_args)

        self._proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
        )

        token_found: Optional[str] = None
        error_lines: List[str] = []
        deadline = time.time() + timeout

        assert self._proc.stdout is not None
        while time.time() < deadline:
            if self._proc.poll() is not None:
                err = self._proc.stderr.read() if self._proc.stderr else ""
                raise RuntimeError(
                    f"tailcat server exited prematurely with code {self._proc.returncode}: {err}"
                )

            line = self._proc.stdout.readline()
            if line:
                line_str = line.strip()
                if line_str.startswith("{") and "listenAddr" in line_str:
                    try:
                        data = json.loads(line_str)
                        token_found = data.get("listenAddr")
                        if token_found:
                            break
                    except json.JSONDecodeError:
                        pass

            time.sleep(0.05)

        if not token_found:
            self.stop()
            raise TimeoutError(
                f"Timed out waiting for tailcat server token after {timeout}s"
            )

        self._token = token_found
        return self._token

    def stop(self) -> None:
        """Terminate the server process."""
        if self._proc is not None:
            try:
                self._proc.terminate()
                self._proc.wait(timeout=2.0)
            except Exception:
                try:
                    self._proc.kill()
                except Exception:
                    pass
            finally:
                self._proc = None

    def __enter__(self) -> ServerProcess:
        self.start()
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.stop()
