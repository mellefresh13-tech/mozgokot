"""SQLite-хранилище профилей, истории игр и рейтинга."""
from __future__ import annotations

import json
import math
import sqlite3
import time
from pathlib import Path

from .auth import Identity

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    username TEXT,
    color INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL,
    last_seen REAL NOT NULL,
    games_played INTEGER NOT NULL DEFAULT 0,
    sprint_played INTEGER NOT NULL DEFAULT 0,
    ladder_played INTEGER NOT NULL DEFAULT 0,
    duel_played INTEGER NOT NULL DEFAULT 0,
    best_sprint INTEGER NOT NULL DEFAULT 0,
    best_ladder INTEGER NOT NULL DEFAULT 0,
    duel_wins INTEGER NOT NULL DEFAULT 0,
    total_correct INTEGER NOT NULL DEFAULT 0,
    total_answered INTEGER NOT NULL DEFAULT 0,
    best_streak INTEGER NOT NULL DEFAULT 0,
    xp INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS games (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    mode TEXT NOT NULL,
    score INTEGER NOT NULL,
    correct INTEGER NOT NULL,
    total INTEGER NOT NULL,
    max_streak INTEGER NOT NULL DEFAULT 0,
    duration_ms INTEGER NOT NULL DEFAULT 0,
    outcome TEXT,
    detail TEXT,
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_games_user_created ON games(user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_users_best_sprint ON users(best_sprint DESC);
CREATE INDEX IF NOT EXISTS idx_users_best_ladder ON users(best_ladder DESC);
CREATE INDEX IF NOT EXISTS idx_users_duel_wins ON users(duel_wins DESC);
"""

ACHIEVEMENTS = [
    ("first_game", "Первый шаг", "Сыграть первую партию", "paw"),
    ("sharp_eye", "Зоркий кот", "Точность 80%+ на 20+ вопросах", "eye"),
    ("streak_5", "В ударе", "Серия из 5 правильных ответов подряд", "fire"),
    ("sprinter", "Скороход", "Набрать 1300+ очков в Спринте", "bolt"),
    ("duelist", "Дуэлянт", "Победить в дуэли", "swords"),
    ("climber", "Покоритель лестницы", "Пройти все 10 ступеней", "crown"),
    ("veteran", "Старожил", "Сыграть 25 партий", "star"),
    ("scholar", "Ходячая энциклопедия", "Дать 200 правильных ответов", "book"),
]
ACHIEVEMENT_TITLES = {a[0]: (a[1], a[2], a[3]) for a in ACHIEVEMENTS}

LEADERBOARD_MODES = {
    "sprint": ("best_sprint", "sprint_played"),
    "ladder": ("best_ladder", "ladder_played"),
    "duel": ("duel_wins", "duel_played"),
}


def level_for_xp(xp: int) -> int:
    return math.isqrt(max(0, int(xp))) // 10 + 1


def xp_details(xp: int) -> dict:
    xp = max(0, int(xp))
    level = level_for_xp(xp)
    prev = ((level - 1) ** 2) * 100
    nxt = (level**2) * 100
    span = max(1, nxt - prev)
    return {
        "level": level,
        "xp": xp,
        "level_floor": prev,
        "next_level_at": nxt,
        "xp_into_level": xp - prev,
        "xp_for_level": span,
        "xp_progress": round(min(1.0, max(0.0, (xp - prev) / span)), 4),
    }


class Database:
    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as con:
            con.executescript(SCHEMA)
        try:
            with self._connect() as con:
                con.execute("PRAGMA journal_mode=WAL")
        except sqlite3.DatabaseError:
            pass

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.path, timeout=15)
        con.row_factory = sqlite3.Row
        return con

    # --- Пользователи ----------------------------------------------------
    def ensure_user(self, identity: Identity, now: float | None = None) -> dict:
        now = time.time() if now is None else now
        with self._connect() as con:
            con.execute(
                """
                INSERT INTO users (id, name, username, color, created_at, last_seen)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    name = excluded.name,
                    username = COALESCE(excluded.username, users.username),
                    color = excluded.color,
                    last_seen = excluded.last_seen
                """,
                (identity.id, identity.name, identity.username, identity.color, now, now),
            )
            row = con.execute("SELECT * FROM users WHERE id = ?", (identity.id,)).fetchone()
        return dict(row)

    def get_user(self, user_id: str) -> dict | None:
        with self._connect() as con:
            row = con.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return dict(row) if row else None

    def profile(self, user_id: str) -> dict | None:
        user = self.get_user(user_id)
        if not user:
            return None
        answered = user["total_answered"]
        accuracy = round(100.0 * user["total_correct"] / answered, 1) if answered else 0.0
        unlocked = {
            "first_game": user["games_played"] >= 1,
            "sharp_eye": answered >= 20 and accuracy >= 80.0,
            "streak_5": user["best_streak"] >= 5,
            "sprinter": user["best_sprint"] >= 1300,
            "duelist": user["duel_wins"] >= 1,
            "climber": user["best_ladder"] >= 32000,
            "veteran": user["games_played"] >= 25,
            "scholar": user["total_correct"] >= 200,
        }
        lvl = xp_details(user["xp"])
        return {
            "id": user["id"],
            "name": user["name"],
            "username": user["username"],
            "color": user["color"],
            **lvl,
            "stats": {
                "games_played": user["games_played"],
                "sprint_played": user["sprint_played"],
                "ladder_played": user["ladder_played"],
                "duel_played": user["duel_played"],
                "best_sprint": user["best_sprint"],
                "best_ladder": user["best_ladder"],
                "duel_wins": user["duel_wins"],
                "total_correct": user["total_correct"],
                "total_answered": user["total_answered"],
                "accuracy": accuracy,
                "best_streak": user["best_streak"],
            },
            "achievements": [
                {
                    "id": aid,
                    "title": ACHIEVEMENT_TITLES[aid][0],
                    "description": ACHIEVEMENT_TITLES[aid][1],
                    "icon": ACHIEVEMENT_TITLES[aid][2],
                    "unlocked": unlocked[aid],
                }
                for aid, *_ in ACHIEVEMENTS
            ],
            "recent_games": self.recent_games(user_id),
        }

    def recent_games(self, user_id: str, limit: int = 8) -> list[dict]:
        with self._connect() as con:
            rows = con.execute(
                "SELECT id, mode, score, correct, total, max_streak, duration_ms, outcome, detail, created_at "
                "FROM games WHERE user_id = ? ORDER BY id DESC LIMIT ?",
                (user_id, limit),
            ).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            try:
                item["detail"] = json.loads(item["detail"]) if item["detail"] else {}
            except json.JSONDecodeError:
                item["detail"] = {}
            result.append(item)
        return result

    # --- Завершение игр --------------------------------------------------
    def finish_solo(
        self,
        user_id: str,
        *,
        mode: str,
        score: int,
        correct: int,
        total: int,
        max_streak: int,
        duration_ms: int,
        detail: dict | None = None,
    ) -> dict:
        if mode not in {"sprint", "ladder"}:
            raise ValueError("Неизвестный режим")
        now = time.time()
        score = max(0, int(score))
        correct = max(0, int(correct))
        total = max(0, int(total))
        max_streak = max(0, int(max_streak))
        duration_ms = max(0, int(duration_ms))
        if mode == "sprint":
            xp_gain = correct * 10 + score // 20 + (30 if total and correct == total else 0)
        else:
            xp_gain = correct * 10 + min(score // 200, 160)

        with self._connect() as con:
            row = con.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            if not row:
                raise KeyError(user_id)
            before_level = level_for_xp(row["xp"])
            if mode == "sprint":
                new_best_val = max(row["best_sprint"], score)
                is_new_best = score > row["best_sprint"] and row["sprint_played"] > 0
                first_at_mode = row["sprint_played"] == 0
                con.execute(
                    """
                    UPDATE users SET
                        games_played = games_played + 1,
                        sprint_played = sprint_played + 1,
                        best_sprint = MAX(best_sprint, ?),
                        total_correct = total_correct + ?,
                        total_answered = total_answered + ?,
                        best_streak = MAX(best_streak, ?),
                        xp = xp + ?,
                        last_seen = ?
                    WHERE id = ?
                    """,
                    (score, correct, total, max_streak, xp_gain, now, user_id),
                )
            else:
                new_best_val = max(row["best_ladder"], score)
                is_new_best = score > row["best_ladder"] and row["ladder_played"] > 0
                first_at_mode = row["ladder_played"] == 0
                con.execute(
                    """
                    UPDATE users SET
                        games_played = games_played + 1,
                        ladder_played = ladder_played + 1,
                        best_ladder = MAX(best_ladder, ?),
                        total_correct = total_correct + ?,
                        total_answered = total_answered + ?,
                        best_streak = MAX(best_streak, ?),
                        xp = xp + ?,
                        last_seen = ?
                    WHERE id = ?
                    """,
                    (score, correct, total, max_streak, xp_gain, now, user_id),
                )
            cur = con.execute(
                """
                INSERT INTO games (user_id, mode, score, correct, total, max_streak, duration_ms, outcome, detail, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, NULL, ?, ?)
                """,
                (
                    user_id,
                    mode,
                    score,
                    correct,
                    total,
                    max_streak,
                    duration_ms,
                    json.dumps(detail or {}, ensure_ascii=False),
                    now,
                ),
            )
            game_id = cur.lastrowid
            updated = con.execute("SELECT xp FROM users WHERE id = ?", (user_id,)).fetchone()

        return {
            "game_id": game_id,
            "xp_gain": xp_gain,
            "is_new_best": bool(is_new_best and not first_at_mode),
            "first_at_mode": first_at_mode,
            "new_best": new_best_val,
            "level": level_for_xp(updated["xp"]),
            "leveled_up": level_for_xp(updated["xp"]) > before_level,
        }

    def record_duel(
        self,
        user_id: str,
        *,
        score: int,
        correct: int,
        total: int,
        max_streak: int,
        duration_ms: int,
        outcome: str,
        detail: dict | None = None,
    ) -> dict:
        if outcome not in {"win", "loss", "draw"}:
            raise ValueError("Некорректный исход дуэли")
        now = time.time()
        xp_gain = max(0, int(correct)) * 10 + {"win": 100, "draw": 50, "loss": 20}[outcome]
        with self._connect() as con:
            row = con.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            if not row:
                raise KeyError(user_id)
            before = level_for_xp(row["xp"])
            con.execute(
                """
                UPDATE users SET
                    games_played = games_played + 1,
                    duel_played = duel_played + 1,
                    duel_wins = duel_wins + ?,
                    total_correct = total_correct + ?,
                    total_answered = total_answered + ?,
                    best_streak = MAX(best_streak, ?),
                    xp = xp + ?,
                    last_seen = ?
                WHERE id = ?
                """,
                (
                    1 if outcome == "win" else 0,
                    max(0, int(correct)),
                    max(0, int(total)),
                    max(0, int(max_streak)),
                    xp_gain,
                    now,
                    user_id,
                ),
            )
            con.execute(
                """
                INSERT INTO games (user_id, mode, score, correct, total, max_streak, duration_ms, outcome, detail, created_at)
                VALUES (?, 'duel', ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    max(0, int(score)),
                    max(0, int(correct)),
                    max(0, int(total)),
                    max(0, int(max_streak)),
                    max(0, int(duration_ms)),
                    outcome,
                    json.dumps(detail or {}, ensure_ascii=False),
                    now,
                ),
            )
            updated = con.execute("SELECT xp FROM users WHERE id = ?", (user_id,)).fetchone()
        after = level_for_xp(updated["xp"])
        return {
            "xp_gain": xp_gain,
            "level": after,
            "leveled_up": after > before,
        }

    # --- Рейтинг ---------------------------------------------------------
    def leaderboard(self, mode: str, me_id: str | None = None, limit: int = 50) -> dict:
        if mode not in LEADERBOARD_MODES:
            raise ValueError("Неизвестный режим рейтинга")
        metric, played = LEADERBOARD_MODES[mode]
        limit = max(1, min(100, limit))

        order = f"u.{metric} DESC, u.{played} ASC, u.created_at ASC, u.id ASC"
        with self._connect() as con:
            rows = con.execute(
                f"""
                SELECT u.id, u.name, u.color, u.{metric} AS score, u.{played} AS games,
                       u.xp, u.{played} AS played
                FROM users u
                WHERE u.{played} > 0
                ORDER BY {order}
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            entries = []
            for idx, row in enumerate(rows, start=1):
                entries.append(
                    {
                        "rank": idx,
                        "id": row["id"],
                        "name": row["name"],
                        "color": row["color"],
                        "level": level_for_xp(row["xp"]),
                        "score": row["score"],
                        "games": row["games"],
                        "is_me": row["id"] == me_id,
                    }
                )

            me_entry = None
            if me_id:
                me = con.execute("SELECT * FROM users WHERE id = ?", (me_id,)).fetchone()
                if me and me[played] > 0:
                    rank_row = con.execute(
                        f"""
                        SELECT COUNT(*) + 1 AS rank FROM users u
                        WHERE u.{played} > 0 AND (
                            u.{metric} > ? OR
                            (u.{metric} = ? AND u.{played} < ?) OR
                            (u.{metric} = ? AND u.{played} = ? AND
                                (u.created_at < ? OR (u.created_at = ? AND u.id < ?)))
                        )
                        """,
                        (
                            me[metric],
                            me[metric],
                            me[played],
                            me[metric],
                            me[played],
                            me["created_at"],
                            me["created_at"],
                            me_id,
                        ),
                    ).fetchone()
                    me_entry = {
                        "rank": rank_row["rank"],
                        "id": me["id"],
                        "name": me["name"],
                        "color": me["color"],
                        "level": level_for_xp(me["xp"]),
                        "score": me[metric],
                        "games": me[played],
                        "is_me": True,
                    }
        return {"mode": mode, "entries": entries, "me": me_entry}
