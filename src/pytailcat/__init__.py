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

__version__ = "0.1.0"
__all__ = [
    "__version__",
    "get_bin_path",
    "run",
    "ServerProcess",
    "HAS_NATIVE_CFFI",
]

# Feature flag for Phase 2 (Option A: native in-memory CFFI bindings)
HAS_NATIVE_CFFI: bool = False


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
    if pkg_bin.is_file() and os.access(pkg_bin, os.X_OK if not is_windows else os.F_OK):
        return str(pkg_bin)

    # 2. Check in system/virtualenv PATH
    found = shutil.which(bin_name)
    if found:
        return found

    # 3. Check in project build directory if running in development mode
    dev_bin = Path(__file__).resolve().parents[2] / "tailcat" / bin_name
    if dev_bin.is_file() and os.access(dev_bin, os.X_OK if not is_windows else os.F_OK):
        return str(dev_bin)

    system_desc = f"{platform.system()} ({platform.machine()})"
    raise FileNotFoundError(
        f"tailcat binary ({bin_name}) not found for platform {system_desc}. "
        "Ensure pytailcat was built with the appropriate binary or run "
        "'uv run python scripts/build_binaries.py --local' in development."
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
