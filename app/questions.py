"""Банк вопросов: загрузка, валидация, выборка без повторов."""
from __future__ import annotations

import json
import random
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Question:
    id: str
    text: str
    options: tuple[str, str, str, str]
    correct: int
    difficulty: int

    @property
    def difficulty_label(self) -> str:
        return {1: "Легко", 2: "Средне", 3: "Сложно"}.get(self.difficulty, "Средне")


class QuestionBank:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.meta: dict = {}
        raw = json.loads(path.read_text(encoding="utf-8"))
        items = raw["questions"] if isinstance(raw, dict) else raw
        self.meta = raw.get("meta", {}) if isinstance(raw, dict) else {}

        questions: list[Question] = []
        seen_ids: set[str] = set()
        for item in items:
            q = Question(
                id=str(item["id"]),
                text=str(item["text"]).strip(),
                options=tuple(str(x).strip() for x in item["options"]),  # type: ignore[arg-type]
                correct=int(item["correct"]),
                difficulty=int(item["difficulty"]),
            )
            if len(q.options) != 4 or q.correct not in range(4) or not q.text:
                raise ValueError(f"Некорректный вопрос {q.id}")
            if len(set(o.casefold() for o in q.options)) != 4:
                raise ValueError(f"Повторяющиеся варианты в вопросе {q.id}")
            if q.id in seen_ids:
                continue
            seen_ids.add(q.id)
            questions.append(q)
        if len(questions) < 100:
            raise ValueError("В банке слишком мало вопросов")

        self.questions = questions
        self.by_id = {q.id: q for q in questions}
        self.by_difficulty: dict[int, list[Question]] = defaultdict(list)
        for q in questions:
            self.by_difficulty[q.difficulty].append(q)
        self._recent: dict[str, deque[str]] = {}
        self._rng = random.Random()

    def __len__(self) -> int:
        return len(self.questions)

    @property
    def counts(self) -> dict[str, int]:
        return {str(level): len(self.by_difficulty.get(level, [])) for level in (1, 2, 3)}

    # --- Выборка ---------------------------------------------------------
    def _difficulty_plan(self, count: int, difficulty: str) -> dict[int, int]:
        """Сколько вопросов каждого уровня взять."""
        available = {level: len(self.by_difficulty.get(level, [])) for level in (1, 2, 3)}
        if difficulty == "easy":
            plan = {1: count}
        elif difficulty == "medium":
            plan = {2: count}
        elif difficulty == "hard":
            plan = {3: count}
        elif difficulty == "ladder":
            # 4 лёгких, 4 средних, 2 сложных — при 10 вопросах.
            easy = min(4, round(count * 0.4))
            hard = max(1, round(count * 0.2))
            medium = count - easy - hard
            plan = {1: easy, 2: medium, 3: hard}
        else:  # mixed / duel
            easy = max(1, round(count * 0.4))
            hard = max(1, round(count * 0.15))
            medium = count - easy - hard
            plan = {1: easy, 2: medium, 3: hard}

        # Если какого-то уровня не хватает, добираем из остальных.
        result: dict[int, int] = {}
        deficit = 0
        for level in (1, 2, 3):
            want = plan.get(level, 0)
            take = min(want, available[level])
            result[level] = take
            deficit += want - take
        for level in (2, 1, 3):
            if deficit <= 0:
                break
            extra = min(deficit, available[level] - result[level])
            if extra > 0:
                result[level] += extra
                deficit -= extra
        if sum(result.values()) != count:
            raise ValueError("Недостаточно вопросов для выбранного режима")
        return result

    def sample(
        self,
        count: int,
        difficulty: str = "mixed",
        *,
        user_key: str | None = None,
        recent_window: int = 120,
    ) -> list[Question]:
        """Подбирает вопросы, по возможности избегая недавно заданных этому игроку."""
        recent = self._recent.get(user_key) if user_key else None
        recent_set = set(recent) if recent else set()
        plan = self._difficulty_plan(count, difficulty)
        chosen: list[Question] = []

        for level in (1, 2, 3):
            need = plan.get(level, 0)
            if need <= 0:
                continue
            pool = self.by_difficulty.get(level, [])
            fresh = [q for q in pool if q.id not in recent_set]
            if len(fresh) < need:
                fresh = list(pool)
            picked = self._rng.sample(fresh, need)
            chosen.extend(picked)
            recent_set.update(q.id for q in picked)

        # Перемешиваем выбранные вопросы, кроме «лестницы»: там сложность растёт.
        if difficulty != "ladder":
            self._rng.shuffle(chosen)

        if user_key:
            window = self._recent.setdefault(user_key, deque(maxlen=recent_window))
            window.extend(q.id for q in chosen)
        return chosen

    def get(self, qid: str) -> Question | None:
        return self.by_id.get(qid)

    def cleanup_recent(self, max_users: int = 5000) -> None:
        """Не даём словарю недавних вопросов расти бесконечно."""
        if len(self._recent) <= max_users:
            return
        # deque не хранит время; удаляем самые старые ключи (dict сохраняет порядок вставки).
        for key in list(self._recent.keys())[: len(self._recent) - max_users]:
            self._recent.pop(key, None)


def make_client_question(q: Question, rng: random.Random | None = None) -> tuple[dict, int]:
    """Перемешивает варианты ответа. Возвращает (вопрос для клиента, индекс правильного)."""
    rng = rng or random.Random()
    order = [0, 1, 2, 3]
    rng.shuffle(order)
    options = [q.options[i] for i in order]
    correct_index = order.index(q.correct)
    payload = {
        "qid": q.id,
        "text": q.text,
        "options": options,
        "difficulty": q.difficulty,
    }
    return payload, correct_index
