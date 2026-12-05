import pytest

from app.services.captcha_solver import CaptchaSolver


class FakeResponse:
    def __init__(self, data):
        self.data = data

    def raise_for_status(self):
        return None

    def json(self):
        return self.data


class FakeAsyncClient:
    response_data = {}

    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, traceback):
        return None

    async def post(self, *args, **kwargs):
        return FakeResponse(self.response_data)


@pytest.mark.asyncio
async def test_solve_turnstile_success(monkeypatch):
    FakeAsyncClient.response_data = {
        "success": True,
        "status": "solved",
        "service": "NextCaptcha",
        "token": "test-turnstile-token",
        "response_time_ms": 840,
    }
    monkeypatch.setattr("app.services.captcha_solver.httpx.AsyncClient", FakeAsyncClient)

    solver = CaptchaSolver(
        api_key="test-key",
        base_url="https://captcha.example/api",
        endpoint_id="test-endpoint",
        timeout_sec=1,
    )
    result = await solver.solve_turnstile(
        sitekey="test-sitekey",
        pageurl="https://example.com/contact",
    )

    assert result.success is True
    assert result.status == "solved"
    assert result.token == "test-turnstile-token"


@pytest.mark.asyncio
async def test_solve_requires_api_key():
    solver = CaptchaSolver(api_key="", endpoint_id="test-endpoint")

    result = await solver.solve_turnstile(
        sitekey="test-sitekey",
        pageurl="https://example.com/contact",
    )

    assert result.success is False
    assert result.status == "configuration_error"
    assert "CAPTCHA_API_KEY" in (result.error or "")


@pytest.mark.asyncio
async def test_solve_requires_endpoint_id():
    solver = CaptchaSolver(api_key="test-key", endpoint_id="")

    result = await solver.solve_hcaptcha(
        sitekey="test-sitekey",
        pageurl="https://example.com/contact",
    )

    assert result.success is False
    assert result.status == "configuration_error"
