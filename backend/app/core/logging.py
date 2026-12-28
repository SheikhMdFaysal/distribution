"""Structured logging setup (structlog).

One place to configure logging so startup, routes, and services emit
consistent key=value / JSON logs instead of ad-hoc print() calls.
Falls back to stdlib logging if structlog is unavailable, so a logging
misconfiguration can never block application startup.
"""
import logging
import sys

try:
    import structlog

    def _configure() -> None:
        structlog.configure(
            processors=[
                structlog.contextvars.merge_contextvars,
                structlog.processors.add_log_level,
                structlog.processors.TimeStamper(fmt="iso", utc=True),
                structlog.processors.StackInfoRenderer(),
                structlog.processors.format_exc_info,
                structlog.processors.JSONRenderer(),
            ],
            wrapper_class=structlog.make_filtering_bound_logger(logging.INFO),
            context_class=dict,
            logger_factory=structlog.PrintLoggerFactory(file=sys.stdout),
            cache_logger_on_first_use=True,
        )

    _configure()

    def get_logger(name: str = "app"):
        return structlog.get_logger(name)

except Exception:  # pragma: no cover - structlog is a declared dependency
    logging.basicConfig(level=logging.INFO, stream=sys.stdout)

    class _FallbackLogger:
        def __init__(self, name: str):
            self._log = logging.getLogger(name)

        def _emit(self, level, event, **kwargs):
            suffix = " ".join(f"{k}={v!r}" for k, v in kwargs.items())
            getattr(self._log, level)(f"{event} {suffix}".strip())

        def info(self, event, **kwargs):
            self._emit("info", event, **kwargs)

        def warning(self, event, **kwargs):
            self._emit("warning", event, **kwargs)

        def error(self, event, **kwargs):
            self._emit("error", event, **kwargs)

        def debug(self, event, **kwargs):
            self._emit("debug", event, **kwargs)

    def get_logger(name: str = "app"):
        return _FallbackLogger(name)
