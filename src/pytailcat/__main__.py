"""Enable running pytailcat as `python -m pytailcat`."""

from __future__ import annotations

import sys
from pytailcat.cli import main

if __name__ == "__main__":
    sys.exit(main())
