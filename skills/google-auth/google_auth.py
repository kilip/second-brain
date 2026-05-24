#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "google-auth>=2.0.0",
#   "google-auth-oauthlib>=1.0.0",
#   "requests>=2.31.0",
# ]
# ///
"""
google-auth.py — Google OAuth2 Authentication for Obsidian Vault Agent

Usage (standalone):
  uv run google-auth.py login [--account EMAIL]
  uv run google-auth.py logout --account EMAIL
  uv run google-auth.py list
  uv run google-auth.py token --account EMAIL --scopes SCOPE1 SCOPE2

Usage (as dependency skill):
  from google_auth import get_token, require_account

Note:
  It's ok to save client credentials in git because this is an installed application.
  See: https://developers.google.com/identity/protocols/oauth2#installed
  "The process results in a client ID and, in some cases, a client secret,
  which you embed in the source code of your application.
  (In this context, the client secret is obviously not treated as a secret.)"
"""

import argparse
import http.server
import json
import logging
import os
import re
import socket
import sys
import threading
import time
import urllib.parse
import webbrowser
from datetime import datetime, timezone
from pathlib import Path

import requests

# ── Installed App Credentials ────────────────────────────────────────────────
# Safe to hardcode — see module docstring above.

OAUTH_CLIENT_ID     = "93653889138-3bkagumf43dkvfnb8f92ulu74vsr61f1.apps.googleusercontent.com"
OAUTH_CLIENT_SECRET = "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"

OAUTH_AUTH_URL  = "https://accounts.google.com/o/oauth2/v2/auth"
OAUTH_TOKEN_URL = "https://oauth2.googleapis.com/token"
OAUTH_REVOKE_URL = "https://oauth2.googleapis.com/revoke"

# Buffer before actual expiry — refresh 60s early to avoid edge cases
TOKEN_EXPIRY_BUFFER_SECONDS = 60

# ── Paths ────────────────────────────────────────────────────────────────────

def get_vault_root() -> Path:
    """Resolve vault root from CWD or VAULT_PATH env."""
    return Path(os.environ.get("VAULT_PATH", ".")).resolve()

def get_credentials_dir() -> Path:
    d = get_vault_root() / ".agents" / "credentials"
    d.mkdir(parents=True, exist_ok=True)
    return d

def email_to_filename(email: str) -> str:
    """toni@gmail.com → toni-at-gmail-dot-com.json"""
    name = email.replace("@", "-at-").replace(".", "-dot-")
    return f"{name}.json"

def filename_to_email(filename: str) -> str:
    """toni-at-gmail-dot-com.json → toni@gmail.com"""
    name = filename.removesuffix(".json")
    name = re.sub(r"-dot-", ".", name)
    name = re.sub(r"-at-", "@", name)
    return name

def get_token_path(email: str) -> Path:
    return get_credentials_dir() / email_to_filename(email)

# ── Logging ──────────────────────────────────────────────────────────────────

def setup_logging(vault_root: Path) -> logging.Logger:
    log_dir = vault_root / ".agents" / "memory" / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / f"{datetime.now().strftime('%Y-%m-%d')}.md"

    fmt = "%(asctime)s [%(levelname)s] %(message)s"
    datefmt = "%Y-%m-%d %H:%M:%S"

    logging.basicConfig(
        level=logging.INFO,
        format=fmt,
        datefmt=datefmt,
        handlers=[
            logging.FileHandler(log_file, encoding="utf-8"),
            logging.StreamHandler(sys.stdout),
        ],
    )
    return logging.getLogger("google-oauth2")

log = setup_logging(get_vault_root())

# ── Token Storage ─────────────────────────────────────────────────────────────

def load_token(email: str) -> dict | None:
    path = get_token_path(email)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as e:
        log.warning(f"Failed to load token for {email}: {e}")
        return None

def save_token(email: str, token_data: dict) -> None:
    path = get_token_path(email)
    token_data["email"] = email
    token_data["saved_at"] = datetime.now(timezone.utc).isoformat()
    path.write_text(json.dumps(token_data, indent=2), encoding="utf-8")
    log.info(f"Token saved: {path.name}")

def delete_token(email: str) -> bool:
    path = get_token_path(email)
    if path.exists():
        path.unlink()
        log.info(f"Token deleted: {path.name}")
        return True
    return False

def list_accounts() -> list[str]:
    creds_dir = get_credentials_dir()
    return [
        filename_to_email(f.name)
        for f in creds_dir.glob("*.json")
        if f.is_file()
    ]

# ── Token Expiry ──────────────────────────────────────────────────────────────

def is_access_token_expired(token_data: dict) -> bool:
    """Check expiry via local timestamp — zero network calls."""
    expires_at = token_data.get("expires_at")
    if not expires_at:
        return True
    now = time.time()
    return now >= (expires_at - TOKEN_EXPIRY_BUFFER_SECONDS)

def compute_expires_at(expires_in: int) -> float:
    """Convert expires_in seconds → absolute unix timestamp."""
    return time.time() + expires_in

# ── Token Refresh ─────────────────────────────────────────────────────────────

def refresh_access_token(email: str, token_data: dict) -> dict | None:
    """
    Silently refresh access token using refresh_token.
    Returns updated token_data or None if refresh failed.
    """
    refresh_token = token_data.get("refresh_token")
    if not refresh_token:
        log.warning(f"No refresh_token available for {email}")
        return None

    log.info(f"Refreshing access token for {email}...")
    try:
        resp = requests.post(OAUTH_TOKEN_URL, data={
            "client_id":     OAUTH_CLIENT_ID,
            "client_secret": OAUTH_CLIENT_SECRET,
            "refresh_token": refresh_token,
            "grant_type":    "refresh_token",
        }, timeout=10)
        resp.raise_for_status()
    except requests.RequestException as e:
        log.warning(f"Token refresh request failed for {email}: {e}")
        return None

    new_data = resp.json()
    if "error" in new_data:
        log.warning(f"Token refresh error for {email}: {new_data['error']} — {new_data.get('error_description', '')}")
        return None

    # Merge: keep existing refresh_token if Google didn't issue a new one
    token_data["access_token"] = new_data["access_token"]
    token_data["expires_at"]   = compute_expires_at(new_data.get("expires_in", 3600))
    token_data["token_type"]   = new_data.get("token_type", "Bearer")
    if "refresh_token" in new_data:
        token_data["refresh_token"] = new_data["refresh_token"]

    save_token(email, token_data)
    log.info(f"Access token refreshed for {email}")
    return token_data

# ── Local Callback Server ─────────────────────────────────────────────────────

def find_free_port() -> int:
    """Bind to port 0 — OS assigns a free port."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("0.0.0.0", 0))
        return s.getsockname()[1]

class _CallbackHandler(http.server.BaseHTTPRequestHandler):
    auth_code: str | None = None
    error: str | None = None

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        params = urllib.parse.parse_qs(parsed.query)

        if "code" in params:
            _CallbackHandler.auth_code = params["code"][0]
            body = b"<h2>Authentication successful! You can close this tab.</h2>"
        elif "error" in params:
            _CallbackHandler.error = params["error"][0]
            body = b"<h2>Authentication failed. You can close this tab.</h2>"
        else:
            body = b"<h2>Waiting...</h2>"

        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass  # suppress default HTTP server logs


def _run_callback_server(port: int, server_ref: list):
    server = http.server.HTTPServer(("0.0.0.0", port), _CallbackHandler)
    server_ref.append(server)
    server.handle_request()  # handle exactly one request then stop


def wait_for_auth_code(port: int, timeout: int = 120) -> str:
    """
    Start a one-shot local HTTP server to capture the OAuth2 callback.
    Returns the auth code or raises TimeoutError / RuntimeError.
    """
    _CallbackHandler.auth_code = None
    _CallbackHandler.error = None

    server_ref: list = []
    t = threading.Thread(target=_run_callback_server, args=(port, server_ref), daemon=True)
    t.start()

    deadline = time.time() + timeout
    while time.time() < deadline:
        if _CallbackHandler.auth_code:
            return _CallbackHandler.auth_code
        if _CallbackHandler.error:
            raise RuntimeError(f"OAuth error from Google: {_CallbackHandler.error}")
        time.sleep(0.2)

    if server_ref:
        server_ref[0].server_close()
    raise TimeoutError(f"No callback received within {timeout}s")

# ── Full Auth Flow ────────────────────────────────────────────────────────────

def do_full_auth(email: str | None, scopes: list[str]) -> dict:
    """
    Run the full Authorization Code flow:
    1. Open browser → Google consent screen
    2. Capture callback on localhost
    3. Exchange code for tokens
    4. Save and return token_data
    """
    port = find_free_port()
    redirect_uri = f"http://localhost:{port}/callback"

    params = {
        "client_id":             OAUTH_CLIENT_ID,
        "redirect_uri":          redirect_uri,
        "response_type":         "code",
        "scope":                 " ".join(scopes),
        "access_type":           "offline",   # request refresh_token
        "prompt":                "consent",   # force refresh_token even if previously granted
    }
    if email:
        params["login_hint"] = email

    auth_url = f"{OAUTH_AUTH_URL}?{urllib.parse.urlencode(params)}"

    log.info(f"Opening browser for Google login (port {port})...")
    print(f"\n🔐 Opening browser for Google authentication...")
    print(f"   If browser doesn't open, visit:\n   {auth_url}\n")
    webbrowser.open(auth_url)

    try:
        code = wait_for_auth_code(port)
    except (TimeoutError, RuntimeError) as e:
        log.warning(f"Auth flow failed: {e}")
        raise

    # Exchange code for tokens
    log.info("Exchanging auth code for tokens...")
    resp = requests.post(OAUTH_TOKEN_URL, data={
        "client_id":     OAUTH_CLIENT_ID,
        "client_secret": OAUTH_CLIENT_SECRET,
        "code":          code,
        "redirect_uri":  redirect_uri,
        "grant_type":    "authorization_code",
    }, timeout=10)
    resp.raise_for_status()
    token_data = resp.json()

    if "error" in token_data:
        raise RuntimeError(f"Token exchange error: {token_data['error']}")

    # Compute absolute expiry
    token_data["expires_at"] = compute_expires_at(token_data.get("expires_in", 3600))

    # Resolve email from token if not provided
    if not email:
        email = _extract_email_from_token(token_data.get("id_token"))
        if not email:
            email = input("Enter your Google email address: ").strip()

    save_token(email, token_data)
    log.info(f"Authentication successful for {email}")
    print(f"✅ Authenticated as {email}")
    return token_data

def _extract_email_from_token(id_token: str | None) -> str | None:
    """Decode email from id_token JWT payload (no signature verification needed here)."""
    if not id_token:
        return None
    try:
        parts = id_token.split(".")
        if len(parts) < 2:
            return None
        # Add padding
        payload = parts[1] + "=" * (4 - len(parts[1]) % 4)
        import base64
        decoded = json.loads(base64.urlsafe_b64decode(payload))
        return decoded.get("email")
    except Exception:
        return None

# ── Public API (for dependency skill usage) ───────────────────────────────────

def get_token(email: str, scopes: list[str]) -> str:
    """
    Primary entry point for dependency skills.

    Returns a valid access_token for the given email and scopes.
    - If token exists and is fresh → return immediately (no network call)
    - If token is expired → silently refresh (one network call)
    - If refresh fails or no token exists → trigger full browser auth flow

    Args:
        email:  Google account email
        scopes: List of OAuth2 scope strings required by the calling skill

    Returns:
        str: Valid access_token ready to use in Authorization headers
    """
    token_data = load_token(email)

    if token_data:
        if not is_access_token_expired(token_data):
            log.info(f"Token valid for {email}, returning from cache")
            return token_data["access_token"]

        # Try silent refresh
        refreshed = refresh_access_token(email, token_data)
        if refreshed:
            return refreshed["access_token"]

    # Full auth flow required
    log.info(f"Full auth flow required for {email}")
    token_data = do_full_auth(email, scopes)
    return token_data["access_token"]


def require_account(scopes: list[str]) -> tuple[str, str]:
    """
    Convenience for skills that don't know which account to use.

    - If exactly one account is saved → use it automatically
    - If multiple accounts → ask user to pick
    - If no accounts → trigger fresh login

    Returns:
        tuple: (email, access_token)
    """
    accounts = list_accounts()

    if len(accounts) == 0:
        print("No Google accounts connected. Starting login flow...")
        token_data = do_full_auth(None, scopes)
        email = token_data["email"]
        return email, token_data["access_token"]

    if len(accounts) == 1:
        email = accounts[0]
        return email, get_token(email, scopes)

    # Multiple accounts — ask user
    print("\nMultiple Google accounts available:")
    for i, acc in enumerate(accounts, 1):
        print(f"  {i}. {acc}")
    choice = input(f"Select account (1-{len(accounts)}): ").strip()
    try:
        email = accounts[int(choice) - 1]
    except (ValueError, IndexError):
        raise ValueError(f"Invalid selection: {choice}")

    return email, get_token(email, scopes)

# ── CLI ───────────────────────────────────────────────────────────────────────

def cmd_login(args):
    scopes = args.scopes or ["https://www.googleapis.com/auth/userinfo.email", "openid"]
    do_full_auth(args.account, scopes)

def cmd_logout(args):
    token_data = load_token(args.account)
    if token_data:
        # Attempt to revoke at Google
        try:
            requests.post(OAUTH_REVOKE_URL, params={"token": token_data.get("access_token")}, timeout=5)
            log.info(f"Token revoked at Google for {args.account}")
        except Exception:
            pass
    if delete_token(args.account):
        print(f"✅ Logged out: {args.account}")
    else:
        print(f"No credentials found for {args.account}")

def cmd_list(args):
    accounts = list_accounts()
    if not accounts:
        print("No Google accounts connected.")
        return
    print(f"\n{'Account':<40} {'Status'}")
    print("-" * 55)
    for email in accounts:
        token_data = load_token(email)
        if token_data and not is_access_token_expired(token_data):
            status = "✅ valid"
        elif token_data and token_data.get("refresh_token"):
            status = "🔄 needs refresh"
        else:
            status = "❌ expired / needs login"
        print(f"{email:<40} {status}")

def cmd_token(args):
    if not args.account:
        print("Error: --account EMAIL is required")
        sys.exit(1)
    scopes = args.scopes or ["https://www.googleapis.com/auth/userinfo.email"]
    token = get_token(args.account, scopes)
    print(token)

def main():
    parser = argparse.ArgumentParser(
        description="Google OAuth2 credential manager for Obsidian vault agent",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  uv run google-auth.py login
  uv run google-auth.py login --account me@gmail.com
  uv run google-auth.py login --account me@gmail.com --scopes https://www.googleapis.com/auth/drive
  uv run google-auth.py list
  uv run google-auth.py token --account me@gmail.com --scopes https://www.googleapis.com/auth/drive
  uv run google-auth.py logout --account me@gmail.com
""",
    )

    sub = parser.add_subparsers(dest="command", required=True)

    # login
    p_login = sub.add_parser("login", help="Authenticate a Google account")
    p_login.add_argument("--account", metavar="EMAIL", help="Google account email (optional — inferred from token if omitted)")
    p_login.add_argument("--scopes", nargs="+", metavar="SCOPE", help="OAuth2 scopes to request")
    p_login.set_defaults(func=cmd_login)

    # logout
    p_logout = sub.add_parser("logout", help="Remove credentials for an account")
    p_logout.add_argument("--account", required=True, metavar="EMAIL")
    p_logout.set_defaults(func=cmd_logout)

    # list
    p_list = sub.add_parser("list", help="List all connected Google accounts")
    p_list.set_defaults(func=cmd_list)

    # token
    p_token = sub.add_parser("token", help="Print a valid access token (refreshes if needed)")
    p_token.add_argument("--account", required=True, metavar="EMAIL")
    p_token.add_argument("--scopes", nargs="+", metavar="SCOPE")
    p_token.set_defaults(func=cmd_token)

    args = parser.parse_args()
    args.func(args)

if __name__ == "__main__":
    main()