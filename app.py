"""3D Parkour Arena - Flask server.

Hra bezi v prohlizeci (vlastni perspektivni renderer na canvasu, zadne
externi JS knihovny). Server spravuje:
  - spolecny leaderboard nejlepších casu
  - "duchy" ostatnich hracu (pozice streamovane pres SSE)

Port: 5000.
"""

from __future__ import annotations

import json
import os
import queue
import threading
import time
import uuid

from flask import Flask, Response, jsonify, request, send_from_directory

app = Flask(__name__, static_folder=None)

COLORS = [
    "#78d0ff", "#ff8fa3", "#a78bfa", "#7ee787", "#ffd166",
    "#ff9f68", "#5eead4", "#f9a8d4",
]
PLAYER_TIMEOUT = 6.0
TICK_SECONDS = 0.2
MAX_TIMES = 10


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


class GhostServer:
    """Pozice hracu pro vzajemne zobrazeni jako polopruhledne duchy."""

    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.players: dict[str, dict] = {}
        self.listeners: dict[str, queue.Queue] = {}
        threading.Thread(target=self._loop, name="ghost-ticker", daemon=True).start()

    def join(self, raw_name: str) -> tuple[str, str]:
        name = "".join(ch for ch in str(raw_name).strip() if ch.isprintable())[:16]
        if not name:
            name = "Hrac"
        token = uuid.uuid4().hex
        player_id = uuid.uuid4().hex
        with self.lock:
            self.players[token] = {
                "id": player_id,
                "name": name,
                "x": 0.0,
                "y": 0.0,
                "z": 2.0,
                "color": COLORS[len(self.players) % len(COLORS)],
                "last_seen": time.time(),
                "finished": False,
                "time": 0.0,
            }
            self.listeners[token] = queue.Queue(maxsize=6)
        return token, player_id

    def update(self, token: str, data: dict) -> bool:
        with self.lock:
            player = self.players.get(token)
            if not player:
                return False
            try:
                player["x"] = clamp(float(data.get("x", 0)), -30, 230)
                player["y"] = clamp(float(data.get("y", 0)), -30, 40)
                player["z"] = clamp(float(data.get("z", 0)), -30, 230)
                player["time"] = clamp(float(data.get("time", 0)), 0, 3600)
            except (TypeError, ValueError):
                return False
            player["finished"] = bool(data.get("finished", False))
            player["last_seen"] = time.time()
        return True

    def snapshot(self) -> dict:
        with self.lock:
            players = [
                {k: p[k] for k in ("id", "name", "x", "y", "z", "color", "finished", "time")}
                for p in self.players.values()
            ]
        return {"players": players, "online": len(players)}

    def subscribe(self, token: str) -> queue.Queue | None:
        with self.lock:
            player = self.players.get(token)
            if not player:
                return None
            player["last_seen"] = time.time()
            return self.listeners.get(token)

    def _loop(self) -> None:
        while True:
            time.sleep(TICK_SECONDS)
            now = time.time()
            with self.lock:
                for token in [t for t, p in self.players.items() if now - p["last_seen"] > PLAYER_TIMEOUT]:
                    self.players.pop(token, None)
                    self.listeners.pop(token, None)
                snap = self.snapshot()
                for listener in list(self.listeners.values()):
                    try:
                        listener.put_nowait(snap)
                    except queue.Full:
                        try:
                            listener.get_nowait()
                        except queue.Empty:
                            pass
                        try:
                            listener.put_nowait(snap)
                        except queue.Full:
                            pass
            # snapshot() pouziva RLock, takze je bezpecne i uvnitr locku


ghosts = GhostServer()

times_lock = threading.Lock()
best_times: list[dict] = []


# ---------- HTTP API ----------

@app.get("/")
def index() -> Response:
    return send_from_directory(
        os.path.dirname(os.path.abspath(__file__)), "index.html"
    )


@app.get("/healthz")
def healthz() -> Response:
    with times_lock:
        records = len(best_times)
    with ghosts.lock:
        online = len(ghosts.players)
    return jsonify({"status": "ok", "records": records, "online": online})


@app.post("/api/join")
def join() -> Response:
    data = request.get_json(silent=True) or {}
    token, player_id = ghosts.join(data.get("name", ""))
    return jsonify({"token": token, "id": player_id})


@app.post("/api/position")
def position() -> Response:
    data = request.get_json(silent=True) or {}
    if not ghosts.update(str(data.get("token", "")), data):
        return jsonify({"error": "neplatny token"}), 401
    return jsonify({"ok": True})


@app.get("/api/ghosts")
def ghost_stream() -> Response:
    token = str(request.args.get("token", ""))
    listener = ghosts.subscribe(token)
    if listener is None:
        return jsonify({"error": "neplatny token"}), 401

    def stream():
        yield ": connected\n\n"
        while True:
            try:
                snap = listener.get(timeout=15)
            except queue.Empty:
                with ghosts.lock:
                    alive = token in ghosts.players
                if not alive:
                    break
                yield ": ping\n\n"
                continue
            yield "data: " + json.dumps(snap, ensure_ascii=False) + "\n\n"

    headers = {
        "Cache-Control": "no-cache, no-transform",
        "Connection": "keep-alive",
        "X-Accel-Buffering": "no",
    }
    return Response(stream(), mimetype="text/event-stream", headers=headers)


@app.get("/api/times")
def get_times() -> Response:
    with times_lock:
        return jsonify({"times": list(best_times)})


@app.post("/api/times")
def add_time() -> Response:
    data = request.get_json(silent=True) or {}
    name = "".join(ch for ch in str(data.get("name", "")).strip() if ch.isprintable())[:16]
    if not name:
        name = "Hrac"
    try:
        seconds = float(data.get("time", 0))
    except (TypeError, ValueError):
        return jsonify({"error": "neplatny cas"}), 400
    if not (0 < seconds < 3600):
        return jsonify({"error": "cas mimo rozsah"}), 400
    deaths = max(0, min(999, int(data.get("deaths", 0) or 0)))

    entry = {"name": name, "time": round(seconds, 2), "deaths": deaths}
    with times_lock:
        best_times.append(entry)
        best_times.sort(key=lambda e: e["time"])
        del best_times[MAX_TIMES:]
        rank = next((i + 1 for i, e in enumerate(best_times) if e is entry), None)
        return jsonify({"rank": rank, "times": list(best_times)})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")), threaded=True)
