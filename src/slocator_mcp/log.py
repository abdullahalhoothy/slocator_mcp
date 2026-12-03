"""Logging setup."""

from __future__ import annotations

import logging
import sys

_FORMAT = '{"ts":"%(asctime)s","level":"%(levelname)s","logger":"%(name)s","msg":"%(message)s"}'


def configure(level: str) -> None:
    logging.basicConfig(
        level=level.upper(), stream=sys.stdout, format=_FORMAT, force=True
    )


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
