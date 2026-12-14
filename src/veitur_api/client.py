"""HTTP client for Veitur API v1 (meter data).

See CLAUDE.md for the verified API behaviour this is built on.
"""

from __future__ import annotations

import os
from datetime import date, datetime
from typing import Any

import httpx

BASE_URL = "https://api.veitur.is"

# info and reading-history answer in ~2 s.
DEFAULT_TIMEOUT = 30.0
# usage-series currently hangs ~100 s server-side and returns 500 (see CLAUDE.md),
# so it gets a timeout comfortably above that.
USAGE_SERIES_TIMEOUT = 150.0

DateLike = date | datetime | str


class VeiturAPIError(Exception):
    """Non-success response from the Veitur API."""

    def __init__(self, status_code: int, message: str):
        super().__init__(f"HTTP {status_code}: {message}")
        self.status_code = status_code


class VeiturAuthError(VeiturAPIError):
    """401: key is invalid/expired or the Authorization header is malformed."""


def format_date(value: DateLike) -> str:
    """Format as yyyy-MM-dd (or yyyy-MM-dd HH:mm when a time is given)."""
    if isinstance(value, str):
        return value
    if isinstance(value, datetime):
        if value.hour or value.minute:
            return value.strftime("%Y-%m-%d %H:%M")
        return value.strftime("%Y-%m-%d")
    return value.strftime("%Y-%m-%d")


class VeiturClient:
    """Thin wrapper around the three /api/meter endpoints.

    The key is read from the VEITUR_KEY env var unless passed explicitly.
    The Authorization header is never logged or included in error messages.
    """

    def __init__(
        self,
        api_key: str | None = None,
        *,
        base_url: str = BASE_URL,
        timeout: float = DEFAULT_TIMEOUT,
        transport: httpx.BaseTransport | None = None,
    ):
        key = (api_key or os.environ.get("VEITUR_KEY", "")).strip()
        if not key:
            raise ValueError(
                "No API key. Set VEITUR_KEY in the environment or in a .env file."
            )
        # Tolerate a key pasted with its prefix; the API needs exactly "bearer <key>".
        if key.lower().startswith("bearer "):
            key = key[7:].strip()

        self._http = httpx.Client(
            base_url=base_url,
            timeout=timeout,
            transport=transport,
            headers={"Authorization": f"bearer {key}", "Accept": "application/json"},
        )

    def __enter__(self) -> VeiturClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def close(self) -> None:
        self._http.close()

    def _get(self, path: str, params: dict[str, str], timeout: float | None = None) -> Any:
        kwargs: dict[str, Any] = {"params": params}
        if timeout is not None:
            kwargs["timeout"] = timeout
        resp = self._http.get(path, **kwargs)
        if resp.status_code == 401:
            raise VeiturAuthError(401, "Unauthorized - check that VEITUR_KEY is valid and not expired")
        if resp.status_code == 400:
            raise VeiturAPIError(400, f"Bad request - invalid dates? {resp.text[:300]}")
        if resp.is_error:
            raise VeiturAPIError(resp.status_code, resp.text[:300] or resp.reason_phrase)
        return resp.json()

    def meter_info(self, date_from: DateLike, date_to: DateLike) -> list[dict[str, Any]]:
        """Meters active in the period for the key's owner."""
        return self._get(
            "/api/meter/info",
            {"DateFrom": format_date(date_from), "DateTo": format_date(date_to)},
        )

    def reading_history(
        self, permanent_number: str | int, date_from: DateLike, date_to: DateLike
    ) -> dict[str, Any]:
        """Meter reading history (álestrasaga) for one meter."""
        return self._get(
            "/api/meter/reading-history",
            {
                "PermanentNumber": str(permanent_number),
                "DateFrom": format_date(date_from),
                "DateTo": format_date(date_to),
            },
        )

    def usage_series(
        self,
        permanent_number: str | int,
        date_from: DateLike,
        date_to: DateLike,
        *,
        timeout: float = USAGE_SERIES_TIMEOUT,
    ) -> dict[str, Any]:
        """Usage time series (tímaraðir). Timestamps are interval END times.

        Known broken server-side as of 2026-11-05 (HTTP 500 after ~100 s).
        Callers should treat this as optional and not retry aggressively.
        """
        return self._get(
            "/api/meter/usage-series",
            {
                "PermanentNumber": str(permanent_number),
                "DateFrom": format_date(date_from),
                "DateTo": format_date(date_to),
            },
            timeout=timeout,
        )
