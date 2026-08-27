"""CLI entry point for tailcat."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import List, Optional

from pytailcat import get_bin_path


def main(argv: Optional[List[str]] = None) -> int:
    """Execute the tailcat binary, replacing the current process on POSIX.

    Args:
        argv: Optional argument list. Defaults to sys.argv[1:].

    Returns:
        Exit code integer.
    """
    if argv is None:
        argv = sys.argv[1:]

    try:
        bin_path = get_bin_path()
    except FileNotFoundError as err:
        sys.stderr.write(f"Error: {err}\n")
        return 1

    # Safety guard: ensure bin_path is not this script itself
    if sys.argv and Path(sys.argv[0]).resolve() == Path(bin_path).resolve():
        sys.stderr.write(
            f"Error: Recursive execution detected. '{bin_path}' is the Python entrypoint script, not the native binary.\n"
            "Run 'python scripts/build_binaries.py --local' to build the binary.\n"
        )
        return 1

    # On POSIX systems, replace current process directly with tailcat
    # to maintain exact signals, exit codes, and standard streams.
    if hasattr(os, "execv") and not sys.platform.startswith("win"):
        try:
            os.execv(bin_path, [bin_path, *argv])
        except OSError:
            pass  # fallback to subprocess if execv fails

    result = subprocess.call([bin_path, *argv])
    return result


if __name__ == "__main__":
    sys.exit(main())
