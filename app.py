"""Coin Rush Arena - jednoducha server-authoritativni multiplayer hra.

Vsechny hrace a skore spravuje server, klienti dostavaji stav pres SSE
(Server-Sent Events) na /api/events. Stav je v pameti procesu, proto je
v Kubernetes nastaven 1 replika (viz README.md).
"""

from __future__ import annotations

import json
import os
import queue
import random
import threading
import time
import uuid

from flask import Flask, Response, jsonify, request, send_from_directory

WIDTH = 40
HEIGHT = 24
COIN_COUNT = 30
TICK_SECONDS = 0.25
PLAYER_TIMEOUT = 120  # sekund bez aktivity -> hrac je odebran
GOLDEN_VALUE = 10

COLORS = [
    "#ff5d73", "#4dd4ac", "#5aa9ff", "#ffd166", "#c77dff",
    "#ff9f45", "#43e97b", "#f15bb5", "#00d4ff", "#b8f2e6",
]

app = Flask(__name__, static_folder=None)


def clamp(value: int, low: int, high: int) -> int:
    return max(low, min(high, value))


class Arena:
    """Sdileny stav hry, bezpecny pro pristup z vice vlaken."""

    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.players: dict[str, dict] = {}
        self.tokens: dict[str, str] = {}
        self.listeners: dict[str, queue.Queue] = {}
        self.coins: dict[tuple[int, int], int] = {}
        self.golden: dict | None = None
        self._seed_coins()
        threading.Thread(target=self._loop, name="arena-ticker", daemon=True).start()

    # ---------- interni pomucky ----------

    def _free_cell(self) -> tuple[int, int]:
        for _ in range(300):
            cell = (random.randrange(WIDTH), random.randrange(HEIGHT))
            if cell not in self.coins:
                if self.golden and (self.golden["x"], self.golden["y"]) == cell:
                    continue
                return cell
        return (random.randrange(WIDTH), random.randrange(HEIGHT))

    def _seed_coins(self) -> None:
        while len(self.coins) < COIN_COUNT:
            self.coins[self._free_cell()] = random.randint(1, 3)

    def _put_coin(self) -> None:
        self.coins[self._free_cell()] = random.randint(1, 3)

    def _remove_player(self, player_id: str) -> None:
        player = self.players.pop(player_id, None)
        if not player:
            return
        self.tokens.pop(player["token"], None)
        self.listeners.pop(player["token"], None)

    def _touch(self, token: str) -> str | None:
        """Obnovi aktivitu hrace, vrati jeho id nebo None."""
        with self.lock:
            player_id = self.tokens.get(token)
            if player_id and player_id in self.players:
                self.players[player_id]["last_seen"] = time.time()
                return player_id
        return None

    def _snapshot(self) -> dict:
        now = time.time()
        players = []
        for p in self.players.values():
            effect = p["effect"] if p["effect_until"] > now else ""
            players.append({
                "id": p["id"],
                "name": p["name"],
                "x": p["x"],
                "y": p["y"],
                "score": p["score"],
                "color": p["color"],
                "effect": effect,
            })
        players.sort(key=lambda p: (-p["score"], p["name"].lower()))
        return {
            "t": round(now, 2),
            "w": WIDTH,
            "h": HEIGHT,
            "players": players,
            "coins": [{"x": x, "y": y, "v": v} for (x, y), v in self.coins.items()],
            "golden": dict(self.golden) if self.golden else None,
            "leaderboard": [
                {"name": p["name"], "score": p["score"], "id": p["id"]}
                for p in players[:5]
            ],
        }

    def _publish(self) -> None:
        with self.lock:
            snap = self._snapshot()
            for token, listener in list(self.listeners.items()):
                try:
                    listener.put_nowait(snap)
                except queue.Full:
                    # Pomaly klient dostane nejnovejsi stav misto stareho.
                    try:
                        listener.get_nowait()
                    except queue.Empty:
                        pass
                    try:
                        listener.put_nowait(snap)
                    except queue.Full:
                        pass

    def _loop(self) -> None:
        while True:
            time.sleep(TICK_SECONDS)
            with self.lock:
                now = time.time()
                if self.golden and now >= self.golden["until"]:
                    self.golden = None
                if not self.golden and random.random() < 0.02:
                    x, y = self._free_cell()
                    self.golden = {"x": x, "y": y, "until": now + 15}
                for player_id in [
                    pid for pid, p in self.players.items()
                    if now - p["last_seen"] > PLAYER_TIMEOUT
                ]:
                    self._remove_player(player_id)
            self._publish()

    # ---------- verejne operace ----------

    def join(self, raw_name: str) -> tuple[str, str]:
        name = "".join(ch for ch in str(raw_name).strip() if ch.isprintable())[:16]
        if not name:
            name = "Hrac"
        token = uuid.uuid4().hex
        player_id = uuid.uuid4().hex
        with self.lock:
            # uniqueness of the name is not required, color is distributed evenly
            taken_names = {p["name"].lower() for p in self.players.values()}
            if name.lower() in taken_names:
                name = f"{name[:13]}~{random.randint(10, 99)}"
            player = {
                "id": player_id,
                "token": token,
                "name": name,
                "x": random.randrange(WIDTH),
                "y": random.randrange(HEIGHT),
                "score": 0,
                "color": COLORS[len(self.players) % len(COLORS)],
                "effect": "",
                "effect_until": 0,
                "last_seen": time.time(),
            }
            self.players[player_id] = player
            self.tokens[token] = player_id
            self.listeners[token] = queue.Queue(maxsize=8)
        return token, player_id

    def move(self, token: str, dx: int, dy: int) -> bool:
        with self.lock:
            player_id = self._touch(token)
            if not player_id:
                return False
            player = self.players[player_id]
            player["x"] = clamp(player["x"] + clamp(int(dx), -1, 1), 0, WIDTH - 1)
            player["y"] = clamp(player["y"] + clamp(int(dy), -1, 1), 0, HEIGHT - 1)
            x, y = player["x"], player["y"]
            now = time.time()

            value = self.coins.pop((x, y), 0)
            if value:
                player["score"] += value
                player["effect"] = f"+{value}"
                player["effect_until"] = now + 0.8
                self._put_coin()

            if self.golden and (self.golden["x"], self.golden["y"]) == (x, y):
                player["score"] += GOLDEN_VALUE
                player["effect"] = f"+{GOLDEN_VALUE}!"
                player["effect_until"] = now + 1.2
                self.golden = None

            # Predavani: kdyz vstoupis na hrace, ukradnes mu 1 bod.
            for other in self.players.values():
                if (other["id"] != player_id and other["x"] == x and other["y"] == y
                        and other["score"] > 0):
                    other["score"] -= 1
                    player["score"] += 1
                    other["effect"] = "-1"
                    other["effect_until"] = now + 0.8
                    player["effect"] = "+1"
                    player["effect_until"] = now + 0.8
                    break
        return True

    def state(self, token: str) -> dict | None:
        player_id = self._touch(token)
        if not player_id:
            return None
        with self.lock:
            snap = self._snapshot()
        snap["you"] = player_id
        return snap

    def subscribe(self, token: str) -> queue.Queue | None:
        self._touch(token)
        with self.lock:
            return self.listeners.get(token)

    def leave(self, token: str) -> None:
        with self.lock:
            player_id = self.tokens.get(token)
            if player_id:
                self._remove_player(player_id)


arena = Arena()


# ---------- HTTP API ----------

@app.get("/")
def index() -> Response:
    return send_from_directory(os.path.dirname(os.path.abspath(__file__)), "index.html")


@app.get("/healthz")
def healthz() -> Response:
    with arena.lock:
        count = len(arena.players)
    return jsonify({"status": "ok", "players": count})


@app.post("/api/join")
def join() -> Response:
    data = request.get_json(silent=True) or {}
    token, player_id = arena.join(data.get("name", ""))
    return jsonify({"token": token, "id": player_id, "w": WIDTH, "h": HEIGHT})


@app.post("/api/move")
def move() -> Response:
    data = request.get_json(silent=True) or {}
    try:
        dx, dy = int(data.get("dx", 0)), int(data.get("dy", 0))
    except (TypeError, ValueError):
        return jsonify({"error": "dx a dy musi byt cisla"}), 400
    if not arena.move(str(data.get("token", "")), dx, dy):
        return jsonify({"error": "neplatny token"}), 401
    return jsonify({"ok": True})


@app.get("/api/state")
def state() -> Response:
    snap = arena.state(str(request.args.get("token", "")))
    if snap is None:
        return jsonify({"error": "neplatny token"}), 401
    return jsonify(snap)


@app.get("/api/events")
def events() -> Response:
    token = str(request.args.get("token", ""))
    listener = arena.subscribe(token)
    if listener is None:
        return jsonify({"error": "neplatny token"}), 401

    player_id = arena.tokens.get(token)

    def stream():
        yield ": connected\n\n"
        while True:
            try:
                snap = listener.get(timeout=15)
            except queue.Empty:
                if player_id not in arena.tokens.values():
                    break
                yield ": ping\n\n"
                continue
            payload = dict(snap)
            payload["you"] = player_id
            yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"

    headers = {
        "Cache-Control": "no-cache, no-transform",
        "Connection": "keep-alive",
        "X-Accel-Buffering": "no",  # dulezite pro nginx ingress
    }
    return Response(stream(), mimetype="text/event-stream", headers=headers)


@app.post("/api/leave")
def leave() -> Response:
    data = request.get_json(silent=True) or {}
    arena.leave(str(data.get("token", "")))
    return jsonify({"ok": True})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")), threaded=True)
