"""
Pinterest OAuth 2.0 Authorization Code Flow (PKCE).

Run this script once to obtain an access token:
    python auth.py

It will:
1. Open your browser to Pinterest's OAuth consent screen.
2. Start a local callback server on port 8888.
3. Exchange the authorization code for an access token.
4. Write PINTEREST_ACCESS_TOKEN=<token> to a .env file.

Scopes requested: boards:read, pins:read  (read-only — no write or delete)
"""

import base64
import hashlib
import http.server
import json
import os
import secrets
import threading
import urllib.parse
import webbrowser
from pathlib import Path

import httpx

# ---------------------------------------------------------------------------
# Configuration — fill these in after creating your Pinterest App
# ---------------------------------------------------------------------------
CLIENT_ID = os.environ.get("PINTEREST_CLIENT_ID", "")
CLIENT_SECRET = os.environ.get("PINTEREST_CLIENT_SECRET", "")
REDIRECT_URI = "http://localhost:8888/callback"
SCOPES = "boards:read,pins:read"

TOKEN_URL = "https://api.pinterest.com/v5/oauth/token"
AUTH_URL = "https://www.pinterest.com/oauth/"

ENV_FILE = Path(__file__).parent / ".env"

# ---------------------------------------------------------------------------
# PKCE helpers
# ---------------------------------------------------------------------------

def _pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode()).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
    return verifier, challenge


# ---------------------------------------------------------------------------
# Local callback server
# ---------------------------------------------------------------------------

_auth_code: str | None = None
_auth_error: str | None = None
_server_done = threading.Event()


class _CallbackHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        global _auth_code, _auth_error
        parsed = urllib.parse.urlparse(self.path)
        params = dict(urllib.parse.parse_qsl(parsed.query))

        if "code" in params:
            _auth_code = params["code"]
            body = b"<h2>Authorization successful! You can close this tab.</h2>"
        elif "error" in params:
            _auth_error = params.get("error_description", params["error"])
            body = f"<h2>Authorization failed: {_auth_error}</h2>".encode()
        else:
            body = b"<h2>Unexpected callback.</h2>"

        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(body)
        _server_done.set()

    def log_message(self, *args):
        pass  # suppress access log noise


def _run_callback_server():
    httpd = http.server.HTTPServer(("localhost", 8888), _CallbackHandler)
    httpd.timeout = 1
    while not _server_done.is_set():
        httpd.handle_request()
    httpd.server_close()


# ---------------------------------------------------------------------------
# Main auth flow
# ---------------------------------------------------------------------------

def run_auth():
    if not CLIENT_ID or not CLIENT_SECRET:
        print(
            "\n[ERROR] PINTEREST_CLIENT_ID and PINTEREST_CLIENT_SECRET must be set.\n"
            "        Export them as environment variables before running this script.\n"
            "        See the README for how to create a Pinterest App.\n"
        )
        raise SystemExit(1)

    verifier, challenge = _pkce_pair()
    state = secrets.token_urlsafe(16)

    params = {
        "client_id": CLIENT_ID,
        "redirect_uri": REDIRECT_URI,
        "response_type": "code",
        "scope": SCOPES,
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    auth_url = AUTH_URL + "?" + urllib.parse.urlencode(params)

    # Start callback server in background thread
    t = threading.Thread(target=_run_callback_server, daemon=True)
    t.start()

    print(f"\nOpening Pinterest authorization page…\n{auth_url}\n")
    webbrowser.open(auth_url)
    print("Waiting for Pinterest to redirect back to localhost:8888 …")

    _server_done.wait(timeout=120)

    if _auth_error:
        print(f"\n[ERROR] Pinterest returned an error: {_auth_error}")
        raise SystemExit(1)

    if not _auth_code:
        print("\n[ERROR] Timed out waiting for the authorization callback.")
        raise SystemExit(1)

    # Exchange code for token
    credentials = base64.b64encode(f"{CLIENT_ID}:{CLIENT_SECRET}".encode()).decode()
    headers = {
        "Authorization": f"Basic {credentials}",
        "Content-Type": "application/x-www-form-urlencoded",
    }
    body = {
        "grant_type": "authorization_code",
        "code": _auth_code,
        "redirect_uri": REDIRECT_URI,
        "code_verifier": verifier,
    }

    resp = httpx.post(TOKEN_URL, headers=headers, data=body, timeout=30)
    resp.raise_for_status()
    token_data = resp.json()

    access_token = token_data.get("access_token")
    refresh_token = token_data.get("refresh_token", "")
    expires_in = token_data.get("expires_in", "unknown")

    if not access_token:
        print(f"\n[ERROR] No access_token in response: {token_data}")
        raise SystemExit(1)

    # Persist to .env
    env_lines = []
    if ENV_FILE.exists():
        env_lines = [
            l for l in ENV_FILE.read_text().splitlines()
            if not l.startswith("PINTEREST_ACCESS_TOKEN")
            and not l.startswith("PINTEREST_REFRESH_TOKEN")
        ]
    env_lines.append(f"PINTEREST_ACCESS_TOKEN={access_token}")
    if refresh_token:
        env_lines.append(f"PINTEREST_REFRESH_TOKEN={refresh_token}")
    ENV_FILE.write_text("\n".join(env_lines) + "\n")

    print(f"\n✓ Access token obtained (expires in {expires_in}s).")
    print(f"✓ Saved to {ENV_FILE}")
    print("\nNext step: add the token to your Claude Code MCP config (see README).\n")


if __name__ == "__main__":
    run_auth()
