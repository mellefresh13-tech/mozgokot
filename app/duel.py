"""Онлайн-дуэль 1×1 в реальном времени через WebSocket.

Состояние комнат живёт в памяти процесса: для одного инстанса этого достаточно.
Сервер присылает клиентам полные снимки состояния (state), поэтому переподключение
и перерисовка интерфейса не зависят от порядка отдельных событий.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import secrets
import time
from dataclasses import dataclass, field

from fastapi import WebSocket, WebSocketDisconnect

from .auth import AuthError, Identity, resolve_identity
from .config import Settings
from .db import Database, level_for_xp
from .questions import QuestionBank, make_client_question

logger = logging.getLogger("mozgokot.duel")

DUEL_COUNT = 7
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
CODE_RE = re.compile(r"^[A-Z0-9]{6}$")
ROOM_TTL_SECONDS = 6 * 60 * 60
FINISHED_TTL_SECONDS = 30 * 60
WAITING_TTL_SECONDS = 60 * 60


class DuelError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class DuelQuestion:
    text: str
    options: list[str]
    correct_index: int
    difficulty: int


@dataclass
class DuelPlayer:
    id: str
    name: str
    color: int
    ws: WebSocket | None = None
    connected: bool = False
    ready: bool = False
    score: int = 0
    correct: int = 0
    max_streak: int = 0
    streak: int = 0
    answered: bool = False
    chosen: int | None = None
    is_correct: bool = False
    elapsed_ms: int | None = None
    points: int = 0
    rematch: bool = False
    outcome: str | None = None
    xp_gain: int = 0
    level: int | None = None


@dataclass
class DuelRound:
    index: int
    question: DuelQuestion
    started_at: float
    deadline: float
    reveal: bool = False
    reveal_at: float | None = None
    next_at: float | None = None
    finished_after_reveal: bool = False


@dataclass
class DuelRoom:
    code: str
    host_id: str
    players: dict[str, DuelPlayer]
    created_at: float
    updated_at: float
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    status: str = "waiting"  # waiting | countdown | playing | finished
    seq: int = 0
    questions: list[DuelQuestion] = field(default_factory=list)
    round: DuelRound | None = None
    result: dict | None = None
    countdown_ends_at: float | None = None
    game_started_at: float | None = None
    tasks: set[asyncio.Task] = field(default_factory=set)
    grace_tasks: dict[str, asyncio.Task] = field(default_factory=dict)


class DuelManager:
    def __init__(self, bank: QuestionBank, db: Database, settings: Settings) -> None:
        self.bank = bank
        self.db = db
        self.settings = settings
        self.question_ms = max(200, int(settings.duel_question_ms))
        self.countdown_ms = max(50, int(settings.duel_countdown_ms))
        self.reveal_ms = max(50, int(settings.duel_reveal_ms))
        self.grace_ms = max(50, int(settings.duel_grace_ms))
        self.rooms: dict[str, DuelRoom] = {}
        self._global_lock = asyncio.Lock()

    # --- WebSocket-обработчик --------------------------------------------
    async def handle(self, ws: WebSocket) -> None:
        await ws.accept()
        room: DuelRoom | None = None
        player: DuelPlayer | None = None
        try:
            try:
                hello = await asyncio.wait_for(ws.receive_json(), timeout=15)
            except (asyncio.TimeoutError, json.JSONDecodeError, KeyError, TypeError):
                await self._safe_send(ws, {"type": "error", "code": "bad_request", "message": "Некорректное подключение"})
                await ws.close(code=1008)
                return
            if not isinstance(hello, dict) or hello.get("type") != "hello":
                await self._safe_send(ws, {"type": "error", "code": "bad_request", "message": "Ожидалось приветствие"})
                await ws.close(code=1008)
                return

            try:
                identity = resolve_identity(
                    self.settings,
                    init_data=hello.get("initData"),
                    guest_id=hello.get("guestId"),
                    player_name=hello.get("playerName"),
                )
            except AuthError as exc:
                await self._safe_send(ws, {"type": "error", "code": "auth_failed", "message": str(exc)})
                await ws.close(code=1008)
                return

            self.db.ensure_user(identity)
            async with self._global_lock:
                self._prune_rooms(time.time())
                try:
                    if hello.get("create"):
                        room = self._create_room(identity, ws)
                    else:
                        room = self._join_room(str(hello.get("roomCode") or ""), identity, ws)
                except DuelError as exc:
                    await self._safe_send(ws, {"type": "error", "code": exc.code, "message": exc.message})
                    await ws.close(code=1008)
                    return
                player = room.players[identity.id]

            async with room.lock:
                self._detach_grace(room, player.id)
                await self._broadcast_state(room)

            while True:
                try:
                    raw = await ws.receive_json()
                except WebSocketDisconnect:
                    break
                except (json.JSONDecodeError, KeyError, TypeError):
                    await self._safe_send(ws, {"type": "error", "code": "bad_request", "message": "Некорректное сообщение"})
                    continue
                if not isinstance(raw, dict):
                    continue
                should_close = False
                async with room.lock:
                    if self.rooms.get(room.code) is not room:
                        break
                    should_close = await self._handle_message(room, player, raw)
                if should_close:
                    break
        except WebSocketDisconnect:
            pass
        except Exception:  # noqa: BLE001 - соединение не должно ронять сервер
            logger.exception("Ошибка в дуэльном соединении")
        finally:
            if room is not None and player is not None and player.ws is ws:
                try:
                    async with room.lock:
                        if self.rooms.get(room.code) is room and player.ws is ws:
                            await self._on_disconnect(room, player)
                except Exception:  # noqa: BLE001
                    logger.exception("Ошибка при отключении игрока")
            try:
                await ws.close()
            except Exception:  # noqa: BLE001
                pass

    # --- Комнаты ---------------------------------------------------------
    def _new_code(self) -> str:
        for _ in range(50):
            code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(6))
            if code not in self.rooms:
                return code
        raise DuelError("server_busy", "Не удалось создать комнату, попробуйте ещё раз")

    def _create_room(self, identity: Identity, ws: WebSocket) -> DuelRoom:
        now = time.time()
        code = self._new_code()
        player = DuelPlayer(id=identity.id, name=identity.name, color=identity.color, ws=ws, connected=True)
        room = DuelRoom(code=code, host_id=identity.id, players={identity.id: player}, created_at=now, updated_at=now)
        self.rooms[code] = room
        return room

    def _join_room(self, raw_code: str, identity: Identity, ws: WebSocket) -> DuelRoom:
        code = raw_code.strip().upper()
        if not CODE_RE.match(code):
            raise DuelError("room_not_found", "Введите шестизначный код комнаты")
        room = self.rooms.get(code)
        if not room:
            raise DuelError("room_not_found", "Комната не найдена. Проверьте код или создайте новую.")
        now = time.time()
        existing = room.players.get(identity.id)
        if existing is not None:
            # Переподключение того же игрока (перезагрузка страницы, обрыв связи).
            existing.ws = ws
            existing.connected = True
            existing.name = identity.name
            existing.color = identity.color
            return room
        if len(room.players) >= 2:
            raise DuelError("room_full", "В этой комнате уже два игрока")
        if room.status != "waiting":
            raise DuelError("room_in_progress", "Дуэль уже началась. Создайте новую комнату.")
        player = DuelPlayer(
            id=identity.id,
            name=identity.name,
            color=identity.color,
            ws=ws,
            connected=True,
        )
        room.players[identity.id] = player
        room.updated_at = now
        return room

    def _prune_rooms(self, now: float) -> None:
        for code, room in list(self.rooms.items()):
            age = now - room.updated_at
            expired = (
                age > ROOM_TTL_SECONDS
                or (room.status == "finished" and age > FINISHED_TTL_SECONDS)
                or (room.status == "waiting" and age > WAITING_TTL_SECONDS and not any(p.connected for p in room.players.values()))
            )
            if expired:
                self._drop_room(room)

    def _drop_room(self, room: DuelRoom) -> None:
        self.rooms.pop(room.code, None)
        for task in list(room.tasks) + list(room.grace_tasks.values()):
            if not task.done():
                task.cancel()
        room.tasks.clear()
        room.grace_tasks.clear()

    def _alive(self, room: DuelRoom) -> bool:
        return self.rooms.get(room.code) is room

    def _track(self, room: DuelRoom, task: asyncio.Task) -> None:
        room.tasks.add(task)
        task.add_done_callback(room.tasks.discard)

    def _detach_grace(self, room: DuelRoom, player_id: str) -> None:
        task = room.grace_tasks.pop(player_id, None)
        if task and not task.done():
            task.cancel()

    # --- Отправка состояния ----------------------------------------------
    async def _safe_send(self, ws: WebSocket | None, payload: dict) -> None:
        if ws is None:
            return
        try:
            await ws.send_json(payload)
        except Exception:  # noqa: BLE001 - разрыв обработает цикл приёма
            pass

    async def _send_state(self, room: DuelRoom, player: DuelPlayer) -> None:
        if player.ws is not None and player.connected:
            await self._safe_send(player.ws, self._snapshot(room, player.id))

    async def _broadcast_state(self, room: DuelRoom) -> None:
        room.updated_at = time.time()
        for player in room.players.values():
            await self._send_state(room, player)

    def _snapshot(self, room: DuelRoom, viewer_id: str) -> dict:
        now = time.time()
        round_payload = None
        if room.round is not None:
            r = room.round
            round_payload = {
                "index": r.index,
                "number": r.index + 1,
                "total": DUEL_COUNT,
                "question": {
                    "text": r.question.text,
                    "options": r.question.options,
                    "difficulty": r.question.difficulty,
                },
                "started_at_ms": int(r.started_at * 1000),
                "deadline_ms": int(r.deadline * 1000),
                "reveal": None,
            }
            if r.reveal:
                round_payload["reveal"] = {
                    "correct_index": r.question.correct_index,
                    "next_at_ms": int((r.next_at or now) * 1000),
                    "finished": r.finished_after_reveal,
                    "results": {
                        pid: {
                            "chosen": p.chosen,
                            "is_correct": p.is_correct,
                            "points": p.points,
                            "elapsed_ms": p.elapsed_ms,
                        }
                        for pid, p in room.players.items()
                    },
                }

        r = room.round
        revealing = r is not None and r.reveal
        players_payload = [
            {
                "id": p.id,
                "name": p.name,
                "color": p.color,
                "connected": p.connected,
                "ready": p.ready,
                "score": p.score,
                "correct": p.correct,
                "max_streak": p.max_streak,
                "answered": p.answered,
                "is_host": p.id == room.host_id,
                "rematch": p.rematch,
            }
            for p in room.players.values()
        ]
        if room.status == "playing" and revealing is False:
            # До показа ответа не раскрываем, верно ли ответил соперник (по прибавке к счёту).
            for item, p in zip(players_payload, room.players.values()):
                if p.answered and p.is_correct:
                    item["score"] = p.score - p.points

        return {
            "type": "state",
            "you_id": viewer_id,
            "code": room.code,
            "host_id": room.host_id,
            "status": room.status,
            "total": DUEL_COUNT,
            "question_time_ms": self.question_ms,
            "reveal_ms": self.reveal_ms,
            "countdown_ms": self.countdown_ms,
            "server_now_ms": int(now * 1000),
            "countdown_ends_at_ms": int(room.countdown_ends_at * 1000) if room.countdown_ends_at else None,
            "players": players_payload,
            "round": round_payload,
            "result": room.result,
        }

    # --- Обработка сообщений ---------------------------------------------
    async def _handle_message(self, room: DuelRoom, player: DuelPlayer, data: dict) -> bool:
        msg_type = data.get("type")
        if msg_type == "ping":
            await self._send_state(room, player)
            return False
        if msg_type == "ready":
            if room.status != "waiting" or len(room.players) != 2:
                await self._send_state(room, player)
                return False
            value = data.get("value")
            player.ready = (not player.ready) if not isinstance(value, bool) else value
            room.updated_at = time.time()
            if all(p.connected and p.ready for p in room.players.values()):
                await self._begin_countdown(room, room.seq + 1, reset_players=False)
            else:
                await self._broadcast_state(room)
            return False
        if msg_type == "rematch":
            if room.status == "finished" and len(room.players) == 2:
                player.rematch = True
                if all(p.connected and p.rematch for p in room.players.values()):
                    await self._begin_countdown(room, room.seq + 1, reset_players=True)
                else:
                    await self._broadcast_state(room)
            else:
                await self._send_state(room, player)
            return False
        if msg_type == "answer":
            if room.status == "playing":
                await self._record_answer(room, player, data.get("option"))
            return False
        if msg_type == "leave":
            await self._explicit_leave(room, player)
            return True
        return False

    # --- Запуск и ход дуэли ----------------------------------------------
    def _make_questions(self) -> list[DuelQuestion]:
        picked = self.bank.sample(DUEL_COUNT, "mixed")
        result: list[DuelQuestion] = []
        for q in picked:
            payload, correct_index = make_client_question(q)
            result.append(
                DuelQuestion(
                    text=payload["text"],
                    options=payload["options"],
                    correct_index=correct_index,
                    difficulty=payload["difficulty"],
                )
            )
        return result

    async def _begin_countdown(self, room: DuelRoom, token: int, *, reset_players: bool) -> None:
        now = time.time()
        room.seq = token
        room.status = "countdown"
        room.result = None
        room.round = None
        room.game_started_at = None
        room.countdown_ends_at = now + self.countdown_ms / 1000
        room.questions = self._make_questions()
        for p in room.players.values():
            p.score = 0
            p.correct = 0
            p.max_streak = 0
            p.streak = 0
            p.answered = False
            p.chosen = None
            p.is_correct = False
            p.elapsed_ms = None
            p.points = 0
            p.rematch = False
            p.outcome = None
            p.xp_gain = 0
            p.ready = True
        _ = reset_players  # флаг оставлен для читаемости вызовов
        await self._broadcast_state(room)
        task = asyncio.create_task(self._countdown_flow(room, token))
        self._track(room, task)

    async def _countdown_flow(self, room: DuelRoom, token: int) -> None:
        try:
            await asyncio.sleep(self.countdown_ms / 1000)
        except asyncio.CancelledError:
            return
        async with room.lock:
            if not self._alive(room) or room.status != "countdown" or room.seq != token:
                return
            if len(room.players) != 2 or not all(p.connected for p in room.players.values()):
                room.status = "waiting"
                room.countdown_ends_at = None
                for p in room.players.values():
                    p.ready = False
                await self._broadcast_state(room)
                return
            await self._start_round(room, 0, token)

    async def _start_round(self, room: DuelRoom, index: int, expected_token: int) -> None:
        if not self._alive(room) or room.seq != expected_token:
            return
        if room.status not in {"countdown", "playing"}:
            return
        if index >= len(room.questions):
            return
        now = time.time()
        room.seq = expected_token + 1
        token = room.seq
        room.status = "playing"
        room.countdown_ends_at = None
        if room.game_started_at is None:
            room.game_started_at = now
        for p in room.players.values():
            p.answered = False
            p.chosen = None
            p.is_correct = False
            p.elapsed_ms = None
            p.points = 0
        room.round = DuelRound(
            index=index,
            question=room.questions[index],
            started_at=now,
            deadline=now + self.question_ms / 1000,
        )
        await self._broadcast_state(room)
        delay = max(0.0, room.round.deadline - time.time()) + 0.12
        task = asyncio.create_task(self._question_timeout(room, token, index, delay))
        self._track(room, task)

    async def _question_timeout(self, room: DuelRoom, token: int, index: int, delay: float) -> None:
        try:
            await asyncio.sleep(delay)
        except asyncio.CancelledError:
            return
        async with room.lock:
            if not self._alive(room) or room.status != "playing" or room.seq != token:
                return
            if room.round is None or room.round.index != index or room.round.reveal:
                return
            if all(p.answered for p in room.players.values()) and len(room.players) == 2:
                return
            await self._reveal_round(room)

    async def _record_answer(self, room: DuelRoom, player: DuelPlayer, option: object) -> None:
        r = room.round
        if r is None or r.reveal or room.status != "playing" or player.answered:
            return
        if isinstance(option, bool) or not isinstance(option, int) or option not in (0, 1, 2, 3):
            return
        now = time.time()
        if now > r.deadline + 0.35:
            return
        elapsed_ms = max(0, int((now - r.started_at) * 1000))
        within_time = elapsed_ms <= self.question_ms + 200
        is_correct = option == r.question.correct_index and within_time
        points = 0
        if is_correct:
            ratio = max(0.0, min(1.0, 1.0 - elapsed_ms / self.question_ms))
            points = 100 + round(50 * ratio)
            player.streak += 1
            player.max_streak = max(player.max_streak, player.streak)
            player.correct += 1
        else:
            player.streak = 0
        player.answered = True
        player.chosen = option
        player.is_correct = is_correct
        player.elapsed_ms = elapsed_ms
        player.points = points
        player.score += points
        room.updated_at = now

        if len(room.players) == 2 and all(p.answered for p in room.players.values()):
            await self._reveal_round(room)
        else:
            await self._broadcast_state(room)

    async def _reveal_round(self, room: DuelRoom) -> None:
        if room.status != "playing" or room.round is None or room.round.reveal:
            return
        now = time.time()
        r = room.round
        for p in room.players.values():
            if not p.answered:
                p.answered = True
                p.chosen = None
                p.is_correct = False
                p.elapsed_ms = None
                p.points = 0
                p.streak = 0
        r.reveal = True
        r.reveal_at = now
        r.next_at = now + self.reveal_ms / 1000
        r.finished_after_reveal = r.index >= DUEL_COUNT - 1
        room.updated_at = now
        await self._broadcast_state(room)
        task = asyncio.create_task(self._advance_after_reveal(room, room.seq, r.index, self.reveal_ms / 1000))
        self._track(room, task)

    async def _advance_after_reveal(self, room: DuelRoom, token: int, index: int, delay: float) -> None:
        try:
            await asyncio.sleep(delay)
        except asyncio.CancelledError:
            return
        async with room.lock:
            if not self._alive(room) or room.status != "playing" or room.seq != token:
                return
            if room.round is None or room.round.index != index or not room.round.reveal:
                return
            if room.round.finished_after_reveal:
                await self._finish_room(room, reason="completed", forced_winner=None)
            else:
                await self._start_round(room, index + 1, token)

    async def _finish_room(self, room: DuelRoom, *, reason: str, forced_winner: str | None) -> None:
        if room.status == "finished":
            return
        now = time.time()
        room.seq += 1
        room.countdown_ends_at = None
        players = list(room.players.values())

        if forced_winner is not None:
            winner_id: str | None = forced_winner
        elif len(players) < 2:
            winner_id = players[0].id if players else None
        else:
            a, b = players[0], players[1]
            if a.score > b.score:
                winner_id = a.id
            elif b.score > a.score:
                winner_id = b.id
            else:
                winner_id = None

        if reason == "completed":
            total_rounds = DUEL_COUNT
        elif room.round is not None:
            total_rounds = room.round.index + 1
        else:
            total_rounds = 0
        duration_ms = max(0, int((now - (room.game_started_at or now)) * 1000))

        result_players = []
        for p in players:
            if winner_id is None:
                outcome = "draw"
            elif p.id == winner_id:
                outcome = "win"
            else:
                outcome = "loss"
            other = next((x for x in players if x.id != p.id), None)
            try:
                rec = self.db.record_duel(
                    p.id,
                    score=p.score,
                    correct=p.correct,
                    total=total_rounds,
                    max_streak=p.max_streak,
                    duration_ms=duration_ms,
                    outcome=outcome,
                    detail={
                        "opponent_id": other.id if other else None,
                        "opponent_name": other.name if other else None,
                        "reason": reason,
                        "room_code": room.code,
                    },
                )
            except KeyError:
                rec = {"xp_gain": 0, "level": level_for_xp(0), "leveled_up": False}
            p.outcome = outcome
            p.xp_gain = rec["xp_gain"]
            p.level = rec["level"]
            p.rematch = False
            result_players.append(
                {
                    "id": p.id,
                    "name": p.name,
                    "color": p.color,
                    "score": p.score,
                    "correct": p.correct,
                    "total": total_rounds,
                    "max_streak": p.max_streak,
                    "outcome": outcome,
                    "xp_gain": rec["xp_gain"],
                    "level": rec["level"],
                    "leveled_up": rec["leveled_up"],
                }
            )

        room.status = "finished"
        room.result = {
            "reason": reason,
            "winner_id": winner_id,
            "is_draw": winner_id is None,
            "duration_ms": duration_ms,
            "players": result_players,
        }
        room.updated_at = now
        await self._broadcast_state(room)

    # --- Отключения и выход ----------------------------------------------
    async def _on_disconnect(self, room: DuelRoom, player: DuelPlayer) -> None:
        player.ws = None
        player.connected = False
        room.updated_at = time.time()
        await self._broadcast_state(room)
        self._detach_grace(room, player.id)
        task = asyncio.create_task(self._grace_flow(room, player.id, self.grace_ms / 1000))
        room.grace_tasks[player.id] = task
        task.add_done_callback(lambda _t, pid=player.id: room.grace_tasks.pop(pid, None) if room.grace_tasks.get(pid) is _t else None)

    async def _grace_flow(self, room: DuelRoom, player_id: str, delay: float) -> None:
        try:
            await asyncio.sleep(delay)
        except asyncio.CancelledError:
            return
        async with room.lock:
            if not self._alive(room):
                return
            player = room.players.get(player_id)
            if player is None or player.connected:
                return
            now = time.time()

            if room.status in {"waiting", "countdown"}:
                room.players.pop(player_id, None)
                if not room.players:
                    self._drop_room(room)
                    return
                if room.host_id == player_id:
                    room.host_id = next(iter(room.players))
                if room.status == "countdown":
                    room.status = "waiting"
                    room.seq += 1
                    room.countdown_ends_at = None
                    for p in room.players.values():
                        p.ready = False
                room.updated_at = now
                await self._broadcast_state(room)
                return

            if room.status == "playing":
                connected = [p for p in room.players.values() if p.connected]
                if not connected:
                    self._drop_room(room)
                    return
                winner = connected[0].id
                await self._finish_room(room, reason="forfeit", forced_winner=winner)
                return

            if room.status == "finished":
                if not any(p.connected for p in room.players.values()):
                    self._drop_room(room)
                else:
                    for p in room.players.values():
                        if not p.connected:
                            p.rematch = False
                    await self._broadcast_state(room)

    async def _explicit_leave(self, room: DuelRoom, player: DuelPlayer) -> None:
        """Игрок нажал «Выйти»: в лобби выходим сразу, в игре — поражение."""
        self._detach_grace(room, player.id)
        player.ws = None
        player.connected = False
        player.rematch = False
        room.updated_at = time.time()

        if room.status in {"waiting", "countdown"}:
            room.players.pop(player.id, None)
            if not room.players:
                self._drop_room(room)
                return
            if room.host_id == player.id:
                room.host_id = next(iter(room.players))
            if room.status == "countdown":
                room.status = "waiting"
                room.seq += 1
                room.countdown_ends_at = None
                room.questions = []
                room.round = None
                for p in room.players.values():
                    p.ready = False
            await self._broadcast_state(room)
            return

        if room.status == "playing":
            connected = [p for p in room.players.values() if p.connected]
            if connected:
                await self._finish_room(room, reason="forfeit", forced_winner=connected[0].id)
            else:
                self._drop_room(room)
            return

        if room.status == "finished":
            if not any(p.connected for p in room.players.values()):
                self._drop_room(room)
            else:
                await self._broadcast_state(room)

    async def shutdown(self) -> None:
        for room in list(self.rooms.values()):
            self._drop_room(room)
