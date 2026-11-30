import unittest

from app import app


class ParkourApiTest(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def test_health(self):
        res = self.client.get("/healthz")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.get_json()["status"], "ok")

    def test_index(self):
        res = self.client.get("/")
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"3D Parkour Arena", res.data)
        res.close()

    def test_ghost_join_and_position(self):
        joined = self.client.post("/api/join", json={"name": "Duch"})
        self.assertEqual(joined.status_code, 200)
        token = joined.get_json()["token"]

        moved = self.client.post("/api/position", json={
            "token": token, "x": 1.5, "y": 2, "z": 34, "finished": False, "time": 3.2,
        })
        self.assertEqual(moved.status_code, 200)

        health = self.client.get("/healthz").get_json()
        self.assertGreaterEqual(health["online"], 1)

    def test_invalid_position_token(self):
        res = self.client.post("/api/position", json={"token": "nope", "x": 0, "y": 0, "z": 0})
        self.assertEqual(res.status_code, 401)

    def test_times_are_sorted(self):
        self.client.post("/api/times", json={"name": "Pomalý", "time": 42.5, "deaths": 3})
        res = self.client.post("/api/times", json={"name": "Rychlý", "time": 9.9, "deaths": 0})
        body = res.get_json()
        self.assertEqual(body["times"][0]["name"], "Rychlý")
        self.assertIsInstance(body["rank"], int)

    def test_invalid_time(self):
        res = self.client.post("/api/times", json={"name": "X", "time": -1})
        self.assertEqual(res.status_code, 400)


if __name__ == "__main__":
    unittest.main()
