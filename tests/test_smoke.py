import unittest

from app import app, arena


class GameApiTest(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def test_health(self):
        res = self.client.get("/healthz")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.get_json()["status"], "ok")

    def test_join_move_state(self):
        joined = self.client.post("/api/join", json={"name": "Tester"})
        self.assertEqual(joined.status_code, 200)
        token = joined.get_json()["token"]

        moved = self.client.post("/api/move", json={"token": token, "dx": 1, "dy": 0})
        self.assertEqual(moved.status_code, 200)

        state = self.client.get("/api/state", query_string={"token": token})
        self.assertEqual(state.status_code, 200)
        body = state.get_json()
        self.assertIn("you", body)
        self.assertIn(body["you"], [p["id"] for p in body["players"]])
        self.assertNotIn("token", str(body))

        self.client.post("/api/leave", json={"token": token})

    def test_invalid_token(self):
        res = self.client.get("/api/state", query_string={"token": "nope"})
        self.assertEqual(res.status_code, 401)

    def test_duplicate_names_are_distinct(self):
        a = self.client.post("/api/join", json={"name": "Stejny"}).get_json()
        b = self.client.post("/api/join", json={"name": "Stejny"}).get_json()
        self.assertNotEqual(a["id"], b["id"])
        self.client.post("/api/leave", json=a)
        self.client.post("/api/leave", json=b)


if __name__ == "__main__":
    unittest.main()
