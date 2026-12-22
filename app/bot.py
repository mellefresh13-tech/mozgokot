"""Telegram-бот: точка входа в Mini App, вебхук (на HTTPS-хостинге) и long polling (локально)."""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re

import httpx

from .config import Settings
from .questions import QuestionBank

logger = logging.getLogger("mozgokot.bot")
ROOM_PAYLOAD_RE = re.compile(r"^room_([A-Z0-9]{6})$")


class TelegramBot:
    def __init__(self, settings: Settings, bank: QuestionBank) -> None:
        self.settings = settings
        self.bank = bank
        self._client = httpx.AsyncClient(
            base_url=f"https://api.telegram.org/bot{settings.bot_token}/",
            timeout=httpx.Timeout(40.0, connect=10.0),
        )
        self._task: asyncio.Task | None = None
        self._stop = asyncio.Event()
        self._offset: int | None = None
        self._username = settings.bot_username
        # Секрет проверки вебхука стабилен для токена: переживает перезапуски процесса.
        self.webhook_secret = hashlib.sha256(
            f"mozgokot-webhook:{settings.bot_token}".encode("utf-8")
        ).hexdigest()[:48]

    async def api(self, method: str, **params) -> object:
        response = await self._client.post(method, json=params)
        try:
            payload = response.json()
        except ValueError as exc:
            raise RuntimeError(f"Telegram API {method}: некорректный ответ") from exc
        if not payload.get("ok"):
            raise RuntimeError(f"Telegram API {method}: {payload.get('description', 'ошибка')}")
        return payload.get("result")

    async def setup(self) -> bool:
        """Регистрирует команды и кнопку меню. Возвращает True, если Mini App настроен."""
        me = await self.api("getMe")
        if isinstance(me, dict) and me.get("username"):
            self._username = str(me["username"])
            self.settings.bot_username = self._username

        await self.api(
            "setMyCommands",
            commands=[
                {"command": "start", "description": "Открыть викторину «МозгоКот»"},
                {"command": "duel", "description": "Сыграть дуэль с другом"},
                {"command": "help", "description": "Правила и режимы"},
            ],
        )

        if not self.settings.public_url or not self.settings.public_url.startswith("https://"):
            logger.warning("PUBLIC_URL не задан или не HTTPS — кнопка меню и Mini App не настроены")
            return False

        await self.api("setMyShortDescription", short_description="Викторина с котом: спринт, лестница и дуэли")
        await self.api(
            "setMyDescription",
            description=(
                "МозгоКот — викторина на эрудицию. Отвечайте на вопросы на скорость, "
                "поднимайтесь по лестнице сложности и вызывайте друзей на дуэль."
            ),
        )
        await self.api(
            "setChatMenuButton",
            menu_button=json.dumps(
                {"type": "web_app", "text": "Играть", "web_app": {"url": self.settings.public_url}}
            ),
        )
        # На хостинге с HTTPS работает вебхук: Telegram сам будит заснувший бесплатный сервис.
        await self.api(
            "setWebhook",
            url=f"{self.settings.public_url}/telegram/webhook",
            secret_token=self.webhook_secret,
            allowed_updates=["message"],
            drop_pending_updates=False,
        )
        logger.info("Mini App настроен: %s (режим вебхука)", self.settings.webapp_link or self.settings.public_url)
        return True

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._run(), name="telegram-bot")

    async def stop(self) -> None:
        self._stop.set()
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
        await self._client.aclose()

    def _hide(self, value: object) -> str:
        """Прячет токен бота в текстах ошибок (URL запросов содержат токен)."""
        text = str(value)
        if self.settings.bot_token:
            text = text.replace(self.settings.bot_token, "***")
        return text

    async def _run(self) -> None:
        try:
            try:
                configured = await self.setup()
            except Exception as exc:  # noqa: BLE001
                logger.warning("Не удалось настроить бота: %s", self._hide(exc))
                configured = False
            if configured:
                # Вебхук зарегистрирован: входящие обновления приходят на /telegram/webhook.
                return
            logger.warning("Бот работает в режиме long polling (PUBLIC_URL не задан или настройка не удалась)")
            try:
                await self.api("deleteWebhook", drop_pending_updates=False)
            except Exception as exc:  # noqa: BLE001
                logger.warning("Не удалось снять вебхук перед long polling: %s", self._hide(exc))

            while not self._stop.is_set():
                try:
                    params: dict = {"timeout": 25, "allowed_updates": ["message"]}
                    if self._offset is not None:
                        params["offset"] = self._offset
                    updates = await self.api("getUpdates", **params)
                    if not isinstance(updates, list):
                        continue
                    for update in updates:
                        if isinstance(update, dict) and isinstance(update.get("update_id"), int):
                            self._offset = update["update_id"] + 1
                        await self.handle_update(update)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Сбой long polling: %s", self._hide(exc))
                    try:
                        await asyncio.wait_for(self._stop.wait(), timeout=3)
                    except asyncio.TimeoutError:
                        pass
        except asyncio.CancelledError:
            return

    async def handle_update(self, update: object) -> None:
        """Обработка одного обновления: из вебхука или из очереди long polling."""
        try:
            await self._handle_update(update)
        except Exception:  # noqa: BLE001
            logger.exception("Ошибка обработки обновления Telegram")

    async def _handle_update(self, update: object) -> None:
        if not isinstance(update, dict):
            return
        message = update.get("message")
        if not isinstance(message, dict):
            return
        chat = message.get("chat") or {}
        chat_id = chat.get("id")
        if not isinstance(chat_id, int):
            return
        text = (message.get("text") or "").strip()
        if not text.startswith("/"):
            return

        parts = text.split(maxsplit=1)
        command = parts[0].split("@", 1)[0].lower()
        payload = parts[1].strip() if len(parts) > 1 else ""

        if command == "/start":
            await self._on_start(chat_id, payload)
        elif command == "/duel":
            await self._send_duel(chat_id)
        elif command in {"/help", "/rules"}:
            await self._send_help(chat_id)
        else:
            await self._send(chat_id, "Я знаю команды /start, /duel и /help. Откройте меню и нажмите «Играть».")

    def _button(self, text: str, url: str) -> dict | None:
        if not url:
            return None
        return {"text": text, "url": url}

    async def _send(self, chat_id: int, text: str, buttons: list[dict] | None = None) -> None:
        buttons = [b for b in (buttons or []) if b]
        params: dict = {"chat_id": chat_id, "text": text, "disable_web_page_preview": True}
        if buttons:
            params["reply_markup"] = {"inline_keyboard": [[b] for b in buttons]}
        await self.api("sendMessage", **params)

    async def _on_start(self, chat_id: int, payload: str) -> None:
        count = f"{len(self.bank):,}".replace(",", " ")
        match = ROOM_PAYLOAD_RE.match(payload)
        if match:
            code = match.group(1)
            link = self.settings.startapp_link(f"room_{code}")
            text = (
                f"⚔️ Вас приглашают в дуэль по коду <b>{code}</b>!\n\n"
                "Оба игрока одновременно отвечают на 7 вопросов. "
                "Побеждает тот, кто точнее и быстрее.\n\n"
                "Нажмите кнопку ниже, чтобы присоединиться."
            )
            await self._send(chat_id, text, [self._button("⚔️ Присоединиться к дуэли", link)])
            return

        if payload == "duel":
            await self._send_duel(chat_id)
            return

        text = (
            "🐱 <b>МозгоКот</b> — викторина, которая проверяет не только память, но и скорость!\n\n"
            f"В банке уже <b>{count}</b> вопросов с четырьмя вариантами ответа.\n\n"
            "• ⚡ <b>Спринт</b> — 10 вопросов на время\n"
            "• 🪜 <b>Лестница</b> — 10 ступеней всё сложнее\n"
            "• ⚔️ <b>Дуэль</b> — сражение с другом в реальном времени\n\n"
            "Открывайте приложение и выбирайте режим 👇"
        )
        base = self.settings.webapp_link
        await self._send(
            chat_id,
            text,
            [
                self._button("🎮 Открыть игру", self.settings.public_url if self.settings.public_url else base),
                self._button("⚔️ Дуэль с другом", self.settings.startapp_link("duel")),
                self._button("🏆 Рейтинг", self.settings.startapp_link("rating")),
            ],
        )

    async def _send_duel(self, chat_id: int) -> None:
        text = (
            "⚔️ <b>Дуэль 1×1</b>\n\n"
            "Создайте комнату в приложении и отправьте другу код или ссылку. "
            "Когда оба нажмёте «Готов», начнётся синхронная дуэль: 7 одинаковых вопросов, "
            "15 секунд на ответ. Баллы — за правильный ответ и скорость.\n\n"
            "Жмите кнопку — комната создаётся в приложении."
        )
        await self._send(chat_id, text, [self._button("⚔️ Начать дуэль", self.settings.startapp_link("duel"))])

    async def _send_help(self, chat_id: int) -> None:
        text = (
            "📖 <b>Как играть</b>\n\n"
            "⚡ <b>Спринт</b> — 10 вопросов, 20 секунд на каждый. "
            "Правильный ответ даёт 100 очков плюс до 50 за скорость и бонус за серию.\n\n"
            "🪜 <b>Лестница</b> — 10 вопросов возрастающей сложности. "
            "Приз растёт с 100 до 32 000 очков, но ошибка завершает подъём.\n\n"
            "⚔️ <b>Дуэль</b> — комната для двух игроков. "
            "Одинаковые вопросы, 15 секунд на ответ, 100 очков за правильный ответ и до 50 за скорость. "
            "При равенстве очков — ничья.\n\n"
            "В профиле копятся опыт, уровень и достижения. Рейтинг — общий для всех игроков."
        )
        await self._send(chat_id, text, [self._button("🎮 Открыть игру", self.settings.public_url or self.settings.webapp_link)])
