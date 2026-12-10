"""Calls to external services with retries for transient failures.

Transient API and network failures are retried. The number of retries and the backoff are
set under services in config/pipeline.yaml.
"""

import time
from typing import Callable, TypeVar

import requests

from common.config import load_config

T = TypeVar("T")

TRANSIENT_STATUS = {408, 409, 425, 429, 500, 502, 503, 504}
TRANSIENT_NAMES = ("Timeout", "Connection", "RateLimit", "ServiceUnavailable", "InternalServer")
UNAVAILABLE_MODEL = ("not found", "no longer available", "deprecated", "retired", "does not exist",
                     "invalid model", "unknown model")


def _status(error: Exception) -> int | None:
    response = getattr(error, "response", None)
    for status in (getattr(error, "status_code", None), getattr(error, "code", None),
                   getattr(response, "status_code", None)):
        if isinstance(status, int):
            return status
    return None


def is_transient(error: Exception) -> bool:
    """Return True for rate limits, server errors, timeouts and dropped connections."""
    if _status(error) in TRANSIENT_STATUS:
        return True
    return any(name in type(error).__name__ for name in TRANSIENT_NAMES)


def unavailable_model(error: Exception, model: str, setting: str) -> Exception | None:
    """Return a clear error when a provider no longer serves a configured model, else None."""
    message = str(error).casefold()
    if _status(error) == 404 or any(phrase in message for phrase in UNAVAILABLE_MODEL):
        return RuntimeError(f"The provider did not accept the model {model!r} ({error}). "
                            f"Set {setting} in config/pipeline.yaml to a current model; "
                            f"see Models in README.md.")
    return None


def call_model(call: Callable[[], T], model: str, setting: str) -> T:
    """Run a model call with retries, explaining a retired or unknown model."""
    try:
        return with_retries(call)
    except Exception as error:
        explained = unavailable_model(error, model, setting)
        if explained is None:
            raise
        raise explained from error


def with_retries(call: Callable[[], T]) -> T:
    """Run call, retrying transient failures with exponential backoff."""
    settings = load_config()["services"]
    attempts = settings["retries"] + 1
    for attempt in range(attempts):
        try:
            return call()
        except Exception as error:
            if attempt == attempts - 1 or not is_transient(error):
                raise
            time.sleep(settings["backoff_seconds"] * 2 ** attempt)
    raise AssertionError("unreachable")


def get_json(url: str, params: dict | None = None, headers: dict | None = None) -> dict | None:
    """GET a JSON resource. Returns None when the resource does not exist (HTTP 404)."""
    timeout = load_config()["services"]["timeout_seconds"]

    def call():
        response = requests.get(url, params=params, headers=headers, timeout=timeout)
        if response.status_code == 404:
            return None
        response.raise_for_status()
        return response.json()

    return with_retries(call)
