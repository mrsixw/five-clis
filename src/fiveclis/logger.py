import logging
from pathlib import Path

from .context import AppContext
from .xdg import get_state_dir

__all__ = [
    "configure",
    "get_logger",
]


def get_logger(app: AppContext) -> logging.Logger:
    """Return the app's logger, named after ``app.app_name``."""
    return logging.getLogger(app.app_name)


def _get_log_path(app: AppContext) -> Path:
    return get_state_dir(app) / app.log_filename


def configure(app: AppContext) -> None:
    """Configure file logging for the current invocation.

    Opens the log file in write mode so each run starts with a fresh log.
    Silently does nothing if the log file cannot be opened.
    Idempotent: repeated calls do not stack handlers or leak file descriptors.
    """
    logger = get_logger(app)
    for existing in list(logger.handlers):
        existing.close()
        logger.removeHandler(existing)

    log_path = _get_log_path(app)
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        handler = logging.FileHandler(log_path, mode="w", encoding="utf-8")
        handler.setFormatter(
            logging.Formatter(
                "%(asctime)s %(levelname)-7s %(message)s",
                datefmt="%Y-%m-%d %H:%M:%S",
            )
        )
        logger.addHandler(handler)
        logger.setLevel(logging.DEBUG)
    except OSError:
        pass
