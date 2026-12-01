"""
API-key authentication via the ``X-API-Key`` header.

``MATCHER_API_KEYS`` empty means auth is off (local mode). Keys are compared
in constant time and never logged; downstream code (rate limiter, logs) only
sees a short SHA-256 fingerprint of the key.
"""

import hashlib
import hmac
from typing import Iterable, Optional

from fastapi.security import APIKeyHeader

API_KEY_HEADER = "X-API-Key"
api_key_header = APIKeyHeader(name=API_KEY_HEADER, auto_error=False,
                              description="Required when the server sets MATCHER_API_KEYS.")


def key_fingerprint(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:12]


class ApiKeyAuth:
    def __init__(self, keys: Iterable[str]):
        self._keys = [k.strip().encode("utf-8") for k in keys if k and k.strip()]

    @property
    def enabled(self) -> bool:
        return bool(self._keys)

    def identify(self, presented: Optional[str]) -> Optional[str]:
        """Fingerprint of the presented key if it is valid, else ``None``."""
        if not presented:
            return None
        candidate = presented.strip().encode("utf-8")
        valid = False
        for k in self._keys:  # check every key so timing doesn't reveal which one matched
            valid |= hmac.compare_digest(k, candidate)
        return key_fingerprint(presented.strip()) if valid else None
