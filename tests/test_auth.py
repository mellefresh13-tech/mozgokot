"""Проверка подписи Telegram initData и гостевого доступа."""
from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from app.auth import AuthError, identity_from_telegram, validate_init_data
from app.main import create_app
from tests.conftest import BOT_TOKEN, guest_headers, make_init_data

USER = {"id": 424242, "first_name": "  Иван ", "last_name": "Петров", "username": "ivan_p"}


def test_valid_init_data_returns_user():
    raw = make_init_data(USER)
    user = validate_init_data(raw, BOT_TOKEN)
    assert user["id"] == 424242
    assert user["first_name"] == "  Иван "


def test_signature_tampering_and_foreign_token_rejected():
    raw = make_init_data(USER)
    with pytest.raises(AuthError):
        validate_init_data(raw.replace("424242", "424243"), BOT_TOKEN)
    with pytest.raises(AuthError):
        validate_init_data(raw, "999999:OTHER-TOKEN")


def test_expired_and_future_auth_date_rejected():
    old = make_init_data(USER, auth_date=int(time.time()) - 49 * 3600)
    with pytest.raises(AuthError, match="устарела"):
        validate_init_data(old, BOT_TOKEN)

    future = make_init_data(USER, auth_date=int(time.time()) + 3600)
    with pytest.raises(AuthError, match="время"):
        validate_init_data(future, BOT_TOKEN)

    fresh = make_init_data(USER, auth_date=int(time.time()) - 3600)
    assert validate_init_data(fresh, BOT_TOKEN)["id"] == 424242


def test_missing_hash_garbage_and_empty_token():
    with pytest.raises(AuthError):
        validate_init_data("user=%7B%7D&auth_date=1", BOT_TOKEN)
    with pytest.raises(AuthError):
        validate_init_data("", BOT_TOKEN)
    with pytest.raises(AuthError):
        validate_init_data("not-a-query", BOT_TOKEN)
    with pytest.raises(AuthError):
        validate_init_data(make_init_data(USER), "")


def test_identity_from_telegram_limits_and_fallbacks():
    ident = identity_from_telegram({"id": 99, "first_name": "Анна", "last_name": "Мария", "username": "anna"})
    assert ident.id == "tg_99"
    assert ident.name == "Анна Мария"
    assert ident.username == "anna"
    assert 0 <= ident.color < 8

    long_name = identity_from_telegram({"id": 100, "first_name": "х" * 80})
    assert len(long_name.name) <= 24

    no_name = identity_from_telegram({"id": 123456, "username": "nick"})
    assert no_name.name == "nick"

    anon = identity_from_telegram({"id": 123456})
    assert anon.name == "Игрок 3456"


def test_api_accepts_signed_init_data(client):
    headers = {"X-Telegram-Init-Data": make_init_data(USER)}
    response = client.get("/api/me", headers=headers)
    assert response.status_code == 200
    user = response.json()["user"]
    assert user["id"] == "tg_424242"
    assert user["name"] == "Иван Петров"
    assert user["username"] == "ivan_p"
    assert user["level"] == 1
    assert user["xp"] == 0
    assert len(user["achievements"]) == 8
    assert all(not a["unlocked"] for a in user["achievements"])
    assert user["recent_games"] == []


def test_api_rejects_bad_and_missing_credentials_in_dev(client):
    assert client.get("/api/me").status_code == 401

    response = client.get("/api/me", headers=guest_headers("short"))
    assert response.status_code == 401

    tampered = make_init_data(USER).replace("424242", "424243")
    response = client.get("/api/me", headers={"X-Telegram-Init-Data": tampered})
    assert response.status_code == 401

    expired = make_init_data(USER, auth_date=int(time.time()) - 72 * 3600)
    response = client.get("/api/me", headers={"X-Telegram-Init-Data": expired})
    assert response.status_code == 401


def test_guest_identity_is_stable_and_uses_player_name(client):
    headers = {**guest_headers("guest_alpha_1"), "X-Player-Name": "  Super   Cat  "}
    first = client.get("/api/me", headers=headers).json()["user"]
    assert first["id"] == "guest_guest_alpha_1"
    assert first["name"] == "Super Cat"

    second = client.get("/api/me", headers=guest_headers("guest_alpha_1")).json()["user"]
    assert second["id"] == first["id"]
    assert second["name"].startswith("Гость ")
    assert all(a["unlocked"] is False for a in second["achievements"])


def test_production_requires_telegram_and_accepts_valid_init_data(make_settings):
    production = make_settings(quiz_env="production")
    app = create_app(production)
    with TestClient(app) as prod_client:
        assert prod_client.get("/api/me", headers=guest_headers("guest_test_0001")).status_code == 401
        ok = prod_client.get("/api/me", headers={"X-Telegram-Init-Data": make_init_data(USER)})
        assert ok.status_code == 200
        assert ok.json()["user"]["id"] == "tg_424242"
        assert prod_client.get("/api/config").json()["dev_mode"] is False


def test_config_endpoint(client):
    data = client.get("/api/config").json()
    assert data["question_count"] == 13919
    assert data["by_difficulty"] == {"1": 5156, "2": 5884, "3": 2879}
    assert data["duel"]["questions"] == 7
    assert data["duel"]["question_time_ms"] == 1500
    assert data["duel"]["grace_ms"] == 300
    assert data["duel"]["countdown_ms"] == 80
    assert data["duel"]["reveal_ms"] == 80
    assert client.get("/healthz").json()["ok"] is True
