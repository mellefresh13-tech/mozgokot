"""Аутентификация: Telegram WebApp initData и гостевой режим для локальной разработки."""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import time
from dataclasses import dataclass
from urllib.parse import parse_qsl

from .config import Settings

GUEST_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
AVATAR_COLORS = 8
MAX_INIT_DATA_AGE_SECONDS = 48 * 60 * 60


class AuthError(Exception):
    pass


@dataclass
class Identity:
    id: str
    name: str
    username: str | None
    color: int


def avatar_color(user_id: str) -> int:
    digest = hashlib.sha256(user_id.encode("utf-8")).digest()
    return digest[0] % AVATAR_COLORS


def validate_init_data(init_data: str, bot_token: str, now: float | None = None) -> dict:
    """Проверяет подпись initData по алгоритму Telegram Web Apps."""
    if not bot_token:
        raise AuthError("BOT_TOKEN не настроен")
    if not init_data or len(init_data) > 8192:
        raise AuthError("Некорректные данные Telegram")

    try:
        pairs = parse_qsl(init_data, keep_blank_values=True, strict_parsing=True)
    except ValueError as exc:
        raise AuthError("Некорректная строка initData") from exc

    data: dict[str, str] = {}
    for key, value in pairs:
        if key in data:
            raise AuthError("Повторяющиеся поля initData")
        data[key] = value

    received_hash = data.pop("hash", "")
    if not received_hash:
        raise AuthError("В initData нет подписи")

    check_string = "\n".join(f"{key}={data[key]}" for key in sorted(data))
    secret_key = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
    calculated = hmac.new(secret_key, check_string.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(calculated, received_hash.lower()):
        raise AuthError("Подпись Telegram не совпадает")

    try:
        auth_date = int(data.get("auth_date", "0"))
    except ValueError as exc:
        raise AuthError("Некорректный auth_date") from exc

    current = time.time() if now is None else now
    if auth_date <= 0 or current - auth_date > MAX_INIT_DATA_AGE_SECONDS:
        raise AuthError("Сессия Telegram устарела — перезапустите приложение")
    if auth_date - current > 300:
        raise AuthError("Некорректное время авторизации")

    try:
        user = json.loads(data.get("user", "{}"))
    except json.JSONDecodeError as exc:
        raise AuthError("Некорректные данные пользователя") from exc
    if not isinstance(user, dict) or not isinstance(user.get("id"), int):
        raise AuthError("В initData нет пользователя")
    return user


def _clean_name(value: object, fallback: str) -> str:
    if not isinstance(value, str):
        return fallback
    cleaned = re.sub(r"\s+", " ", "".join(ch for ch in value if ch.isprintable())).strip()
    return cleaned[:24] or fallback


def identity_from_telegram(user: dict) -> Identity:
    user_id = f"tg_{user['id']}"
    first = _clean_name(user.get("first_name"), "")
    last = _clean_name(user.get("last_name"), "")
    full = f"{first} {last}".strip()
    username = user.get("username")
    username = username[:32] if isinstance(username, str) and username else None
    fallback = f"Игрок {str(user['id'])[-4:]}"
    name = full or (username or fallback)
    return Identity(id=user_id, name=name, username=username, color=avatar_color(user_id))


def resolve_identity(
    settings: Settings,
    init_data: str | None = None,
    guest_id: str | None = None,
    player_name: str | None = None,
    now: float | None = None,
) -> Identity:
    """Возвращает пользователя.

    - Если передан initData — всегда проверяем подпись (даже в dev-режиме).
    - Без initData гостевой вход разрешён только вне production.
    """
    init_data = (init_data or "").strip()
    if init_data:
        if not settings.bot_token:
            raise AuthError("BOT_TOKEN не настроен на сервере")
        tg_user = validate_init_data(init_data, settings.bot_token, now=now)
        return identity_from_telegram(tg_user)

    if settings.is_production:
        raise AuthError("Откройте игру через Telegram")

    guest_id = (guest_id or "").strip()
    if not GUEST_RE.match(guest_id):
        raise AuthError("Нужен корректный гостевой идентификатор")

    user_id = f"guest_{guest_id}"
    fallback = f"Гость {hashlib.sha256(guest_id.encode()).hexdigest()[:4].upper()}"
    name = _clean_name(player_name, fallback)
    return Identity(id=user_id, name=name, username=None, color=avatar_color(user_id))


def identity_from_ws_hello(settings: Settings, hello: dict) -> Identity:
    return resolve_identity(
        settings,
        init_data=hello.get("initData"),
        guest_id=hello.get("guestId"),
        player_name=hello.get("playerName"),
    )
