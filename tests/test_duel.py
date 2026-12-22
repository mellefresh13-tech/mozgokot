"""WebSocket-дуэль 1×1: лобби, готовность, раунды, реванш, forfeit, переподключение."""
from __future__ import annotations

import time
from contextlib import ExitStack

from fastapi.testclient import TestClient

from tests.conftest import guest_headers, make_init_data

ALICE = "guest_duel_alpha_01"
BOB = "guest_duel_beta_0002"
CAROL = "guest_duel_carol_03"


def wait_state(ws, predicate=None, limit: int = 120) -> dict:
    predicate = predicate or (lambda _s: True)
    for _ in range(limit):
        message = ws.receive_json()
        kind = message.get("type")
        if kind == "error":
            raise AssertionError(f"Неожиданная ошибка сервера: {message}")
        if kind == "state" and predicate(message):
            return message
    raise AssertionError("Не дождались подходящего состояния")


def player(state: dict, player_id: str) -> dict:
    return next(p for p in state["players"] if p["id"] == player_id)


def wait_until(predicate, timeout: float = 2.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


def gid(player_id: str) -> str:
    """Полный id игрока на сервере — «guest_<guestId>»; в hello передаётся только guestId."""
    return player_id[6:] if player_id.startswith("guest_") else player_id


def hello_host(ws, guest_id: str, name: str | None = None) -> dict:
    ws.send_json({"type": "hello", "guestId": gid(guest_id), "create": True, **({"playerName": name} if name else {})})
    state = wait_state(ws)
    assert state["status"] == "waiting" and len(state["players"]) == 1
    return state


def hello_guest(ws, guest_id: str, code: str) -> dict:
    ws.send_json({"type": "hello", "guestId": gid(guest_id), "roomCode": code})
    return wait_state(ws)


def start_match(ws1, ws2, code: str, id1: str = ALICE, id2: str = BOB):
    """Оба игрока в лобби; жмём «Готов» и дожидаемся первого вопроса."""
    ws1.send_json({"type": "ready", "value": True})
    wait_state(ws1, lambda s: s["status"] == "waiting" and player(s, id1)["ready"] and not player(s, id2)["ready"])
    wait_state(ws2, lambda s: s["status"] == "waiting" and player(s, id1)["ready"])
    ws2.send_json({"type": "ready", "value": True})
    cd1 = wait_state(ws1, lambda s: s["status"] == "countdown")
    cd2 = wait_state(ws2, lambda s: s["status"] == "countdown")
    assert cd1["countdown_ends_at_ms"] is not None and cd2["countdown_ends_at_ms"] is not None
    assert player(cd1, id1)["ready"] and player(cd1, id2)["ready"]

    ws1_wait_cd = cd1["countdown_ends_at_ms"] - cd1["server_now_ms"]
    assert 0 < ws1_wait_cd <= cd1["countdown_ms"]
    assert cd1["countdown_ms"] == 80

    play1 = wait_state(ws1, lambda s: s["status"] == "playing" and s["round"]["index"] == 0)
    return play1, wait_state(ws2, lambda s: s["status"] == "playing" and s["round"]["index"] == 0)


def open_room(client, stack, host=ALICE, guest=BOB):
    ws1 = stack.enter_context(client.websocket_connect("/ws/duel"))
    lobby = hello_host(ws1, host)
    code = lobby["code"]
    ws2 = stack.enter_context(client.websocket_connect("/ws/duel"))
    joined = hello_guest(ws2, guest, code)
    host_view = wait_state(ws1, lambda s: len(s["players"]) == 2)
    return ws1, ws2, code, host_view, joined


def assert_round_payload(state: dict, you_id: str, code: str, index: int):
    assert state["you_id"] == you_id
    assert state["code"] == code
    r = state["round"]
    assert r["index"] == index and r["number"] == index + 1 and r["total"] == 7
    assert r["reveal"] is None
    assert len(r["question"]["options"]) == 4 and len(set(r["question"]["options"])) == 4
    assert "correct_index" not in r["question"]
    assert 0 <= r["question"]["difficulty"] <= 3
    left = r["deadline_ms"] - r["started_at_ms"]
    assert state["question_time_ms"] - 5 <= left <= state["question_time_ms"] + 5


# ---------------------------------------------------------------------------
# Ошибки подключения
# ---------------------------------------------------------------------------
def test_ws_bad_hello_and_room_errors(client):
    with client.websocket_connect("/ws/duel") as ws:
        ws.send_json({"type": "ping"})
        err = ws.receive_json()
        assert err["type"] == "error" and err["code"] == "bad_request"

    with client.websocket_connect("/ws/duel") as ws:
        ws.send_json({"type": "hello", "guestId": "x", "create": True})
        err = ws.receive_json()
        assert err["type"] == "error" and err["code"] == "auth_failed"

    with client.websocket_connect("/ws/duel") as ws:
        ws.send_json({"type": "hello", "guestId": "valid_guest_001", "roomCode": "ZZZZZZ"})
        err = ws.receive_json()
        assert err["code"] == "room_not_found"

    with client.websocket_connect("/ws/duel") as ws:
        ws.send_json({"type": "hello", "guestId": "valid_guest_001", "roomCode": "abc"})
        err = ws.receive_json()
        assert err["code"] == "room_not_found"

    with ExitStack() as stack:
        ws1, ws2, code, host_view, joined = open_room(client, stack, "guest_full_host1", "guest_full_guest")
        assert len(code) == 6 and code.isalnum() and code == code.upper()
        assert host_view["host_id"] == "guest_full_host1"
        assert host_view["status"] == "waiting" and host_view["total"] == 7
        assert player(host_view, "guest_full_host1")["is_host"] is True
        assert player(host_view, "guest_full_guest")["is_host"] is False
        assert player(joined, "guest_full_host1")["is_host"] is True
        assert joined["you_id"] == "guest_full_guest"

        with client.websocket_connect("/ws/duel") as ws3:
            ws3.send_json({"type": "hello", "guestId": gid("guest_third_0003"), "roomCode": code})
            err = ws3.receive_json()
            assert err["type"] == "error" and err["code"] == "room_full"

        # Некорректный JSON не рвёт соединение, а возвращает ошибку.
        ws1.send_text("{not json")
        err = ws1.receive_json()
        assert err["type"] == "error" and err["code"] == "bad_request"

        # ping возвращает актуальный снимок состояния.
        ws1.send_json({"type": "ping"})
        pong = wait_state(ws1)
        assert pong["code"] == code and pong["status"] == "waiting"


def test_ws_production_requires_telegram(make_settings):
    app = make_settings(quiz_env="production")
    from app.main import create_app

    with TestClient(create_app(app)) as prod_client:
        with prod_client.websocket_connect("/ws/duel") as ws:
            ws.send_json({"type": "hello", "guestId": "guest_test_0001", "create": True})
            err = ws.receive_json()
            assert err["type"] == "error" and err["code"] == "auth_failed"

        user = {"id": 5150, "first_name": "Тест", "username": "tester"}
        with prod_client.websocket_connect("/ws/duel") as ws:
            ws.send_json({"type": "hello", "initData": make_init_data(user), "create": True})
            state = wait_state(ws)
            assert state["you_id"] == "tg_5150"
            assert state["players"][0]["name"] == "Тест"
            assert state["status"] == "waiting"


# ---------------------------------------------------------------------------
# Лобби
# ---------------------------------------------------------------------------
def test_lobby_ready_rules_and_explicit_leave(client):
    with ExitStack() as stack:
        ws1, ws2, code, _, _ = open_room(client, stack, "guest_lobby_host", "guest_lobby_gu_1")

        # Готовность одного игрока ещё не запускает отсчёт.
        ws1.send_json({"type": "ready", "value": True})
        host_view = wait_state(ws1, lambda s: s["status"] == "waiting" and player(s, "guest_lobby_host")["ready"] is True)
        assert player(host_view, "guest_lobby_gu_1")["ready"] is False
        assert host_view["countdown_ends_at_ms"] is None
        guest_view = wait_state(ws2, lambda s: s["status"] == "waiting" and player(s, "guest_lobby_host")["ready"] is True)
        assert guest_view["countdown_ends_at_ms"] is None

        # Без явного value сервер переключает готовность обратно в false.
        ws1.send_json({"type": "ready"})
        wait_state(ws1, lambda s: player(s, "guest_lobby_host")["ready"] is False)
        wait_state(ws2, lambda s: player(s, "guest_lobby_host")["ready"] is False)

        # Хост выходит из лобби — гость становится хостом.
        ws1.send_json({"type": "leave"})
        left = wait_state(ws2, lambda s: len(s["players"]) == 1 and s["host_id"] == "guest_lobby_gu_1")
        assert left["players"][0]["is_host"] and left["status"] == "waiting"
        assert left["code"] == code

        # Освободившееся место может занять новый игрок.
        with client.websocket_connect("/ws/duel") as ws3:
            ws3.send_json({"type": "hello", "guestId": gid("guest_lobby_third"), "roomCode": code})
            third_view = wait_state(ws3, lambda s: len(s["players"]) == 2)
            assert third_view["you_id"] == "guest_lobby_third"
            assert player(third_view, "guest_lobby_gu_1")["is_host"] is True
            second_view = wait_state(ws2, lambda s: len(s["players"]) == 2)
            assert {p["id"] for p in second_view["players"]} == {"guest_lobby_gu_1", "guest_lobby_third"}


def test_lobby_disconnect_frees_slot_after_grace(client):
    with ExitStack() as stack:
        ws2 = stack.enter_context(client.websocket_connect("/ws/duel"))
        with client.websocket_connect("/ws/duel") as ws1:
            lobby = hello_host(ws1, "guest_dc_host_001")
            code = lobby["code"]
            ws2.send_json({"type": "hello", "guestId": gid("guest_dc_guest_02"), "roomCode": code})
            wait_state(ws2, lambda s: len(s["players"]) == 2)
            wait_state(ws1, lambda s: len(s["players"]) == 2)
        # Хост закрыл соединение: сначала он помечается отключённым, но остаётся в комнате.
        disconnected = wait_state(ws2, lambda s: len(s["players"]) == 2 and not player(s, "guest_dc_host_001")["connected"])
        assert disconnected["status"] == "waiting"
        # После грейс-периода хост удаляется, а гость становится новым хостом.
        promoted = wait_state(ws2, lambda s: len(s["players"]) == 1 and s["host_id"] == "guest_dc_guest_02")
        assert promoted["players"][0]["is_host"] is True

        # Комната снова открыта для второго игрока.
        with client.websocket_connect("/ws/duel") as ws3:
            ws3.send_json({"type": "hello", "guestId": gid("guest_dc_new_0003"), "roomCode": code})
            wait_state(ws3, lambda s: len(s["players"]) == 2)
            wait_state(ws2, lambda s: len(s["players"]) == 2)


# ---------------------------------------------------------------------------
# Полная партия
# ---------------------------------------------------------------------------
def test_full_duel_rematch_forfeit_and_stats(client):
    with ExitStack() as stack:
        ws1, ws2, code, host_view, joined = open_room(client, stack)
        assert host_view["total"] == 7 and host_view["question_time_ms"] == 1500
        assert host_view["reveal_ms"] == 80 and host_view["countdown_ms"] == 80
        assert host_view["status"] == "waiting" and host_view["round"] is None and host_view["result"] is None

        play1, play2 = start_match(ws1, ws2, code)
        assert_round_payload(play1, ALICE, code, 0)
        assert_round_payload(play2, BOB, code, 0)
        assert play1["round"]["question"]["text"] == play2["round"]["question"]["text"]
        assert play1["round"]["question"]["options"] == play2["round"]["question"]["options"]
        assert play1["round"]["deadline_ms"] == play2["round"]["deadline_ms"]

        room = client.app.state.duel.rooms[code]
        score_alice = 0
        score_bob = 0
        finished1 = finished2 = None

        for i in range(7):
            correct = room.questions[i].correct_index
            wrong = (correct + 1) % 4

            ws1.send_json({"type": "answer", "option": correct})
            interim = wait_state(
                ws1,
                lambda s, i=i: s["status"] == "playing"
                and s["round"]["index"] == i
                and s["round"]["reveal"] is None
                and player(s, ALICE)["answered"] is True,
            )
            # Счёт до раскрытия раунда не выдаёт правильность ответа.
            assert player(interim, ALICE)["score"] == score_alice
            assert player(interim, BOB)["answered"] is False
            assert "chosen" not in player(interim, ALICE)
            assert "points" not in player(interim, ALICE)
            assert "is_correct" not in player(interim, ALICE)

            if i == 0:
                # Повторный ответ того же игрока игнорируется.
                ws1.send_json({"type": "answer", "option": wrong})
                ws1.send_json({"type": "answer", "option": 99})
                ws1.send_json({"type": "answer", "option": True})

            ws2.send_json({"type": "answer", "option": wrong})
            rev1 = wait_state(
                ws1,
                lambda s, i=i: s["status"] == "playing" and s["round"]["index"] == i and s["round"]["reveal"] is not None,
            )
            rev2 = wait_state(
                ws2,
                lambda s, i=i: s["status"] == "playing" and s["round"]["index"] == i and s["round"]["reveal"] is not None,
            )
            reveal = rev1["round"]["reveal"]
            assert reveal == rev2["round"]["reveal"]
            assert reveal["correct_index"] == correct
            assert reveal["next_at_ms"] > rev1["server_now_ms"] - 50
            results = reveal["results"]
            assert set(results) == {ALICE, BOB}
            a_res = results[ALICE]
            b_res = results[BOB]
            assert a_res["chosen"] == correct and a_res["is_correct"] is True
            assert 100 <= a_res["points"] <= 150
            assert a_res["elapsed_ms"] >= 0
            assert b_res["chosen"] == wrong and b_res["is_correct"] is False
            assert b_res["points"] == 0 and b_res["elapsed_ms"] >= 0
            score_alice += a_res["points"]
            assert player(rev1, ALICE)["score"] == score_alice
            assert player(rev1, ALICE)["correct"] == i + 1
            assert player(rev1, ALICE)["max_streak"] == i + 1
            assert player(rev2, BOB)["score"] == 0 and player(rev2, BOB)["correct"] == 0
            assert player(rev2, BOB)["max_streak"] == 0

            if i < 6:
                assert reveal["finished"] is False
                n1 = wait_state(
                    ws1,
                    lambda s, i=i: s["status"] == "playing" and s["round"]["index"] == i + 1 and s["round"]["reveal"] is None,
                )
                n2 = wait_state(
                    ws2,
                    lambda s, i=i: s["status"] == "playing" and s["round"]["index"] == i + 1 and s["round"]["reveal"] is None,
                )
                assert player(n1, ALICE)["answered"] is False and player(n1, BOB)["answered"] is False
                assert player(n1, ALICE)["score"] == score_alice and player(n2, BOB)["score"] == 0
            else:
                assert reveal["finished"] is True
                finished1 = wait_state(ws1, lambda s: s["status"] == "finished")
                finished2 = wait_state(ws2, lambda s: s["status"] == "finished")

        assert finished1 is not None and finished2 is not None
        result = finished1["result"]
        assert result == finished2["result"]
        assert finished1["round"]["reveal"]["finished"] is True
        assert result["reason"] == "completed" and result["is_draw"] is False
        assert result["winner_id"] == ALICE
        assert result["duration_ms"] >= 0
        by_id = {p["id"]: p for p in result["players"]}
        assert by_id[ALICE]["outcome"] == "win"
        assert by_id[ALICE]["score"] == score_alice and by_id[ALICE]["correct"] == 7 and by_id[ALICE]["total"] == 7
        assert by_id[ALICE]["max_streak"] == 7
        assert by_id[ALICE]["xp_gain"] == 7 * 10 + 100
        assert by_id[ALICE]["level"] == 2 and by_id[ALICE]["leveled_up"] is True
        assert by_id[BOB]["outcome"] == "loss"
        assert by_id[BOB]["score"] == 0 and by_id[BOB]["correct"] == 0 and by_id[BOB]["total"] == 7
        assert by_id[BOB]["xp_gain"] == 20 and by_id[BOB]["level"] == 1 and by_id[BOB]["leveled_up"] is False

        # Профили и достижения обоих игроков.
        alice = client.get("/api/me", headers=guest_headers(ALICE[6:])).json()["user"]
        bob = client.get("/api/me", headers=guest_headers(BOB[6:])).json()["user"]
        assert alice["stats"]["games_played"] == 1 and alice["stats"]["duel_played"] == 1
        assert alice["stats"]["duel_wins"] == 1
        assert alice["stats"]["total_correct"] == 7 and alice["stats"]["total_answered"] == 7
        assert alice["stats"]["best_streak"] == 7
        assert alice["xp"] == 170 and alice["level"] == 2
        assert {a["id"] for a in alice["achievements"] if a["unlocked"]} == {"first_game", "streak_5", "duelist"}
        recent = alice["recent_games"][0]
        assert recent["mode"] == "duel" and recent["outcome"] == "win" and recent["score"] == score_alice
        assert recent["detail"]["opponent_id"] == BOB and recent["detail"]["reason"] == "completed"
        assert recent["detail"]["room_code"] == code
        assert bob["stats"]["duel_played"] == 1 and bob["stats"]["duel_wins"] == 0
        assert bob["stats"]["total_correct"] == 0 and bob["stats"]["total_answered"] == 7
        assert bob["xp"] == 20 and bob["level"] == 1
        assert {a["id"] for a in bob["achievements"] if a["unlocked"]} == {"first_game"}

        # Рейтинг дуэлей: победа важнее участия.
        board = client.get("/api/leaderboard", params={"mode": "duel"}, headers=guest_headers(BOB[6:])).json()
        assert [(e["id"], e["score"]) for e in board["entries"]] == [(ALICE, 1), (BOB, 0)]
        assert board["me"]["rank"] == 2 and board["me"]["is_me"] is True

        # Реванш по обоюдному согласию.
        ws1.send_json({"type": "rematch"})
        rm1 = wait_state(ws1, lambda s: s["status"] == "finished" and player(s, ALICE)["rematch"] is True)
        assert rm1["result"] == result
        rm2 = wait_state(ws2, lambda s: s["status"] == "finished" and player(s, ALICE)["rematch"] is True)
        assert player(rm2, BOB)["rematch"] is False

        ws2.send_json({"type": "rematch"})
        cd1 = wait_state(ws1, lambda s: s["status"] == "countdown")
        cd2 = wait_state(ws2, lambda s: s["status"] == "countdown")
        assert cd1["result"] is None and cd2["result"] is None
        assert cd1["round"] is None and cd1["countdown_ends_at_ms"] is not None
        assert all(p["score"] == 0 and p["correct"] == 0 and p["rematch"] is False and p["ready"] for p in cd1["players"])

        rp1 = wait_state(ws1, lambda s: s["status"] == "playing" and s["round"]["index"] == 0)
        rp2 = wait_state(ws2, lambda s: s["status"] == "playing" and s["round"]["index"] == 0)
        assert all(p["score"] == 0 and p["answered"] is False for p in rp1["players"])
        assert rp1["you_id"] == ALICE and rp2["you_id"] == BOB
        assert rp1["round"]["reveal"] is None

        # Явный выход во время партии = поражение, соперник получает победу.
        ws1.send_json({"type": "leave"})
        forfeit = wait_state(ws2, lambda s: s["status"] == "finished" and s["result"]["reason"] == "forfeit")
        f_result = forfeit["result"]
        assert f_result["winner_id"] == BOB and f_result["is_draw"] is False
        f_by_id = {p["id"]: p for p in f_result["players"]}
        assert f_by_id[BOB]["outcome"] == "win" and f_by_id[BOB]["xp_gain"] == 100 and f_by_id[BOB]["total"] == 1
        assert f_by_id[ALICE]["outcome"] == "loss" and f_by_id[ALICE]["xp_gain"] == 20
        assert f_by_id[ALICE]["score"] == 0 and f_by_id[BOB]["score"] == 0

        bob = client.get("/api/me", headers=guest_headers(BOB[6:])).json()["user"]
        alice = client.get("/api/me", headers=guest_headers(ALICE[6:])).json()["user"]
        assert bob["stats"]["duel_played"] == 2 and bob["stats"]["duel_wins"] == 1
        assert bob["xp"] == 120 and bob["level"] == 2
        assert bob["recent_games"][0]["outcome"] == "win"
        assert bob["recent_games"][0]["detail"]["reason"] == "forfeit"
        assert alice["stats"]["duel_played"] == 2 and alice["stats"]["duel_wins"] == 1
        assert alice["xp"] == 190 and alice["level"] == 2

        board = client.get("/api/leaderboard", params={"mode": "duel"}, headers=guest_headers(BOB[6:])).json()
        assert [(e["id"], e["score"], e["rank"]) for e in board["entries"]] == [(ALICE, 1, 1), (BOB, 1, 2)]
        assert board["me"]["rank"] == 2

        # Последний игрок выходит — комната удаляется.
        ws2.send_json({"type": "leave"})
        assert wait_until(lambda: code not in client.app.state.duel.rooms)


def test_answer_timeout_reveals_automatically_and_starts_next_round(client):
    with ExitStack() as stack:
        ws1, ws2, code, _, _ = open_room(client, stack, "guest_timeout_a1", "guest_timeout_b2")
        play1, play2 = start_match(ws1, ws2, code, "guest_timeout_a1", "guest_timeout_b2")
        assert play1["round"]["index"] == 0 and play2["round"]["index"] == 0

        started = time.time()
        rev1 = wait_state(ws1, lambda s: s["status"] == "playing" and s["round"]["index"] == 0 and s["round"]["reveal"] is not None)
        elapsed_wall = time.time() - started
        rev2 = wait_state(ws2, lambda s: s["status"] == "playing" and s["round"]["index"] == 0 and s["round"]["reveal"] is not None)
        reveal = rev1["round"]["reveal"]
        assert reveal == rev2["round"]["reveal"]
        assert elapsed_wall >= 1.3, "раунд должен завершиться по таймеру, а не мгновенно"
        for pid in ("guest_timeout_a1", "guest_timeout_b2"):
            res = reveal["results"][pid]
            assert res == {"chosen": None, "is_correct": False, "points": 0, "elapsed_ms": None}
        assert player(rev1, "guest_timeout_a1")["answered"] is True
        assert player(rev1, "guest_timeout_b2")["score"] == 0 and player(rev1, "guest_timeout_a1")["score"] == 0
        assert reveal["finished"] is False

        # Ответ, присланный после раскрытия раунда, игнорируется.
        ws1.send_json({"type": "answer", "option": reveal["correct_index"]})

        n1 = wait_state(ws1, lambda s: s["status"] == "playing" and s["round"]["index"] == 1 and s["round"]["reveal"] is None)
        n2 = wait_state(ws2, lambda s: s["status"] == "playing" and s["round"]["index"] == 1 and s["round"]["reveal"] is None)
        assert n1["round"]["number"] == 2
        assert player(n1, "guest_timeout_a1")["answered"] is False and player(n2, "guest_timeout_b2")["answered"] is False
        assert player(n1, "guest_timeout_a1")["score"] == 0 and player(n2, "guest_timeout_b2")["score"] == 0
        assert all(p["streak"] if "streak" in p else True for p in n1["players"])


def test_disconnect_during_play_forfeits_after_grace(client):
    with ExitStack() as stack:
        ws2 = stack.enter_context(client.websocket_connect("/ws/duel"))
        with client.websocket_connect("/ws/duel") as ws1:
            lobby = hello_host(ws1, "guest_forfeit_h1")
            code = lobby["code"]
            ws2.send_json({"type": "hello", "guestId": gid("guest_forfeit_g2"), "roomCode": code})
            wait_state(ws2, lambda s: len(s["players"]) == 2)
            wait_state(ws1, lambda s: len(s["players"]) == 2)
            start_match(ws1, ws2, code, "guest_forfeit_h1", "guest_forfeit_g2")
        # Соединение хоста закрылось.
        disc = wait_state(
            ws2,
            lambda s: s["status"] == "playing" and player(s, "guest_forfeit_h1")["connected"] is False,
        )
        assert disc["round"]["index"] == 0
        started = time.time()
        finished = wait_state(ws2, lambda s: s["status"] == "finished")
        assert time.time() - started >= 0.2, "форфейт не должен срабатывать мгновенно"
        result = finished["result"]
        assert result["reason"] == "forfeit" and result["winner_id"] == "guest_forfeit_g2" and result["is_draw"] is False
        by_id = {p["id"]: p for p in result["players"]}
        assert by_id["guest_forfeit_g2"]["outcome"] == "win" and by_id["guest_forfeit_g2"]["xp_gain"] == 100
        assert by_id["guest_forfeit_h1"]["outcome"] == "loss" and by_id["guest_forfeit_h1"]["xp_gain"] == 20
        assert by_id["guest_forfeit_g2"]["total"] == 1
        winner = client.get("/api/me", headers=guest_headers(gid("guest_forfeit_g2"))).json()["user"]
        assert winner["stats"]["duel_wins"] == 1 and winner["xp"] == 100
        assert {a["id"] for a in winner["achievements"] if a["unlocked"]} == {"first_game", "duelist"}


def test_reconnect_within_grace_restores_same_player(client):
    with ExitStack() as stack:
        ws2 = stack.enter_context(client.websocket_connect("/ws/duel"))
        with client.websocket_connect("/ws/duel") as ws1:
            lobby = hello_host(ws1, "guest_reconnect_1")
            code = lobby["code"]
            ws2.send_json({"type": "hello", "guestId": gid("guest_reconnect_2"), "roomCode": code})
            wait_state(ws2, lambda s: len(s["players"]) == 2)
            wait_state(ws1, lambda s: len(s["players"]) == 2)
            start_match(ws1, ws2, code, "guest_reconnect_1", "guest_reconnect_2")
            ws1.send_json({"type": "answer", "option": 0})
        # Хост пропал из сети.
        disc = wait_state(
            ws2,
            lambda s: s["status"] == "playing" and player(s, "guest_reconnect_1")["connected"] is False,
        )
        assert disc["round"]["index"] == 0

        # Быстро возвращается с тем же guest id — сервер узнаёт игрока и отменяет форфейт.
        with client.websocket_connect("/ws/duel") as ws1b:
            ws1b.send_json({"type": "hello", "guestId": gid("guest_reconnect_1"), "roomCode": code})
            back = wait_state(ws1b)
            assert back["you_id"] == "guest_reconnect_1"
            assert len(back["players"]) == 2
            assert player(back, "guest_reconnect_1")["connected"] is True
            assert back["code"] == code
            back2 = wait_state(ws2, lambda s: player(s, "guest_reconnect_1")["connected"] is True)
            assert len(back2["players"]) == 2

            # Ждём дольше грейс-периода: комната жива, игрок не удалён, форфейта нет.
            time.sleep(0.45)
            room = client.app.state.duel.rooms[code]
            assert room.status == "playing" and len(room.players) == 2
            assert all(p.connected for p in room.players.values())
            # После переподключения можно продолжать отвечать (если раунд ещё идёт) или
            # просто убедиться, что состояние всё ещё игровое.
            assert room.status in {"playing"}

        # Уже после выхода из блока ws1b (повторное отключение) — снова грейс и форфейт.
        finished = wait_state(ws2, lambda s: s["status"] == "finished")
        assert finished["result"]["reason"] == "forfeit" and finished["result"]["winner_id"] == "guest_reconnect_2"


def test_invalid_actions_do_not_break_room(client):
    with ExitStack() as stack:
        ws1, ws2, code, _, _ = open_room(client, stack, "guest_invalid_01", "guest_invalid_02")
        # rematch в лобби просто возвращает состояние
        ws1.send_json({"type": "rematch"})
        wait_state(ws1, lambda s: s["status"] == "waiting")
        # ответ в лобби игнорируется
        ws1.send_json({"type": "answer", "option": 1})
        ws1.send_json({"type": "unknown"})
        # ready с не-булевым значением переключает готовность
        ws1.send_json({"type": "ready", "value": "yes"})
        wait_state(ws1, lambda s: player(s, "guest_invalid_01")["ready"] is True)
        ws1.send_json({"type": "ready", "value": None})
        wait_state(ws1, lambda s: player(s, "guest_invalid_01")["ready"] is False)
        wait_state(ws2, lambda s: player(s, "guest_invalid_01")["ready"] is False)
        # Комната по-прежнему работоспособна
        play1, _ = start_match(ws1, ws2, code, "guest_invalid_01", "guest_invalid_02")
        assert play1["status"] == "playing"
