"""Настройки приложения. Читаются из переменных окружения и .env в корне проекта."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
WEB_DIR = BASE_DIR / "web"


def _load_dotenv(path: Path) -> None:
    """Минимальный загрузчик .env без внешних зависимостей."""
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def _env_bool(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, str(default)))
    except ValueError:
        return default


@dataclass
class Settings:
    bot_token: str = ""
    bot_username: str = ""
    public_url: str = ""
    app_short_name: str = "quiz"
    quiz_env: str = "development"
    db_path: Path = BASE_DIR / "data" / "mozgokot.sqlite3"
    questions_path: Path = BASE_DIR / "data" / "questions.json"
    host: str = "127.0.0.1"
    port: int = 8080
    # Длительности игровых механик (мс). Вынесены в настройки, чтобы тесты шли быстро.
    duel_countdown_ms: int = 3000
    duel_reveal_ms: int = 2600
    duel_question_ms: int = 15000
    duel_grace_ms: int = 25000
    solo_grace_ms: int = 800
    enable_bot: bool = True
    log_level: str = "INFO"

    @property
    def is_production(self) -> bool:
        return self.quiz_env.strip().lower() == "production"

    @property
    def webapp_link(self) -> str:
        """Ссылка на Mini App вида https://t.me/<bot>/<short_name>."""
        if not self.bot_username or not self.public_url:
            return ""
        return f"https://t.me/{self.bot_username}/{self.app_short_name}"

    def startapp_link(self, payload: str) -> str:
        link = self.webapp_link
        if not link:
            return ""
        return f"{link}?startapp={payload}"


def load_settings(env_file: Path | None = None) -> Settings:
    _load_dotenv(env_file or (BASE_DIR / ".env"))
    db_raw = os.environ.get("DB_PATH", "data/mozgokot.sqlite3")
    db_path = Path(db_raw)
    if not db_path.is_absolute():
        db_path = BASE_DIR / db_path
    # Render сам передаёт внешний HTTPS-адрес сервиса в RENDER_EXTERNAL_URL.
    public_url = os.environ.get("PUBLIC_URL", "").strip() or os.environ.get("RENDER_EXTERNAL_URL", "").strip()
    return Settings(
        bot_token=os.environ.get("BOT_TOKEN", "").strip(),
        bot_username=os.environ.get("BOT_USERNAME", "").strip().lstrip("@"),
        public_url=public_url.rstrip("/"),
        app_short_name=os.environ.get("WEBAPP_SHORT_NAME", "quiz").strip() or "quiz",
        quiz_env=os.environ.get("QUIZ_ENV", "development").strip() or "development",
        db_path=db_path,
        questions_path=BASE_DIR / "data" / "questions.json",
        host=os.environ.get("HOST", "127.0.0.1"),
        port=_env_int("PORT", 8080),
        duel_countdown_ms=_env_int("DUEL_COUNTDOWN_MS", 3000),
        duel_reveal_ms=_env_int("DUEL_REVEAL_MS", 2600),
        duel_question_ms=_env_int("DUEL_QUESTION_MS", 15000),
        duel_grace_ms=_env_int("DUEL_GRACE_MS", 25000),
        solo_grace_ms=_env_int("SOLO_GRACE_MS", 800),
        enable_bot=_env_bool("ENABLE_BOT", True),
        log_level=os.environ.get("LOG_LEVEL", "INFO"),
    )
