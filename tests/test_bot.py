"""Вебхук Telegram-бота, настройка Mini App и PUBLIC_URL на Render."""
from __future__ import annotations

import asyncio
import json

from fastapi.testclient import TestClient

from app.bot import TelegramBot
from app.config import load_settings
from app.main import create_app
from app.questions import QuestionBank
from tests.conftest import ROOT


class _StubBot:
    webhook_secret = "secret-123"

    def __init__(self) -> None:
        self.updates: list[object] = []

    async def handle_update(self, update: object) -> None:
        self.updates.append(update)


def test_webhook_requires_secret_and_handles_update(settings):
    app = create_app(settings)
    with TestClient(app) as client:
        stub = _StubBot()
        client.app.state.bot = stub

        url = "/telegram/webhook"
        assert client.post(url, json={"update_id": 1}).status_code == 403
        assert client.post(url, json={"update_id": 1}, headers={"X-Telegram-Bot-Api-Secret-Token": "wrong"}).status_code == 403

        update = {"update_id": 7, "message": {"chat": {"id": 1}, "text": "/help"}}
        ok = client.post(url, json=update, headers={"X-Telegram-Bot-Api-Secret-Token": "secret-123"})
        assert ok.status_code == 200 and ok.json() == {"ok": True}
        assert stub.updates == [update]


def test_webhook_disabled_without_bot(settings):
    app = create_app(settings)
    with TestClient(app) as client:
        assert client.post("/telegram/webhook", json={}).status_code == 404


def test_setup_registers_webhook_and_menu(settings):
    bank = QuestionBank(ROOT / "data" / "questions.json")
    calls: list[tuple[str, dict]] = []

    async def fake_api(method: str, **params):
        calls.append((method, params))
        if method == "getMe":
            return {"username": "mozgokot_test_bot"}
        return True

    async def run() -> TelegramBot:
        local = TelegramBot(settings, bank)
        local.api = fake_api  # type: ignore[method-assign]
        try:
            assert await local.setup() is False
            assert not [c for c in calls if c[0] == "setWebhook"]

            settings.public_url = "https://mozgokot.onrender.com"
            assert await local.setup() is True
        finally:
            await local._client.aclose()
        return local

    local = asyncio.run(run())

    webhook = [c for c in calls if c[0] == "setWebhook"]
    assert len(webhook) == 1
    params = webhook[0][1]
    assert params["url"] == "https://mozgokot.onrender.com/telegram/webhook"
    assert params["secret_token"] == local.webhook_secret
    assert params["allowed_updates"] == ["message"]
    menu = [c for c in calls if c[0] == "setChatMenuButton"]
    assert menu and json.loads(menu[0][1]["menu_button"])["web_app"]["url"] == "https://mozgokot.onrender.com"


def test_public_url_falls_back_to_render_external_url(tmp_path, monkeypatch):
    monkeypatch.delenv("PUBLIC_URL", raising=False)
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://mozgokot.onrender.com/")
    loaded = load_settings(env_file=tmp_path / "missing.env")
    assert loaded.public_url == "https://mozgokot.onrender.com"

    monkeypatch.setenv("PUBLIC_URL", "https://custom.example/")
    loaded = load_settings(env_file=tmp_path / "missing.env")
    assert loaded.public_url == "https://custom.example"
