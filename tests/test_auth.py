"""Security regression tests for scoped sessions, guest demo, and customer capabilities."""
import os
import tempfile
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from punar import auth, main


class AuthTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.old = main.DB
        main.DB = self.temp.name + "/state.db"
        self.env = patch.dict(os.environ, {"EVAL_ENABLED": "true", "TMS_API_KEY": "carrier-secret", "OPS_TOKEN": "legacy-secret", "ALLOW_LEGACY_OPS_TOKEN": "false", "PUNAR_OWNER_EMAIL": "owner@example.test"})
        self.env.start()
        main.initialize()
        with auth._lock:
            auth._buckets.clear()
        self.a = TestClient(main.app, base_url="https://testserver")
        self.b = TestClient(main.app, base_url="https://testserver")

    def tearDown(self):
        self.env.stop()
        main.DB = self.old
        self.temp.cleanup()

    def guest(self, client):
        r = client.post("/api/auth/demo", json={})
        self.assertEqual(r.status_code, 200)
        cookie = r.headers.get_list("set-cookie")[-1]
        for flag in ("HttpOnly", "Secure", "SameSite=strict", "Path=/"):
            self.assertIn(flag, cookie)
        self.assertNotIn("carrier-secret", r.text)

    def create(self, client):
        r = client.post("/api/ops/demo", json={"reason":"CUSTOMER_NOT_REACHABLE","language":"en", "voice_opt_in":True})
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def test_legacy_disabled_and_public_auth_config(self):
        self.assertEqual(self.a.get("/api/ops/cases", headers={"X-Ops-Token":"legacy-secret"}).status_code, 401)
        self.assertEqual(set(self.a.get("/api/auth/config").json()), {"firebase_configured"})
        self.assertEqual(self.a.post("/api/auth/demo", headers={"Origin":"https://evil.test"}, json={}).status_code, 403)

    def test_guest_isolation_and_no_external_calls(self):
        self.guest(self.a)
        self.guest(self.b)
        with patch("punar.main.TMS", side_effect=AssertionError("Demo attempted external carrier call")), patch("punar.main.enrich", side_effect=AssertionError("Demo attempted external inference")):
            c = self.create(self.a)
            cid = c["id"]
            token = c["chat_url"].split("#")[1]
            self.assertNotIn(cid, [row["id"] for row in self.b.get("/api/ops/cases").json()["cases"]])
            self.assertEqual(self.b.post(f"/api/ops/{cid}/takeover", json={}).status_code, 404)
            self.assertEqual(self.b.get(f"/api/ops/{cid}/chat-link").status_code, 404)
            self.assertEqual(self.b.post(f"/api/eval/conversations/{cid}/messages", json={"text":"STOP"}).status_code, 404)
            self.assertEqual(self.b.get(f"/api/chat/{cid}").status_code, 404)
            self.assertEqual(self.b.get(f"/api/chat/{cid}", headers={"X-Chat-Token": token}).status_code, 200)
            self.assertEqual(self.b.post(f"/api/chat/{cid}", headers={"X-Chat-Token": token}, json={"text":"STOP"}).status_code, 200)
            self.assertFalse(main.load(cid).get("voice_opt_in", False))
        self.assertEqual(self.a.get("/api/auth/team").status_code, 403)
        self.a.post("/api/auth/logout", json={})
        self.assertEqual(self.a.get("/api/ops/cases").status_code, 401)

    def test_token_scoped_and_expiring(self):
        self.guest(self.a)
        a,b = self.create(self.a),self.create(self.a)
        self.assertEqual(self.a.get("/api/chat/"+b["id"], headers={"X-Chat-Token":a["chat_url"].split("#")[1]}).status_code, 404)
        self.assertEqual(self.a.get("/api/chat/"+a["id"], headers={"X-Chat-Token":main.chat_token(a["id"], -10)}).status_code, 404)

    def test_verified_firebase_owner_and_invite(self):
        with patch("punar.auth.login", return_value={"uid":"owner","email":"owner@example.test"}):
            self.assertEqual(self.a.post("/api/auth/login", json={"email":"owner@example.test","password":"secure-password"}).status_code, 200)
        self.assertEqual(self.a.get("/api/auth/session").json()["workspace"], "Dellivery pilot")
        self.assertEqual(self.a.get("/api/auth/session").json()["role"], "admin")
        invite = self.a.post("/api/auth/invite", json={"email":"worker@example.test"}).json()["invite"]
        with patch("punar.auth.login", return_value={"uid":"worker","email":"worker@example.test"}):
            self.assertEqual(self.b.post("/api/auth/login",json={"email":"worker@example.test","password":"secure-password","invite":invite}).status_code,200)
        self.assertEqual(self.b.get("/api/auth/session").json()["role"], "operator")
        self.assertEqual(self.b.get("/api/auth/team").status_code,403)
        self.assertEqual(self.a.post("/api/auth/team/remove",json={"email":"worker@example.test"}).status_code,200)
        self.assertEqual(self.b.get("/api/ops/cases").status_code,401)

    def test_validation_does_not_echo_secret(self):
        r=self.a.post("/api/auth/login",json={"email":"owner@example.test","password":"SECRET"})
        self.assertEqual(r.status_code,422)
        self.assertNotIn("SECRET",r.text)


if __name__ == "__main__":
    unittest.main()
