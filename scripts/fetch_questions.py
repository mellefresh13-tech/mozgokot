"""Скачивает открытую базу вопросов и приводит её к единому формату.

Источник: https://github.com/VladDyshlyuk/wwbm-ru-API (MIT).
Скрипт идемпотентен: повторный запуск пересобирает data/questions.json
из закреплённого коммита источника.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
import urllib.request
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "questions.json"
COMMIT = "4123dc9ea5ba625e56db9729a57771cf71bbccf8"
BASE = f"https://raw.githubusercontent.com/VladDyshlyuk/wwbm-ru-API/{COMMIT}/"
FILES = [
    ("questionsEasy.js", 1),
    ("questionsMiddle.js", 2),
    ("questionsDifficult.js", 3),
]

# В исходнике часть букв правильного ответа набрана кириллицей.
LOOKALIKE = str.maketrans("АВС", "ABC")
WS = re.compile(r"\s+")


def clean(value: object) -> str:
    text = "" if value is None else str(value)
    text = text.replace("\xa0", " ").replace("\u200b", "").replace("\ufeff", "")
    return WS.sub(" ", text).strip()


def download(name: str) -> str:
    url = BASE + name
    req = urllib.request.Request(url, headers={"User-Agent": "mozgokot-question-importer"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.read().decode("utf-8")


def parse_js_array(source: str) -> list[dict]:
    start = source.index("[")
    end = source.rindex("]") + 1
    return json.loads(source[start:end])


def main() -> int:
    questions: list[dict] = []
    seen: set[str] = set()
    stats: Counter[str] = Counter()

    for filename, difficulty in FILES:
        raw = parse_js_array(download(filename))
        stats[f"raw_{difficulty}"] = len(raw)
        for item in raw:
            stats["raw_total"] += 1
            text = clean(item.get("question"))
            if len(text) < 5:
                stats["skip_empty_question"] += 1
                continue

            raw_correct = clean(item.get("correct")).translate(LOOKALIKE).upper()
            if raw_correct not in {"A", "B", "C", "D"}:
                stats["skip_bad_correct"] += 1
                continue
            options = [
                clean(item.get(key)) for key in ("varA", "varB", "varC", "varD")
            ]
            if any(not option for option in options):
                stats["skip_empty_option"] += 1
                continue
            if len({option.casefold().replace("ё", "е") for option in options}) < 4:
                stats["skip_duplicate_options"] += 1
                continue
            if any(len(option) > 140 or len(text) > 260 for option in options + [text]):
                stats["skip_too_long"] += 1
                continue

            key = text.casefold().replace("ё", "е")
            if key in seen:
                stats["skip_duplicate_question"] += 1
                continue
            seen.add(key)

            qid = "q_" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:10]
            questions.append(
                {
                    "id": qid,
                    "text": text,
                    "options": options,
                    "correct": "ABCD".index(raw_correct),
                    "difficulty": difficulty,
                }
            )

    # Перемешиваем внутри уровней, чтобы при отборе не было тематических блоков.
    for level in (1, 2, 3):
        part = [q for q in questions if q["difficulty"] == level]
        part.sort(key=lambda q: hashlib.sha1(("salt:" + q["id"]).encode()).hexdigest())
        stats[f"kept_{level}"] = len(part)
    ordered = (
        [q for q in questions if q["difficulty"] == 1]
        + [q for q in questions if q["difficulty"] == 2]
        + [q for q in questions if q["difficulty"] == 3]
    )

    payload = {
        "meta": {
            "source": "https://github.com/VladDyshlyuk/wwbm-ru-API",
            "source_commit": COMMIT,
            "license": "MIT",
            "count": len(ordered),
            "by_difficulty": {str(level): stats[f"kept_{level}"] for level in (1, 2, 3)},
        },
        "questions": ordered,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    print(json.dumps({"output": str(OUT), "size_kb": OUT.stat().st_size // 1024, "stats": stats}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
