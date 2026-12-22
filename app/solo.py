"""Одиночные режимы: «Спринт» (10 вопросов на скорость) и «Лестница» (10 ступеней)."""
from __future__ import annotations

import secrets
import time
from dataclasses import dataclass, field

from .db import Database, xp_details
from .questions import QuestionBank, make_client_question

SPRINT_COUNT = 10
SPRINT_TIME_MS = 20_000
LADDER_COUNT = 10
LADDER_TIME_MS = 30_000
LADDER_PRIZES = [100, 200, 300, 500, 1_000, 2_000, 4_000, 8_000, 16_000, 32_000]
SESSION_TTL_SECONDS = 2 * 60 * 60

SPRINT_TITLES = [
    (1500, "Легенда викторин"),
    (1100, "МозгоКот в зените"),
    (750, "Быстрый ум"),
    (400, "Уверенный кот"),
    (0, "Начинающий знаток"),
]


class SoloError(Exception):
    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


@dataclass
class SoloQuestion:
    qid: str
    text: str
    options: list[str]
    correct_index: int
    difficulty: int


@dataclass
class SoloSession:
    id: str
    user_id: str
    mode: str
    difficulty: str
    questions: list[SoloQuestion]
    time_limit_ms: int
    started_at: float
    index: int = 0
    current_answered: bool = False
    question_started_at: float = 0.0
    score: int = 0
    correct: int = 0
    answered: int = 0
    streak: int = 0
    max_streak: int = 0
    finished: bool = False
    finish_reason: str | None = None
    finished_at: float | None = None
    last_activity: float = 0.0
    answers: list[dict] = field(default_factory=list)
    summary: dict | None = None
    last_answer_response: dict | None = None


def score_title(mode: str, score: int, correct: int, total: int) -> str:
    if mode == "ladder":
        if correct >= LADDER_COUNT:
            return "Покоритель лестницы"
        if score >= 32_100:
            return "Мастер эрудиции"
        if score >= 8_100:
            return "Знаток"
        if score >= 1_100:
            return "Практик"
        return "Первый шаг"
    for threshold, title in SPRINT_TITLES:
        if score >= threshold:
            return title
    return "Начинающий знаток"


class SoloManager:
    def __init__(self, bank: QuestionBank, db: Database, grace_ms: int = 800) -> None:
        self.bank = bank
        self.db = db
        self.grace_ms = max(0, int(grace_ms))
        self.sessions: dict[str, SoloSession] = {}

    def _prune(self, now: float) -> None:
        stale = [sid for sid, s in self.sessions.items() if now - s.last_activity > SESSION_TTL_SECONDS]
        for sid in stale:
            self.sessions.pop(sid, None)
        if len(self.sessions) > 3000:
            ordered = sorted(self.sessions.values(), key=lambda s: s.last_activity)
            for session in ordered[: len(self.sessions) - 3000]:
                self.sessions.pop(session.id, None)

    def _get(self, game_id: str, user_id: str) -> SoloSession:
        session = self.sessions.get(game_id)
        if not session or session.user_id != user_id:
            raise SoloError("Партия не найдена. Начните новую.", 404)
        return session

    def _public_question(self, session: SoloSession, now: float) -> dict:
        q = session.questions[session.index]
        limit_sec = session.time_limit_ms / 1000
        return {
            "game_id": session.id,
            "mode": session.mode,
            "index": session.index,
            "number": session.index + 1,
            "total": len(session.questions),
            "question": {
                "text": q.text,
                "options": q.options,
                "difficulty": q.difficulty,
            },
            "time_limit_ms": session.time_limit_ms,
            "server_now_ms": int(now * 1000),
            "deadline_ms": int((session.question_started_at + limit_sec) * 1000),
            "score": session.score,
            "streak": session.streak,
            "prize": LADDER_PRIZES[session.index] if session.mode == "ladder" else None,
            "prizes": LADDER_PRIZES if session.mode == "ladder" else None,
        }

    def start(self, user_id: str, mode: str, difficulty: str = "mixed") -> dict:
        if mode not in {"sprint", "ladder"}:
            raise SoloError("Неизвестный режим игры")
        if mode == "ladder":
            difficulty = "ladder"
            count, time_limit_ms = LADDER_COUNT, LADDER_TIME_MS
        else:
            if difficulty not in {"mixed", "easy", "medium", "hard"}:
                raise SoloError("Неизвестная сложность")
            count, time_limit_ms = SPRINT_COUNT, SPRINT_TIME_MS

        now = time.time()
        self._prune(now)
        self.bank.cleanup_recent()
        picked = self.bank.sample(count, difficulty, user_key=user_id)

        items: list[SoloQuestion] = []
        for q in picked:
            payload, correct_index = make_client_question(q)
            items.append(
                SoloQuestion(
                    qid=payload["qid"],
                    text=payload["text"],
                    options=payload["options"],
                    correct_index=correct_index,
                    difficulty=payload["difficulty"],
                )
            )

        session = SoloSession(
            id=secrets.token_urlsafe(18),
            user_id=user_id,
            mode=mode,
            difficulty=difficulty,
            questions=items,
            time_limit_ms=time_limit_ms,
            started_at=now,
            question_started_at=now,
            last_activity=now,
        )
        self.sessions[session.id] = session
        return self._public_question(session, now)

    def next_question(self, game_id: str, user_id: str) -> dict:
        now = time.time()
        session = self._get(game_id, user_id)
        if session.finished:
            raise SoloError("Партия уже завершена", 409)
        if not session.current_answered:
            raise SoloError("Сначала ответьте на текущий вопрос", 409)
        session.index += 1
        if session.index >= len(session.questions):
            raise SoloError("Вопросы закончились", 409)
        session.current_answered = False
        session.question_started_at = now
        session.last_activity = now
        return self._public_question(session, now)

    def answer(self, game_id: str, user_id: str, index: int, option: int | None) -> dict:
        now = time.time()
        session = self._get(game_id, user_id)
        if session.current_answered and session.last_answer_response is not None:
            # Идемпотентность: повторный запрос (гонка таймера и клика, ретрай после обрыва)
            # возвращает тот же ответ, даже если партия уже завершилась.
            return session.last_answer_response
        if session.finished:
            raise SoloError("Партия уже завершена", 409)
        if index != session.index:
            raise SoloError("Этот вопрос уже сменился", 409)
        if option is not None and option not in (0, 1, 2, 3):
            raise SoloError("Некорректный вариант ответа")

        elapsed_ms = max(0, int((now - session.question_started_at) * 1000))
        timed_out = False
        if elapsed_ms > session.time_limit_ms + self.grace_ms:
            option = None
            timed_out = True
        elif option is None:
            timed_out = True

        q = session.questions[session.index]
        is_correct = option is not None and option == q.correct_index
        points = 0
        if is_correct:
            if session.mode == "sprint":
                ratio = max(0.0, 1.0 - elapsed_ms / session.time_limit_ms)
                points = 100 + round(50 * ratio) + min(session.streak, 5) * 10
            else:
                points = LADDER_PRIZES[session.index]
            session.streak += 1
            session.max_streak = max(session.max_streak, session.streak)
        else:
            session.streak = 0

        session.score += points
        session.correct += int(is_correct)
        session.answered += 1

        finished = False
        finish_reason: str | None = None
        if session.mode == "sprint":
            if session.index == len(session.questions) - 1:
                finished = True
                finish_reason = "completed"
        else:
            if not is_correct:
                finished = True
                finish_reason = "wrong_answer"
            elif session.index == len(session.questions) - 1:
                finished = True
                finish_reason = "completed"

        session.current_answered = True
        session.last_activity = now
        session.answers.append(
            {
                "qid": q.qid,
                "chosen": option,
                "correct_index": q.correct_index,
                "is_correct": is_correct,
                "points": points,
                "elapsed_ms": elapsed_ms,
                "timed_out": timed_out,
            }
        )

        response: dict = {
            "correct": is_correct,
            "correct_index": q.correct_index,
            "chosen": option,
            "points": points,
            "score": session.score,
            "streak": session.streak,
            "max_streak": session.max_streak,
            "timed_out": timed_out,
            "number": session.index + 1,
            "total": len(session.questions),
            "finished": finished,
            "finish_reason": finish_reason,
        }

        if finished:
            session.finished = True
            session.finish_reason = finish_reason
            session.finished_at = now
            response["summary"] = self._finish(session, now)

        session.last_answer_response = response
        return response

    def _finish(self, session: SoloSession, now: float) -> dict:
        total = len(session.answers)
        duration_ms = int((now - session.started_at) * 1000)
        detail = {
            "finish_reason": session.finish_reason,
            "steps_passed": session.correct if session.mode == "ladder" else None,
            "ladder_completed": session.mode == "ladder" and session.finish_reason == "completed",
            "difficulty": session.difficulty,
            "title": score_title(session.mode, session.score, session.correct, total),
        }
        outcome = self.db.finish_solo(
            session.user_id,
            mode=session.mode,
            score=session.score,
            correct=session.correct,
            total=total,
            max_streak=session.max_streak,
            duration_ms=duration_ms,
            detail=detail,
        )
        profile = self.db.profile(session.user_id)
        level_info = xp_details(profile["xp"]) if profile else {}
        summary = {
            "game_id": outcome["game_id"],
            "mode": session.mode,
            "difficulty": session.difficulty,
            "score": session.score,
            "correct": session.correct,
            "total": total,
            "max_streak": session.max_streak,
            "accuracy": round(100 * session.correct / total, 1) if total else 0.0,
            "duration_ms": duration_ms,
            "finish_reason": session.finish_reason,
            "title": score_title(session.mode, session.score, session.correct, total),
            "steps_passed": session.correct if session.mode == "ladder" else None,
            "steps_total": LADDER_COUNT if session.mode == "ladder" else None,
            "ladder_completed": session.mode == "ladder" and session.finish_reason == "completed",
            **level_info,
            **outcome,
        }
        session.summary = summary
        return summary
