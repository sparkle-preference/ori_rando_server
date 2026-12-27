"""The installed Authlib fits Flask-OIDC: a signed-in visit gets its page.

Run from the repo root:  python3 -m unittest test.signed_in_test -v
"""
import time
import unittest

import flask
from flask_oidc import OpenIDConnect

PROVIDER = {"issuer": "https://id.example", "authorization_endpoint": "https://id.example/auth",
            "token_endpoint": "https://id.example/token"}
SECRETS = {"web": {"client_id": "id", "client_secret": "secret", "issuer": PROVIDER["issuer"],
                   "auth_uri": PROVIDER["authorization_endpoint"], "token_uri": PROVIDER["token_endpoint"]}}


class SignedInTestCase(unittest.TestCase):
    def setUp(self):
        app = flask.Flask(__name__)
        app.config.update(SECRET_KEY="test", OIDC_CLIENT_SECRETS=SECRETS, OIDC_ENABLED=True)
        oidc = OpenIDConnect(app)
        oidc.oauth.oidc.load_server_metadata = lambda: PROVIDER
        app.add_url_rule("/", view_func=lambda: "home", endpoint="home")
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


if __name__ == "__main__":
    unittest.main()
