"""Общие фикстуры тестов: быстрое приложение с короткими таймингами дуэли."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402

BOT_TOKEN = "123456:TEST-TOKEN"


def make_init_data(user: dict, *, token: str = BOT_TOKEN, auth_date: int | None = None, **extra) -> str:
    """Собирает и подписывает initData так же, как Telegram WebApp."""
    import hashlib
    import hmac
    from urllib.parse import urlencode

    data = {
        "auth_date": str(int(time.time()) if auth_date is None else auth_date),
        "query_id": "AAHdF6IQAAAAAN0XohDhrOrc",
        "user": json.dumps(user, separators=(",", ":"), ensure_ascii=False),
        **extra,
    }
    check_string = "\n".join(f"{key}={data[key]}" for key in sorted(data))
    secret = hmac.new(b"WebAppData", token.encode("utf-8"), hashlib.sha256).digest()
    data["hash"] = hmac.new(secret, check_string.encode("utf-8"), hashlib.sha256).hexdigest()
    return urlencode(data)


@pytest.fixture
def make_settings(tmp_path):
    def _make(**overrides) -> Settings:
        values = dict(
            bot_token=BOT_TOKEN,
            bot_username="mozgokot_test_bot",
            public_url="",
            quiz_env="test",
            db_path=tmp_path / "test.sqlite3",
            questions_path=ROOT / "data" / "questions.json",
            enable_bot=False,
            log_level="WARNING",
            solo_grace_ms=0,
            duel_countdown_ms=80,
            duel_reveal_ms=80,
            duel_question_ms=1500,
            duel_grace_ms=300,
        )
        values.update(overrides)
        return Settings(**values)

    return _make


@pytest.fixture
def settings(make_settings):
    return make_settings()


@pytest.fixture
def client(settings):
    app = create_app(settings)
    with TestClient(app) as test_client:
        yield test_client


def guest_headers(guest_id: str = "guest_test_0001") -> dict[str, str]:
    return {"X-Guest-Id": guest_id}
