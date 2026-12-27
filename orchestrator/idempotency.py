"""
Idempotency-Key store for write tools (docs/PHASE2_GUARDRAILS.md).

In memory and per process: keys do not survive a restart and are not shared
between workers.
"""

import copy
import hashlib
import json
import logging
import os
import re
import threading
from typing import Any, Callable

logger = logging.getLogger(__name__)

TTL_ENV = "TOOL_IDEMPOTENCY_TTL_S"
DEFAULT_TTL_S = 300.0

_KEY = re.compile(r"[A-Za-z0-9._:-]{8,128}")


class IdempotencyConflict(Exception):
    """The key was already used for a different action."""


def is_valid_key(key: Any) -> bool:
    return isinstance(key, str) and _KEY.fullmatch(key) is not None


def ttl_s() -> float:
    raw = os.getenv(TTL_ENV, "").strip()
    if not raw:
        return DEFAULT_TTL_S
    try:
        value = float(raw)
    except ValueError:
        value = 0.0
    if not 0 < value < float("inf"):
        logger.warning(f"{TTL_ENV} is not a positive number; using {DEFAULT_TTL_S:g}")
        return DEFAULT_TTL_S
    return value


def fingerprint(name: str, slots: dict[str, Any]) -> str:
    """Hash of the action. `slots` must be validated, so that 22.0 equals 22."""
    canonical = json.dumps([name, slots], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


class IdempotencyStore:
    def __init__(self, clock: Callable[[], float]):
        self._clock = clock
        self._lock = threading.Lock()
        # (session_id, key) -> (expires_at, action fingerprint, result)
        self._entries: dict[tuple[str, str], tuple[float, str, Any]] = {}

    def __len__(self) -> int:
        return len(self._entries)

    def run(
        self, session_id: str, key: str, action_fingerprint: str, apply: Callable[[], Any]
    ) -> tuple[Any, bool]:
        """
        Call `apply` once per key and return (result, replayed).

        The lock is held during `apply`, so two simultaneous requests with one key
        cannot both run it. `apply` must therefore be quick. If it raises, nothing
        is stored and the key can be used again.

        Raises:
            IdempotencyConflict: The live key belongs to another action.
        """
        with self._lock:
            now = self._clock()
            for entry_key in [k for k, (expires_at, _, _) in self._entries.items()
                              if expires_at <= now]:
                del self._entries[entry_key]
            entry = self._entries.get((session_id, key))
            if entry:
                if entry[1] != action_fingerprint:
                    raise IdempotencyConflict
                return copy.deepcopy(entry[2]), True
            result = apply()
            self._entries[(session_id, key)] = (
                now + ttl_s(), action_fingerprint, copy.deepcopy(result)
            )
            return result, False

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()
