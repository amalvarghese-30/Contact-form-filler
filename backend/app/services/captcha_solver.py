"""
backend/app/services/captcha_solver.py

Integrates with the NextCaptcha gateway API to solve:
  - Cloudflare Turnstile
  - reCAPTCHA v2 / v3
  - hCaptcha

Usage:
    solver = CaptchaSolver()
    result = await solver.solve_turnstile(
        sitekey="0x4AAAAAA...",
        pageurl="https://example.com/contact",
        action="login",
        min_score=0.7,
    )
    if result.success:
        token = result.token
"""

import asyncio
import logging
import os
from dataclasses import dataclass
from typing import Optional

import httpx
from dotenv import load_dotenv

_BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
_ROOT_DIR = os.path.dirname(_BACKEND_DIR)
for _env_path in (os.path.join(_BACKEND_DIR, ".env"), os.path.join(_ROOT_DIR, ".env")):
    if os.path.exists(_env_path):
        load_dotenv(dotenv_path=_env_path, override=False)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
CAPTCHA_API_BASE = os.getenv(
    "CAPTCHA_API_BASE",
    "https://tools.candiddigital.in/api-hub/api/gateway.php",
)
CAPTCHA_ENDPOINT_ID = os.getenv("CAPTCHA_ENDPOINT_ID", "de7fd49115b7")
CAPTCHA_API_KEY = os.getenv("CAPTCHA_API_KEY", "")
CAPTCHA_SOLVE_TIMEOUT_SEC = int(os.getenv("CAPTCHA_SOLVE_TIMEOUT_SEC", "120"))
CAPTCHA_POLL_INTERVAL_SEC = float(os.getenv("CAPTCHA_POLL_INTERVAL_SEC", "3"))


@dataclass
class CaptchaSolveResult:
    success: bool
    status: str
    token: Optional[str] = None
    service: Optional[str] = None
    response_time_ms: Optional[int] = None
    error: Optional[str] = None


class CaptchaSolver:
    """Async client for the NextCaptcha gateway."""

    def __init__(
        self,
        api_key: str = CAPTCHA_API_KEY,
        base_url: str = CAPTCHA_API_BASE,
        endpoint_id: str = CAPTCHA_ENDPOINT_ID,
        timeout_sec: int = CAPTCHA_SOLVE_TIMEOUT_SEC,
    ):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.endpoint_id = endpoint_id
        self.timeout_sec = timeout_sec

    def _headers(self) -> dict:
        return {
            "Authorization": self.api_key,
            "Content-Type": "application/json",
        }

    def _url(self) -> str:
        return f"{self.base_url}?endpoint={self.endpoint_id}"

    async def solve(
        self,
        captcha_type: str,
        sitekey: str,
        pageurl: str,
        action: str = "login",
        min_score: float = 0.7,
    ) -> CaptchaSolveResult:
        """
        Generic solver. `captcha_type` must be one of:
          'turnstile', 'recaptcha', 'recaptcha_v3', 'hcaptcha'
        """
        payload = {
            "captcha_type": captcha_type,
            "sitekey": sitekey,
            "pageurl": pageurl,
            "action": action,
            "min_score": min_score,
        }

        if not self.api_key:
            return CaptchaSolveResult(
                success=False,
                status="configuration_error",
                error="CAPTCHA_API_KEY is not configured",
            )
        if not self.endpoint_id:
            return CaptchaSolveResult(
                success=False,
                status="configuration_error",
                error="CAPTCHA_ENDPOINT_ID is not configured",
            )

        deadline = asyncio.get_event_loop().time() + self.timeout_sec
        last_error: Optional[str] = None

        while asyncio.get_event_loop().time() < deadline:
            try:
                async with httpx.AsyncClient(timeout=30.0) as client:
                    resp = await client.post(
                        self._url(),
                        headers=self._headers(),
                        json=payload,
                    )
                    status_code = getattr(resp, "status_code", 200)
                    if 400 <= status_code < 500:
                        err_body = (getattr(resp, "text", "") or "")[:300]
                        logger.warning(
                            "[CAPTCHA] client error %s for payload=%s body=%s",
                            status_code,
                            payload,
                            err_body,
                        )
                        return CaptchaSolveResult(
                            success=False,
                            status="failed",
                            error=f"HTTP {status_code}: {err_body}",
                        )
                    resp.raise_for_status()
                    data = resp.json()
                logger.info(
                    "[CAPTCHA] type=%s status=%s service=%s",
                    captcha_type,
                    data.get("status"),
                    data.get("service"),
                )

                token = data.get("solution_token") or data.get("token")
                if data.get("success") and (data.get("status") in (None, "solved")) and token:
                    return CaptchaSolveResult(
                        success=True,
                        status=data.get("status") or "solved",
                        token=token,
                        service=data.get("service"),
                        response_time_ms=data.get("response_time_ms"),
                    )

                # Not yet solved — gateway may return "processing"
                if data.get("status") in ("processing", "pending", "queued"):
                    last_error = f"pending: {data.get('status')}"
                    await asyncio.sleep(CAPTCHA_POLL_INTERVAL_SEC)
                    continue

                # Explicit failure
                return CaptchaSolveResult(
                    success=False,
                    status=data.get("status", "failed"),
                    error=data.get("error") or data.get("message") or str(data),
                )

            except Exception as exc:  # noqa: BLE001
                last_error = str(exc)
                logger.warning("[CAPTCHA] request error: %s", exc)
                await asyncio.sleep(CAPTCHA_POLL_INTERVAL_SEC)

        return CaptchaSolveResult(
            success=False,
            status="timeout",
            error=last_error or "solver timeout",
        )

    async def solve_turnstile(
        self, sitekey: str, pageurl: str, action: str = "login", min_score: float = 0.7
    ) -> CaptchaSolveResult:
        return await self.solve("turnstile", sitekey, pageurl, action, min_score)

    async def solve_recaptcha_v2(
        self, sitekey: str, pageurl: str
    ) -> CaptchaSolveResult:
        return await self.solve("recaptcha", sitekey, pageurl)

    async def solve_recaptcha_v3(
        self, sitekey: str, pageurl: str, action: str = "login", min_score: float = 0.7
    ) -> CaptchaSolveResult:
        return await self.solve("recaptcha_v3", sitekey, pageurl, action, min_score)

    async def solve_hcaptcha(self, sitekey: str, pageurl: str) -> CaptchaSolveResult:
        return await self.solve("hcaptcha", sitekey, pageurl)