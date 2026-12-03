"""Run the server: ``python -m slocator_mcp``."""

from __future__ import annotations

import uvicorn

from .app import build_app
from .config_factory import CONF


def main() -> None:
    uvicorn.run(build_app(), host="0.0.0.0", port=CONF.port, log_level="info")


if __name__ == "__main__":
    main()
