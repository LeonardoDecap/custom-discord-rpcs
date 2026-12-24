"""Rotating local file logging, secret redaction, and global exception hooks.

Logs live at ``<data_dir>/logs/app.log`` and rotate at 1 MiB with three
backups. Every record and every final formatted line (including tracebacks)
passes through a redaction step so pairing keys, browser tab URLs/titles and
HTTP secrets cannot be written to disk even if a caller logs them by mistake.
"""
from __future__ import annotations

import logging
import logging.handlers
import re
import sys
import threading
import traceback
from pathlib import Path

BASE_LOGGER = "custom_rpc"
LOG_SUBDIR = "logs"
LOG_FILENAME = "app.log"
MAX_BYTES = 1024 * 1024
BACKUP_COUNT = 3
LOG_FORMAT = "%(asctime)s %(levelname)-8s %(name)s [%(threadName)s] %(message)s"

_HEX_SECRET = re.compile(r"(?<![0-9A-Fa-f])[0-9A-Fa-f]{64}(?![0-9A-Fa-f])")
_URL = re.compile(
    r"\b(?:https?|wss?|file|chrome|edge|about|devtools|view-source)://[^\s\"'<>)\]]+",
    re.IGNORECASE,
)
_HEADER_SECRET = re.compile(
    r"(?i)\b(X-CustomRPC-Key|Authorization|Proxy-Authorization|Cookie|Set-Cookie)\b"
    r"\s*[:=]\s*(?:(?:Bearer|Basic|Token)\s+)?[^\s,;]+"
)
_KEY_FIELD = re.compile(r"(?i)\b(pairing[_-]?key|password|token|secret)\b\s*[:=]\s*[^\s,;]+")


class Redactor:
    """Thread-safe redaction of explicit secrets plus common sensitive shapes."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._secrets: list[str] = []

    def add_secret(self, value) -> None:
        text = str(value or "").strip()
        if len(text) < 4:
            return
        with self._lock:
            if text not in self._secrets:
                self._secrets.append(text)
                self._secrets.sort(key=len, reverse=True)

    def clear(self) -> None:
        with self._lock:
            self._secrets.clear()

    def redact(self, text) -> str:
        if not isinstance(text, str) or not text:
            return text
        with self._lock:
            secrets = list(self._secrets)
        for secret in secrets:
            if secret in text:
                text = text.replace(secret, "[redacted]")
        text = _HEX_SECRET.sub("[redacted-key]", text)
        text = _URL.sub("[redacted-url]", text)
        text = _HEADER_SECRET.sub(lambda m: f"{m.group(1)}: [redacted]", text)
        text = _KEY_FIELD.sub(lambda m: f"{m.group(1)}=[redacted]", text)
        return text


_redactor = Redactor()
_handlers: list[logging.Handler] = []
_null_handler: logging.Handler | None = None
_log_path: Path | None = None
_setup_error = ""


def _base_logger() -> logging.Logger:
    global _null_handler
    logger = logging.getLogger(BASE_LOGGER)
    logger.propagate = False
    if not logger.handlers:
        logger.addHandler(logging.NullHandler())
    logger.setLevel(logging.INFO)
    return logger


# Keep unconfigured imports quiet (no logging.lastResort output under pythonw).
_base_logger()


def get_logger(module: str | None = None) -> logging.Logger:
    """Return a logger under the ``custom_rpc`` namespace (module names in output)."""
    if not module:
        return _base_logger()
    if module.startswith(BASE_LOGGER + "."):
        return logging.getLogger(module)
    return logging.getLogger(f"{BASE_LOGGER}.{module}")


def register_sensitive(value) -> None:
    """Register a value (for example a browser tab title) that must never be logged."""
    _redactor.add_secret(value)


def redact(text) -> str:
    return _redactor.redact(text)


def logs_dir(data_dir: Path) -> Path:
    return Path(data_dir) / LOG_SUBDIR


def log_path(data_dir: Path) -> Path:
    return logs_dir(data_dir) / LOG_FILENAME


def current_log_path() -> Path | None:
    return _log_path


def setup_error() -> str:
    return _setup_error


class RedactionFilter(logging.Filter):
    """Scrub a record's message before formatters see it."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            record.msg = _redactor.redact(record.getMessage())
            record.args = ()
        except Exception:
            record.msg = "[unloggable record]"
            record.args = ()
        return True


class RedactingFormatter(logging.Formatter):
    """Final safety net: scrub formatted text and tracebacks too."""

    def format(self, record: logging.LogRecord) -> str:
        try:
            return _redactor.redact(super().format(record))
        except Exception:
            return "[log formatting failed]"


def configure_logging(data_dir: Path, pairing_key: str | None = None, level: int = logging.INFO) -> Path | None:
    """Attach a rotating file handler at ``<data_dir>/logs/app.log``.

    Safe to call repeatedly (tests reconfigure per temp folder). Returns the
    log file path, or ``None`` when the log file could not be opened.
    """
    global _null_handler, _log_path, _setup_error
    close_logging()
    _redactor.clear()
    if pairing_key:
        _redactor.add_secret(pairing_key)
    logger = _base_logger()
    logger.setLevel(level)
    path = log_path(data_dir)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        handler = logging.handlers.RotatingFileHandler(
            path,
            maxBytes=MAX_BYTES,
            backupCount=BACKUP_COUNT,
            encoding="utf-8",
            delay=False,
        )
        handler.setFormatter(RedactingFormatter(LOG_FORMAT))
        handler.addFilter(RedactionFilter())
        logger.addHandler(handler)
        _handlers.append(handler)
        _log_path = path
        _setup_error = ""
    except Exception as exc:  # never let logging setup prevent the app from starting
        _log_path = None
        _setup_error = f"{type(exc).__name__}: {exc}"
        if not any(isinstance(h, logging.NullHandler) for h in logger.handlers):
            _null_handler = logging.NullHandler()
            logger.addHandler(_null_handler)
    return _log_path


def close_logging() -> None:
    """Flush and remove handlers installed by configure_logging()."""
    global _log_path
    logger = logging.getLogger(BASE_LOGGER)
    for handler in list(_handlers):
        try:
            handler.flush()
            handler.close()
        except Exception:
            pass
        try:
            logger.removeHandler(handler)
        except Exception:
            pass
    _handlers.clear()
    _log_path = None


def record_exception(source: str, exc_type, exc_value, exc_tb) -> str:
    """Log an unhandled exception with its full traceback and return redacted text."""
    if issubclass(exc_type, KeyboardInterrupt) or issubclass(exc_type, SystemExit):
        return ""
    logger = get_logger("unhandled")
    logger.error("Unhandled exception (%s)", source, exc_info=(exc_type, exc_value, exc_tb))
    try:
        raw = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
    except Exception:
        raw = f"{getattr(exc_type, '__name__', exc_type)}: {exc_value}"
    return _redactor.redact(raw)


def install_exception_hooks(on_unhandled=None):
    """Install sys.excepthook and threading.excepthook. Returns previous hooks.

    ``on_unhandled(source, exc_type, exc_value, exc_tb, text)`` is called after
    logging; it must be thread-safe (threads call it off the Tk thread).
    """
    previous = (sys.excepthook, threading.excepthook)
    previous_sys_hook = previous[0]

    def sys_hook(exc_type, exc_value, exc_tb):
        if issubclass(exc_type, (KeyboardInterrupt, SystemExit)):
            # A normal exit or Ctrl+C is not a crash.
            try:
                previous_sys_hook(exc_type, exc_value, exc_tb)
            except Exception:
                pass
            return
        text = record_exception("main", exc_type, exc_value, exc_tb)
        if on_unhandled is not None:
            try:
                on_unhandled("main", exc_type, exc_value, exc_tb, text)
                return
            except Exception:
                pass
        try:
            stream = sys.__stderr__
            if stream is not None:
                stream.write(text)
        except Exception:
            pass

    def thread_hook(args):
        if issubclass(args.exc_type, SystemExit):
            return
        thread_name = getattr(getattr(args, "thread", None), "name", "?")
        text = record_exception(f"thread:{thread_name}", args.exc_type, args.exc_value, args.exc_traceback)
        if on_unhandled is not None:
            try:
                on_unhandled(f"thread:{thread_name}", args.exc_type, args.exc_value, args.exc_traceback, text)
                return
            except Exception:
                pass
        try:
            stream = sys.__stderr__
            if stream is not None:
                stream.write(text)
        except Exception:
            pass

    sys.excepthook = sys_hook
    threading.excepthook = thread_hook
    return previous


def restore_exception_hooks(previous) -> None:
    if not previous:
        return
    try:
        sys.excepthook, threading.excepthook = previous
    except Exception:
        pass


def install_tk_exception_hook(root, on_unhandled=None):
    """Route Tk callback exceptions through the logger and reporter."""

    def handler(exc_type, exc_value, exc_tb):
        text = record_exception("tk", exc_type, exc_value, exc_tb)
        if on_unhandled is not None:
            try:
                on_unhandled("tk", exc_type, exc_value, exc_tb, text)
            except Exception:
                pass

    try:
        root.report_callback_exception = handler
    except Exception:
        pass
    return handler
