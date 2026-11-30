"""3D Parkour Arena - Flask server pro 3D parkour hru.

Hra bezi v prohlizeci (vlastni perspektivni renderer na canvasu, zadne
externi JS knihovny). Server pouze serve-uje stranku a spravuje spolecny
leaderboard nejlepších casu. Port: 5000.
"""

from __future__ import annotations

import os
import threading

from flask import Flask, Response, jsonify, request, send_from_directory

app = Flask(__name__, static_folder=None)
lock = threading.Lock()
best_times: list[dict] = []
MAX_TIMES = 10


@app.get("/")
def index() -> Response:
    return send_from_directory(
        os.path.dirname(os.path.abspath(__file__)), "index.html"
    )


@app.get("/healthz")
def healthz() -> Response:
    with lock:
        count = len(best_times)
    return jsonify({"status": "ok", "records": count})


@app.get("/api/times")
def get_times() -> Response:
    with lock:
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
    with lock:
        best_times.append(entry)
        best_times.sort(key=lambda e: e["time"])
        del best_times[MAX_TIMES:]
        rank = next(
            (i + 1 for i, e in enumerate(best_times) if e is entry), None
        )
        return jsonify({"rank": rank, "times": list(best_times)})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")), threaded=True)
