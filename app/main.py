"""FastAPI-приложение «МозгоКот»: REST для одиночных режимов, WebSocket для дуэлей и статика Mini App."""
from __future__ import annotations

import hmac
import logging
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request, WebSocket
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .auth import AuthError, Identity, resolve_identity
from .bot import TelegramBot
from .config import WEB_DIR, Settings, load_settings
from .db import Database
from .duel import DuelManager
from .questions import QuestionBank
from .solo import SoloError, SoloManager

logger = logging.getLogger("mozgokot")


class SoloStartRequest(BaseModel):
    mode: Literal["sprint", "ladder"]
    difficulty: Literal["mixed", "easy", "medium", "hard"] = "mixed"


class SoloAnswerRequest(BaseModel):
    index: int = Field(ge=0, le=100)
    option: int | None = Field(default=None, ge=0, le=3)


def _get_identity(request: Request) -> Identity:
    settings: Settings = request.app.state.settings
    try:
        identity = resolve_identity(
            settings,
            init_data=request.headers.get("x-telegram-init-data"),
            guest_id=request.headers.get("x-guest-id"),
            player_name=request.headers.get("x-player-name"),
        )
    except AuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    request.app.state.db.ensure_user(identity)
    return identity


def create_app(settings: Settings | None = None) -> FastAPI:
    app_settings = settings or load_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        logging.basicConfig(level=getattr(logging, str(app_settings.log_level).upper(), logging.INFO))
        # httpx на уровне INFO печатает URL запросов, а в URL бота лежит токен.
        logging.getLogger("httpx").setLevel(logging.WARNING)
        logging.getLogger("httpcore").setLevel(logging.WARNING)
        bank = QuestionBank(app_settings.questions_path)
        db = Database(app_settings.db_path)
        app.state.settings = app_settings
        app.state.bank = bank
        app.state.db = db
        app.state.solo = SoloManager(bank, db, grace_ms=app_settings.solo_grace_ms)
        app.state.duel = DuelManager(bank, db, app_settings)
        bot: TelegramBot | None = None
        if app_settings.enable_bot and app_settings.bot_token and app_settings.quiz_env != "test":
            bot = TelegramBot(app_settings, bank)
            bot.start()
        app.state.bot = bot
        if app_settings.is_production and not app_settings.bot_token:
            logger.warning("QUIZ_ENV=production, но BOT_TOKEN не задан — вход через Telegram работать не будет")
        logger.info(
            "МозгоКот запущен: вопросов=%d, режим=%s, бот=%s",
            len(bank),
            "production" if app_settings.is_production else "development",
            "вкл" if bot else "выкл",
        )
        try:
            yield
        finally:
            if bot is not None:
                await bot.stop()
            await app.state.duel.shutdown()

    app = FastAPI(title="МозгоКот", version="0.1.0", docs_url=None, redoc_url=None, lifespan=lifespan)
    app.state.settings = app_settings

    web_dir = WEB_DIR
    if web_dir.exists():
        app.mount("/static", StaticFiles(directory=str(web_dir)), name="static")

    @app.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        return FileResponse(web_dir / "index.html", media_type="text/html; charset=utf-8", headers={"Cache-Control": "no-cache"})

    @app.get("/favicon.ico", include_in_schema=False)
    async def favicon() -> FileResponse:
        return FileResponse(web_dir / "assets" / "favicon.svg", media_type="image/svg+xml")

    @app.post("/telegram/webhook", include_in_schema=False)
    async def telegram_webhook(request: Request) -> dict:
        bot: TelegramBot | None = request.app.state.bot
        if bot is None:
            raise HTTPException(status_code=404, detail="Бот не подключён")
        secret = request.headers.get("x-telegram-bot-api-secret-token", "")
        if not hmac.compare_digest(secret, bot.webhook_secret):
            raise HTTPException(status_code=403, detail="Неверный секрет вебхука")
        try:
            update = await request.json()
        except Exception:  # noqa: BLE001
            return {"ok": True}
        await bot.handle_update(update)
        return {"ok": True}

    @app.get("/healthz")
    async def healthz(request: Request) -> dict:
        return {"ok": True, "questions": len(request.app.state.bank)}

    @app.get("/api/config")
    async def config(request: Request) -> dict:
        s: Settings = request.app.state.settings
        bank: QuestionBank = request.app.state.bank
        return {
            "bot_username": s.bot_username,
            "app_short_name": s.app_short_name,
            "webapp_link": s.webapp_link,
            "dev_mode": not s.is_production,
            "question_count": len(bank),
            "by_difficulty": bank.counts,
            "duel": {
                "questions": 7,
                "question_time_ms": s.duel_question_ms,
                "countdown_ms": s.duel_countdown_ms,
                "reveal_ms": s.duel_reveal_ms,
                "grace_ms": s.duel_grace_ms,
            },
        }

    @app.get("/api/me")
    async def me(request: Request, identity: Identity = Depends(_get_identity)) -> dict:
        profile = request.app.state.db.profile(identity.id)
        if not profile:
            raise HTTPException(status_code=404, detail="Профиль не найден")
        return {"user": profile}

    @app.post("/api/solo/start")
    async def solo_start(
        payload: SoloStartRequest,
        request: Request,
        identity: Identity = Depends(_get_identity),
    ) -> dict:
        try:
            return request.app.state.solo.start(identity.id, payload.mode, payload.difficulty)
        except SoloError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    @app.post("/api/solo/{game_id}/answer")
    async def solo_answer(
        game_id: str,
        payload: SoloAnswerRequest,
        request: Request,
        identity: Identity = Depends(_get_identity),
    ) -> dict:
        try:
            return request.app.state.solo.answer(game_id, identity.id, payload.index, payload.option)
        except SoloError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    @app.post("/api/solo/{game_id}/next")
    async def solo_next(
        game_id: str,
        request: Request,
        identity: Identity = Depends(_get_identity),
    ) -> dict:
        try:
            return request.app.state.solo.next_question(game_id, identity.id)
        except SoloError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    @app.get("/api/leaderboard")
    async def leaderboard(
        request: Request,
        mode: Literal["sprint", "ladder", "duel"] = "sprint",
        limit: int = Query(default=50, ge=1, le=100),
        identity: Identity = Depends(_get_identity),
    ) -> dict:
        return request.app.state.db.leaderboard(mode, me_id=identity.id, limit=limit)

    @app.websocket("/ws/duel")
    async def duel_ws(websocket: WebSocket) -> None:
        await websocket.app.state.duel.handle(websocket)

    return app


app = create_app()


if __name__ == "__main__":  # pragma: no cover
    import uvicorn

    cfg = load_settings()
    uvicorn.run("app.main:app", host=cfg.host, port=cfg.port, reload=False)
