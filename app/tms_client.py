from __future__ import annotations

import asyncio
import hashlib
import json
import random
import time
from collections import deque
from typing import Any, AsyncIterator

import httpx


class TMSError(Exception):
    """Raised when a TMS API call fails after retries."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class RateLimiter:
    """Sliding-window rate limiter (default 30 requests per 60 seconds)."""

    def __init__(self, max_requests: int = 30, window_seconds: float = 60.0) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._timestamps: deque[float] = deque()
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        async with self._lock:
            now = time.monotonic()
            while self._timestamps and now - self._timestamps[0] >= self.window_seconds:
                self._timestamps.popleft()
            if len(self._timestamps) >= self.max_requests:
                sleep_for = self.window_seconds - (now - self._timestamps[0]) + 0.05
                if sleep_for > 0:
                    await asyncio.sleep(sleep_for)
                now = time.monotonic()
                while self._timestamps and now - self._timestamps[0] >= self.window_seconds:
                    self._timestamps.popleft()
            self._timestamps.append(time.monotonic())


def make_idempotency_key(awb: str, action: str, payload: dict[str, Any]) -> str:
    """Generate a deterministic Idempotency-Key for a TMS write operation."""
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(f"{awb}:{action}:{canonical}".encode("utf-8")).hexdigest()[:24]
    return f"dlv-{awb}-{action}-{digest}"


class TMSClient:
    """Async client for the Dellivery TMS API with rate limiting, retries, and idempotency."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        *,
        max_rpm: int = 28,
        max_retries: int = 5,
        timeout: float = 15.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.max_retries = max_retries
        self.rate_limiter = RateLimiter(max_requests=max_rpm, window_seconds=60.0)
        self._client = httpx.AsyncClient(
            base_url=self.base_url,
            timeout=timeout,
            transport=transport,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
        )

    async def close(self) -> None:
        await self._client.aclose()

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        headers: dict[str, str] = {}
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key

        last_exc: Exception | None = None
        for attempt in range(self.max_retries + 1):
            await self.rate_limiter.acquire()
            try:
                resp = await self._client.request(
                    method, path, params=params, json=json_body, headers=headers
                )
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_exc = exc
                if attempt == self.max_retries:
                    raise TMSError(f"TMS transport error after retries: {exc}") from exc
                await asyncio.sleep(self._backoff(attempt))
                continue

            if resp.status_code == 429:
                retry_after = float(resp.headers.get("Retry-After", "2"))
                if attempt == self.max_retries:
                    raise TMSError("TMS rate limited (429)", status_code=429)
                await asyncio.sleep(retry_after + random.uniform(0.05, 0.3))
                continue

            if resp.status_code >= 500:
                if attempt == self.max_retries:
                    raise TMSError(
                        f"TMS 5xx error ({resp.status_code}): {resp.text}",
                        status_code=resp.status_code,
                    )
                await asyncio.sleep(self._backoff(attempt))
                continue

            if resp.status_code >= 400:
                raise TMSError(
                    f"TMS client error ({resp.status_code}): {resp.text}",
                    status_code=resp.status_code,
                )

            if not resp.content:
                return {"ok": True}
            return resp.json()

        raise TMSError(f"TMS request failed: {last_exc}")

    @staticmethod
    def _backoff(attempt: int) -> float:
        return min(8.0, (0.4 * (2**attempt)) + random.uniform(0.05, 0.25))

    async def list_ndrs(
        self, status: str = "open", page: int = 1, per_page: int = 50
    ) -> dict[str, Any]:
        return await self._request(
            "GET", "/v1/ndr", params={"status": status, "page": page, "per_page": per_page}
        )

    async def iter_all_ndrs(self, status: str = "open", per_page: int = 50) -> AsyncIterator[dict[str, Any]]:
        page: int | None = 1
        while page is not None:
            data = await self.list_ndrs(status=status, page=page, per_page=per_page)
            items = data.get("items") or data.get("data") or []
            for item in items:
                yield item
            page = data.get("next_page")

    async def get_ndr_by_awb(self, awb: str) -> dict[str, Any] | None:
        data = await self._request("GET", "/v1/ndr", params={"awb": awb})
        items = data.get("items") or data.get("data") or []
        if items:
            return items[0]
        if "awb" in data:
            return data
        return None

    async def get_shipment(self, awb: str) -> dict[str, Any]:
        return await self._request("GET", f"/v1/shipments/{awb}")

    async def check_pincode(self, pincode: str) -> dict[str, Any]:
        return await self._request("GET", f"/v1/pincodes/{pincode}")

    async def schedule_reattempt(
        self, awb: str, date_str: str, slot: str, note: str = ""
    ) -> dict[str, Any]:
        payload = {"date": date_str, "slot": slot, "note": note}
        key = make_idempotency_key(awb, "reattempt", payload)
        return await self._request(
            "POST", f"/v1/shipments/{awb}/reattempt", json_body=payload, idempotency_key=key
        )

    async def update_address(
        self, awb: str, line1: str, landmark: str, city: str, pincode: str
    ) -> dict[str, Any]:
        payload = {
            "line1": line1,
            "landmark": landmark,
            "city": city,
            "pincode": pincode,
        }
        key = make_idempotency_key(awb, "address", payload)
        return await self._request(
            "POST", f"/v1/shipments/{awb}/address", json_body=payload, idempotency_key=key
        )

    async def switch_to_prepaid(self, awb: str) -> dict[str, Any]:
        payload = {"mode": "prepaid"}
        key = make_idempotency_key(awb, "payment-mode", payload)
        return await self._request(
            "POST", f"/v1/shipments/{awb}/payment-mode", json_body=payload, idempotency_key=key
        )

    async def confirm_rto(self, awb: str, reason: str) -> dict[str, Any]:
        payload = {"reason": reason}
        key = make_idempotency_key(awb, "rto", payload)
        return await self._request(
            "POST", f"/v1/shipments/{awb}/rto", json_body=payload, idempotency_key=key
        )

    async def opt_out(self, awb: str) -> dict[str, Any]:
        payload: dict[str, Any] = {}
        key = make_idempotency_key(awb, "opt-out", payload)
        return await self._request(
            "POST", f"/v1/shipments/{awb}/opt-out", json_body=payload, idempotency_key=key
        )

    async def register_webhook(self, url: str) -> dict[str, Any]:
        return await self._request("POST", "/v1/webhooks", json_body={"url": url})
