"""Bounded retries for *read-only* Databricks queries during warehouse cold starts.

Do not use this for INSERT/DDL: a lost response after a successful write makes
blind retries unsafe (duplicate events). Keep the classifier deliberately narrow.
"""
import logging
import time

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 3
RETRY_DELAYS = (0.35, 0.9)
TRANSIENT_MARKERS = (
    "cannot create the resource",
    "warehouse is starting",
    "warehouse is stopped",
    "warehouse is not running",
)


def is_transient_warehouse_error(exc: Exception) -> bool:
    """Only retry known warehouse provisioning errors; not auth or query bugs."""
    text = str(exc).casefold()
    return any(marker in text for marker in TRANSIENT_MARKERS)


def retry_read_only(read, *, sleeper=time.sleep):
    """Run a side-effect-free SQL read with a strictly bounded retry budget."""
    for attempt in range(MAX_ATTEMPTS):
        try:
            return read()
        except Exception as exc:
            if attempt == MAX_ATTEMPTS - 1 or not is_transient_warehouse_error(exc):
                raise
            # No exception message: it may contain provider connection details.
            logger.warning("Transient Databricks read failure; retrying attempt %d/%d",
                           attempt + 2, MAX_ATTEMPTS)
            sleeper(RETRY_DELAYS[attempt])
    raise AssertionError("unreachable")
