"""The installed libraries fit Flask-OIDC: a sign-in goes through, and a signed-in visit gets its page.

Run from the repo root:  python3 -m unittest test.signed_in_test -v
"""
import http.server
import json
import os
import threading
import time
import unittest
from unittest import mock
from urllib.parse import parse_qs, urlsplit

import flask
from flask_oidc import OpenIDConnect
from joserfc import jwt
from joserfc.jwk import RSAKey

KEY = RSAKey.generate_key(2048, {"kid": "test"})


class Provider(http.server.BaseHTTPRequestHandler):
    """Google's side of a sign-in."""
    nonce = None

    def do_GET(self):
        url = "http://" + self.headers["Host"]
        self.answer({
            "/.well-known/openid-configuration": {
                "issuer": url, "authorization_endpoint": url + "/auth", "token_endpoint": url + "/token",
                "userinfo_endpoint": url + "/userinfo", "jwks_uri": url + "/keys"},
            "/keys": {"keys": [KEY.as_dict(private=False)]},
            "/userinfo": {"sub": "1", "email": "pat@example.com"},
        }[self.path])

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        now = int(time.time())
        claims = {"iss": "http://" + self.headers["Host"], "aud": "id", "sub": "1", "nonce": self.nonce, "iat": now, "exp": now + 3600}
        self.answer({"access_token": "token", "token_type": "Bearer", "expires_in": 3600,
                     "id_token": jwt.encode({"alg": "RS256", "kid": "test"}, claims, KEY)})

    def answer(self, body):
        body = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class SignedInTestCase(unittest.TestCase):
    def setUp(self):
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Provider)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        # Authlib wants https of a provider
        plain_http = mock.patch.dict(os.environ, AUTHLIB_INSECURE_TRANSPORT="1")
        plain_http.start()
        self.addCleanup(plain_http.stop)

        app = flask.Flask(__name__)
        secrets = {"web": {"client_id": "id", "client_secret": "secret", "issuer": "http://127.0.0.1:%d" % server.server_port}}
        app.config.update(SECRET_KEY="test", OIDC_CLIENT_SECRETS=secrets, OIDC_ENABLED=True)
        OpenIDConnect(app)
        app.add_url_rule("/", view_func=lambda: flask.g.oidc_user.email or "nobody", endpoint="home")
        self.client = app.test_client()

    def visit(self, expires_in):
        with self.client.session_transaction() as session:
            session["oidc_auth_token"] = {"access_token": "token", "token_type": "Bearer",
                                          "expires_at": int(time.time()) + expires_in}
        return self.client.get("/")

    def test_signed_in(self):
        self.assertEqual(self.visit(3600).status_code, 200)

    def test_an_expired_sign_in_logs_out(self):
        response = self.visit(-3600)
        self.assertEqual(response.status_code, 302)
        self.assertIn("/logout", response.location)

    def test_signing_in(self):
        sent = parse_qs(urlsplit(self.client.get("/login").location).query)
        with mock.patch.object(Provider, "nonce", sent["nonce"][0]):
            response = self.client.get("/authorize", query_string={"code": "code", "state": sent["state"][0]})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.get("/").text, "pat@example.com")


if __name__ == "__main__":
    unittest.main()
