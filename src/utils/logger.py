"""
Centralized logging configuration for Tweet2Moon.
"""

import logging


def setup_logging(level=logging.INFO):
    """Configure root logger with standard format."""
    logging.basicConfig(
        level=level,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )


def get_logger(name: str) -> logging.Logger:
    """Return a named logger instance."""
    return logging.getLogger(name)
