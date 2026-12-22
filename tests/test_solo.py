"""Одиночные режимы, профиль, достижения и рейтинг (через REST API)."""
from __future__ import annotations

import time

from app.solo import LADDER_PRIZES, SPRINT_TIME_MS, LADDER_TIME_MS
from tests.conftest import guest_headers

H = guest_headers("solo_player_1")


def start(client, mode="sprint", difficulty="mixed", headers=H):
    response = client.post("/api/solo/start", json={"mode": mode, "difficulty": difficulty}, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def get_session(client, game_id):
    return client.app.state.solo.sessions[game_id]


def answer(client, game_id, index, option, headers=H):
    return client.post(
        f"/api/solo/{game_id}/answer",
        json={"index": index, "option": option},
        headers=headers,
    )


def next_question(client, game_id, headers=H):
    return client.post(f"/api/solo/{game_id}/next", headers=headers)


def correct_option(client, game_id, headers=H):
    """Подсматривает правильный вариант в серверной сессии (тест — не читер)."""
    session = get_session(client, game_id)
    return session.questions[session.index].correct_index


def answer_fast_correct(client, game_id, headers=H, *, speed_up_clock=True):
    session = get_session(client, game_id)
    if speed_up_clock:
        session.question_started_at = time.time()
    option = session.questions[session.index].correct_index
    response = answer(client, game_id, session.index, option, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_sprint_start_payload_and_question_mix(client):
    first = start(client)
    for key in ("game_id", "mode", "index", "number", "total", "question", "time_limit_ms", "server_now_ms", "deadline_ms", "score", "streak"):
        assert key in first, key
    assert first["mode"] == "sprint"
    assert first["index"] == 0 and first["number"] == 1 and first["total"] == 10
    assert first["time_limit_ms"] == SPRINT_TIME_MS
    left = first["deadline_ms"] - first["server_now_ms"]
    assert SPRINT_TIME_MS - 500 <= left <= SPRINT_TIME_MS
    assert first["prize"] is None and first["prizes"] is None
    assert len(first["question"]["options"]) == 4
    assert len(set(first["question"]["options"])) == 4
    assert "correct_index" not in first["question"]

    game_id = first["game_id"]
    difficulties = []
    texts = []
    data = first
    for i in range(10):
        assert data["index"] == i and data["number"] == i + 1
        difficulties.append(data["question"]["difficulty"])
        texts.append(data["question"]["text"])
        if i < 9:
            result = answer_fast_correct(client, game_id)
            assert result["finished"] is False
            nxt = next_question(client, game_id)
            assert nxt.status_code == 200
            data = nxt.json()
    assert len(set(texts)) == 10, "вопросы не должны повторяться в одной партии"
    assert sorted(difficulties) == [1, 1, 1, 1, 2, 2, 2, 2, 3, 3]


def test_sprint_full_run_scoring_idempotency_and_profile(client):
    data = start(client)
    game_id = data["game_id"]
    session = get_session(client, game_id)
    expected_points = [150, 160, 170, 180, 190, 200, 200, 200, 200, 200]
    last = None
    for i in range(10):
        response = answer_fast_correct(client, game_id)
        last = response
        assert response["correct"] is True
        assert response["points"] == expected_points[i], (i, response["points"])
        assert response["streak"] == i + 1
        assert response["score"] == sum(expected_points[: i + 1])
        if i < 9:
            assert response["finished"] is False
            assert "summary" not in response
            assert next_question(client, game_id).status_code == 200
        else:
            assert response["finished"] is True
            assert response["finish_reason"] == "completed"
            summary = response["summary"]
    assert session.finished is True

    assert summary["mode"] == "sprint"
    assert summary["score"] == 1850
    assert summary["correct"] == 10 and summary["total"] == 10
    assert summary["max_streak"] == 10
    assert summary["accuracy"] == 100.0
    assert summary["title"] == "Легенда викторин"
    assert summary["finish_reason"] == "completed"
    assert summary["steps_passed"] is None and summary["ladder_completed"] is False
    # XP = 10*10 + 1850//20 + 30 (бонус за 100% точность)
    assert summary["xp_gain"] == 222
    assert summary["xp"] == 222
    assert summary["level"] == 2
    assert summary["level_floor"] == 100 and summary["next_level_at"] == 400
    assert summary["xp_progress"] == 0.4067
    assert summary["first_at_mode"] is True
    assert summary["is_new_best"] is False
    assert summary["new_best"] == 1850
    assert summary["leveled_up"] is True
    assert summary["duration_ms"] >= 0

    # Повтор финального ответа (ретрай после обрыва) возвращает тот же результат.
    duplicate = answer(client, game_id, 9, 0)
    assert duplicate.status_code == 200
    assert duplicate.json()["summary"] == summary
    assert next_question(client, game_id).status_code == 409
    assert answer(client, game_id, 9, 0).status_code == 200  # всё ещё идемпотентно

    profile = client.get("/api/me", headers=H).json()["user"]
    assert profile["xp"] == 222 and profile["level"] == 2
    stats = profile["stats"]
    assert stats["games_played"] == 1
    assert stats["sprint_played"] == 1 and stats["ladder_played"] == 0 and stats["duel_played"] == 0
    assert stats["best_sprint"] == 1850
    assert stats["total_correct"] == 10 and stats["total_answered"] == 10
    assert stats["accuracy"] == 100.0
    assert stats["best_streak"] == 10
    unlocked = {a["id"] for a in profile["achievements"] if a["unlocked"]}
    assert unlocked == {"first_game", "streak_5", "sprinter"}
    assert len(profile["recent_games"]) == 1
    assert profile["recent_games"][0]["mode"] == "sprint"
    assert profile["recent_games"][0]["score"] == 1850
    assert profile["recent_games"][0]["detail"]["finish_reason"] == "completed"


def test_sprint_new_best_flag_and_zero_xp_run(client):
    headers = guest_headers("solo_new_best")
    first = start(client, headers=headers)
    game_id = first["game_id"]
    last = None
    for i in range(10):
        session = get_session(client, game_id)
        wrong = (session.questions[session.index].correct_index + 1) % 4
        response = answer(client, game_id, i, wrong, headers=headers)
        assert response.status_code == 200
        last = response.json()
        if i < 9:
            assert last["correct"] is False and last["points"] == 0
            assert next_question(client, game_id, headers=headers).status_code == 200
    summary = last["summary"]
    assert summary["score"] == 0 and summary["correct"] == 0
    assert summary["title"] == "Начинающий знаток"
    assert summary["xp_gain"] == 0
    assert summary["first_at_mode"] is True and summary["is_new_best"] is False

    second = start(client, headers=headers)
    game_id = second["game_id"]
    last = None
    for i in range(10):
        last = answer_fast_correct(client, game_id, headers=headers)
        if i < 9:
            next_question(client, game_id, headers=headers)
    summary = last["summary"]
    assert summary["first_at_mode"] is False
    assert summary["is_new_best"] is True
    assert summary["new_best"] == 1850
    profile = client.get("/api/me", headers=headers).json()["user"]
    assert profile["stats"]["games_played"] == 2
    assert profile["stats"]["sprint_played"] == 2
    assert profile["stats"]["best_sprint"] == 1850
    assert profile["stats"]["accuracy"] == 50.0
    assert profile["xp"] == 222

    other = start(client, headers=guest_headers("someone_else_99"))
    assert answer(client, other["game_id"], 0, 0, headers=headers).status_code == 404
    assert answer(client, "missing_game", 0, 0, headers=headers).status_code == 404
    assert next_question(client, other["game_id"], headers=headers).status_code == 404


def test_sprint_timeouts_and_server_side_grace(client):
    data = start(client, difficulty="easy")
    game_id = data["game_id"]
    session = get_session(client, game_id)

    # Клиент прислал вариант уже после лимита — сервер всё равно засчитывает таймаут.
    session.question_started_at = time.time() - 25
    late = answer(client, game_id, 0, correct_option(client, game_id)).json()
    assert late["timed_out"] is True and late["correct"] is False
    assert late["chosen"] is None and late["points"] == 0 and late["score"] == 0
    assert late["correct_index"] == session.questions[0].correct_index
    duplicate = answer(client, game_id, 0, 3).json()
    assert duplicate == late

    assert next_question(client, game_id).status_code == 200
    # Клиент сам прислал option=null (таймер истёк на устройстве).
    timeout = answer(client, game_id, 1, None).json()
    assert timeout["timed_out"] is True and timeout["correct"] is False
    assert timeout["finished"] is False
    assert next_question(client, game_id).status_code == 200

    # После двух промахов серия сброшена, быстрый правильный ответ даёт 150.
    fixed = answer_fast_correct(client, game_id)
    assert fixed["correct"] is True and fixed["points"] == 150 and fixed["streak"] == 1

    # Неверный индекс вопроса отклоняется, пока не наступил следующий.
    assert answer(client, game_id, 0, 0).status_code == 200  # идемпотентно вернёт прошлый ответ
    assert next_question(client, game_id).status_code == 200
    assert answer(client, game_id, 1, 0).status_code == 409
    assert answer(client, game_id, 3, 9).status_code == 422


def test_ladder_full_climb(client):
    first = start(client, mode="ladder", difficulty="hard")  # сложность для лестницы игнорируется
    assert first["mode"] == "ladder"
    assert first["total"] == 10 and first["time_limit_ms"] == LADDER_TIME_MS
    assert first["prize"] == LADDER_PRIZES[0]
    assert first["prizes"] == LADDER_PRIZES
    game_id = first["game_id"]
    seen_difficulties = [first["question"]["difficulty"]]
    data = first
    expected_score = 0
    last = None
    for i in range(10):
        assert data["index"] == i
        assert data["prize"] == LADDER_PRIZES[i]
        assert data["score"] == expected_score
        if i > 0:
            seen_difficulties.append(data["question"]["difficulty"])
        last = answer_fast_correct(client, game_id)
        expected_score += LADDER_PRIZES[i]
        assert last["correct"] is True
        assert last["points"] == LADDER_PRIZES[i]
        assert last["score"] == expected_score
        if i < 9:
            assert last["finished"] is False
            data = next_question(client, game_id).json()
        else:
            assert last["finished"] is True
            assert last["finish_reason"] == "completed"
    assert seen_difficulties == [1, 1, 1, 1, 2, 2, 2, 2, 3, 3]

    summary = last["summary"]
    assert summary["score"] == 64100
    assert summary["correct"] == 10 and summary["total"] == 10
    assert summary["steps_passed"] == 10 and summary["steps_total"] == 10
    assert summary["ladder_completed"] is True
    assert summary["finish_reason"] == "completed"
    assert summary["title"] == "Покоритель лестницы"
    assert summary["xp_gain"] == 260  # 10*10 + min(64100//200, 160)
    assert summary["xp"] == 260
    assert summary["level"] == 2

    profile = client.get("/api/me", headers=H).json()["user"]
    stats = profile["stats"]
    assert stats["games_played"] == 1 and stats["ladder_played"] == 1 and stats["sprint_played"] == 0
    assert stats["best_ladder"] == 64100
    assert stats["total_correct"] == 10 and stats["total_answered"] == 10
    unlocked = {a["id"] for a in profile["achievements"] if a["unlocked"]}
    assert unlocked == {"first_game", "streak_5", "climber"}
    assert profile["recent_games"][0]["mode"] == "ladder"
    assert profile["recent_games"][0]["detail"]["steps_passed"] == 10
    assert profile["recent_games"][0]["detail"]["ladder_completed"] is True


def test_ladder_wrong_answer_stops_the_climb(client):
    headers = guest_headers("ladder_faller")
    first = start(client, mode="ladder", headers=headers)
    game_id = first["game_id"]
    step0 = answer_fast_correct(client, game_id, headers=headers)
    assert step0["finished"] is False and step0["score"] == 100
    assert next_question(client, game_id, headers=headers).status_code == 200
    assert answer(client, game_id, 1, None, headers=headers).json()["timed_out"] is True
    # Таймаут в лестнице — тоже ошибка и завершает подъём.
    session = get_session(client, game_id)
    assert session.finished is True and session.finish_reason == "wrong_answer"
    stored = session.last_answer_response
    assert stored["finished"] is True
    summary = stored["summary"]
    assert summary["finish_reason"] == "wrong_answer"
    assert summary["score"] == 100 and summary["correct"] == 1 and summary["total"] == 2
    assert summary["steps_passed"] == 1 and summary["steps_total"] == 10
    assert summary["ladder_completed"] is False
    assert summary["title"] == "Первый шаг"
    assert summary["accuracy"] == 50.0
    assert summary["xp_gain"] == 10  # 1*10 + min(100//200, 160)
    assert next_question(client, game_id, headers=headers).status_code == 409
    # Повтор ответа на последнем вопросе возвращает тот же финальный ответ.
    assert answer(client, game_id, 1, None, headers=headers).json() == stored

    profile = client.get("/api/me", headers=headers).json()["user"]
    assert profile["stats"]["best_ladder"] == 100
    assert profile["stats"]["games_played"] == 1
    assert profile["recent_games"][0]["detail"]["steps_passed"] == 1
    assert profile["recent_games"][0]["detail"]["ladder_completed"] is False


def test_solo_validation_and_missing_games(client):
    assert client.post("/api/solo/start", json={"mode": "marathon"}, headers=H).status_code == 422
    assert client.post("/api/solo/start", json={"mode": "sprint", "difficulty": "insane"}, headers=H).status_code == 422
    assert client.post("/api/solo/start", json={"mode": "sprint"}).status_code == 401
    assert client.post("/api/solo/nope/answer", json={"index": 0, "option": 0}, headers=H).status_code == 404
    assert client.post("/api/solo/nope/next", headers=H).status_code == 404

    game = start(client)
    other = guest_headers("intruder_0001")
    assert answer(client, game["game_id"], 0, 0, headers=other).status_code == 404
    assert next_question(client, game["game_id"], headers=other).status_code == 404
    # Нельзя перескочить вопрос, не ответив.
    assert next_question(client, game["game_id"]).status_code == 409


def test_leaderboards_ranking_modes_and_me(client):
    alpha = guest_headers("lb_alpha_0001")
    beta = guest_headers("lb_beta_0002")
    gamma = guest_headers("lb_gamma_003")

    def finish_sprint(headers, correct: bool):
        data = start(client, headers=headers)
        game_id = data["game_id"]
        last = None
        for i in range(10):
            session = get_session(client, game_id)
            option = session.questions[session.index].correct_index
            if not correct:
                option = (option + 1) % 4
            last = answer(client, game_id, i, option, headers=headers).json()
            if i < 9:
                next_question(client, game_id, headers=headers)
        return last["summary"]

    finish_sprint(alpha, False)  # 0 очков, но партия сыграна
    finish_sprint(beta, True)  # 1850 очков

    response = client.get("/api/leaderboard", params={"mode": "sprint"}, headers=alpha)
    assert response.status_code == 200
    board = response.json()
    assert board["mode"] == "sprint"
    ids = [e["id"] for e in board["entries"]]
    assert ids == ["guest_lb_beta_0002", "guest_lb_alpha_0001"]
    assert [e["rank"] for e in board["entries"]] == [1, 2]
    assert board["entries"][0]["score"] == 1850 and board["entries"][0]["games"] == 1
    assert board["entries"][0]["is_me"] is False and board["entries"][1]["is_me"] is True
    assert board["entries"][1]["score"] == 0
    assert board["me"]["rank"] == 2 and board["me"]["id"] == "guest_lb_alpha_0001"
    assert board["me"]["is_me"] is True
    for entry in board["entries"]:
        assert set(entry) >= {"rank", "id", "name", "color", "level", "score", "games", "is_me"}

    # limit урезает список, но своё место в рейтинге всё равно известно.
    limited = client.get("/api/leaderboard", params={"mode": "sprint", "limit": 1}, headers=alpha).json()
    assert [e["id"] for e in limited["entries"]] == ["guest_lb_beta_0002"]
    assert limited["me"]["rank"] == 2

    # Дуэлей никто не играл — пустой рейтинг без собственной позиции.
    duel_board = client.get("/api/leaderboard", params={"mode": "duel"}, headers=alpha).json()
    assert duel_board["entries"] == [] and duel_board["me"] is None

    # Игрок без партий в рейтинг не попадает.
    assert client.get("/api/leaderboard", headers=gamma).json()["me"] is None

    # Лестница: лидер тот, кто дошёл выше.
    def finish_ladder(headers, stop_after_correct: int):
        data = start(client, mode="ladder", headers=headers)
        game_id = data["game_id"]
        last = None
        for i in range(10):
            session = get_session(client, game_id)
            option = session.questions[session.index].correct_index
            if i >= stop_after_correct:
                option = (option + 1) % 4
            last = answer(client, game_id, i, option, headers=headers).json()
            if last["finished"]:
                break
            next_question(client, game_id, headers=headers)
        return last["summary"]

    finish_ladder(alpha, 3)  # 100+200+300 = 600
    finish_ladder(beta, 1)  # 100
    ladder_board = client.get("/api/leaderboard", params={"mode": "ladder"}, headers=beta).json()
    assert [(e["id"], e["score"]) for e in ladder_board["entries"]] == [
        ("guest_lb_alpha_0001", 600),
        ("guest_lb_beta_0002", 100),
    ]
    assert ladder_board["me"]["rank"] == 2
    alpha_board = client.get("/api/leaderboard", params={"mode": "ladder"}, headers=alpha).json()
    assert alpha_board["me"]["rank"] == 1

    assert client.get("/api/leaderboard", params={"mode": "unknown"}, headers=alpha).status_code == 422
    assert client.get("/api/leaderboard", params={"mode": "sprint", "limit": 0}, headers=alpha).status_code == 422
    assert client.get("/api/leaderboard").status_code == 401
