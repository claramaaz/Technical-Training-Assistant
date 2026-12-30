"""Login with JWT and server-side role checks (P7-35; FR-004, UC-05, BR-003).

How a request is authenticated:
  1. POST /login checks the email and password against the users table (bcrypt hash) and,
     if they match, signs a JWT holding the user id, email and role, valid TOKEN_MINUTES.
  2. The token is sent back in an httpOnly cookie. The browser then sends it with every
     request, including <img src="/figures/..."> (an <img> cannot send an Authorization
     header), and page JavaScript cannot read it, so an XSS bug cannot steal it.
     Scripts and tests may send it instead as "Authorization: Bearer <token>".
  3. Protected routes depend on current_user (any logged-in user) or require_admin.
     The check happens HERE, on the server: hiding a button in React is not access control.
       no token, bad signature, expired or malformed token  -> 401 Not authenticated
       valid token but not an admin on an admin route        -> 403 Forbidden

Settings, from the environment or .env (same rule as the database settings):
  JWT_SECRET     required, the key that signs tokens. Long and random; never committed.
  COOKIE_SECURE  "true" when deployed over HTTPS (the cookie is then never sent over plain HTTP).

Each request also reads the user's row (session_user): a deleted account, a changed role, a changed
password or "log out everywhere" (session_version, migration 015) takes effect at once.

With two-step login on, POST /login gives no session but a short "mfa" token, which only
POST /login/mfa accepts, together with a code (backend/account.py).
"""
import os
import sys
import time
from pathlib import Path

import bcrypt
import jwt
from fastapi import Depends, HTTPException, Request

from backend import dbpool

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "ingestion"))
from migrate import connection_string, read_env_file  # noqa: E402

ALGORITHM = "HS256"
TOKEN_MINUTES = 8 * 60          # one working day
MFA_TOKEN_MINUTES = 5
COOKIE_NAME = "p7_token"
ROLES = ("learner", "admin")

# Hash of a random password, compared against when the email is unknown, so a wrong email
# takes as long as a wrong password and the response time does not reveal which emails exist.
_DUMMY_HASH = bcrypt.hashpw(b"no-such-user", bcrypt.gensalt())


def _setting(name, default=None):
    """Read at call time (not import time), so tests can change it with monkeypatch.setenv."""
    return os.environ.get(name) or read_env_file(ROOT / ".env").get(name) or default


def jwt_secret():
    secret = _setting("JWT_SECRET")
    if not secret:
        raise RuntimeError("JWT_SECRET is not set (environment or .env); see .env.example")
    return secret


def cookie_secure():
    return (_setting("COOKIE_SECURE", "false") or "").lower() == "true"


# --- passwords -----------------------------------------------------------------------------

# bcrypt only uses the first 72 bytes of a password (and recent versions refuse longer ones).
MAX_PASSWORD_BYTES = 72


def hash_password(password):
    data = password.encode("utf-8")
    if not 8 <= len(data) <= MAX_PASSWORD_BYTES:
        raise ValueError(f"password must be 8 to {MAX_PASSWORD_BYTES} bytes long")
    return bcrypt.hashpw(data, bcrypt.gensalt()).decode("ascii")


def check_password(password, password_hash):
    data = password.encode("utf-8")
    if len(data) > MAX_PASSWORD_BYTES:
        return False            # could never have been stored by hash_password
    return bcrypt.checkpw(data, password_hash.encode("ascii"))


# --- tokens --------------------------------------------------------------------------------

def make_token(user, now=None):
    """Signed JWT for a user dict with id, email, role. "exp" makes it expire."""
    now = int(now if now is not None else time.time())
    claims = {"sub": str(user["id"]), "email": user["email"], "role": user["role"],
              "sv": user.get("session_version", 0), "iat": now, "exp": now + TOKEN_MINUTES * 60}
    return jwt.encode(claims, jwt_secret(), algorithm=ALGORITHM)


def read_token(token):
    """The user in a token, or None if the token is missing, forged, expired or malformed.

    algorithms=[ALGORITHM] is required: without it a forged token could choose its own
    algorithm (the classic "alg: none" attack)."""
    if not token:
        return None
    try:
        claims = jwt.decode(token, jwt_secret(), algorithms=[ALGORITHM],
                            options={"require": ["exp", "sub", "role"]})
    except jwt.PyJWTError:
        return None
    if claims["role"] not in ROLES:
        return None
    return {"id": int(claims["sub"]), "email": claims.get("email"), "role": claims["role"],
            "session_version": claims.get("sv", 0)}


def make_mfa_token(user, now=None):
    """Proof that the password was right, for the second step only. It has no role, so read_token refuses it."""
    now = int(now if now is not None else time.time())
    return jwt.encode({"sub": str(user["id"]), "sv": user["session_version"], "purpose": "mfa", "iat": now,
                       "exp": now + MFA_TOKEN_MINUTES * 60}, jwt_secret(), algorithm=ALGORITHM)


def read_mfa_token(token):
    try:
        claims = jwt.decode(token, jwt_secret(), algorithms=[ALGORITHM], options={"require": ["exp", "sub", "sv"]})
    except jwt.PyJWTError:
        return None
    if claims.get("purpose") != "mfa":
        return None
    return {"id": int(claims["sub"]), "session_version": claims["sv"]}


# --- users table ---------------------------------------------------------------------------

def find_user(email):
    """The users row for an email, or None."""
    with dbpool.connection(connection_string(), autocommit=True) as conn, conn.cursor() as cur:
        cur.execute("SELECT id, email, password_hash, role, session_version, mfa_enabled_at IS NOT NULL "
                    "FROM users WHERE email = %s", (email.strip().lower(),))
        row = cur.fetchone()
    if row is None:
        return None
    return {"id": row[0], "email": row[1], "password_hash": row[2], "role": row[3],
            "session_version": row[4], "mfa": row[5]}


def session_user(claims):
    """The user as the database knows them now, or None if this session was ended or the account deleted."""
    with dbpool.connection(connection_string(), autocommit=True) as conn:
        row = conn.execute("SELECT id, email, role FROM users WHERE id = %s AND session_version = %s",
                           (claims["id"], claims["session_version"])).fetchone()
    return dict(zip(("id", "email", "role"), row)) if row else None


def authenticate(email, password):
    """The user if the email and password match, else None. Same work in both failure cases."""
    user = find_user(email)
    if user is None:
        check_password(password, _DUMMY_HASH.decode("ascii"))
        return None
    if not check_password(password, user["password_hash"]):
        return None
    return user


# --- FastAPI dependencies ------------------------------------------------------------------

def token_from_request(request: Request):
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        return header[7:].strip()
    return request.cookies.get(COOKIE_NAME)


def current_user(request: Request):
    """Any logged-in user (Learner or Admin), else 401."""
    claims = read_token(token_from_request(request))
    user = session_user(claims) if claims else None
    if user is None:
        raise HTTPException(status_code=401, detail="Not authenticated",
                            headers={"WWW-Authenticate": "Bearer"})
    return user


def require_admin(user=Depends(current_user)):
    """An Admin, else 403 (BR-003: only Admins load handbooks, correct figures, see analytics)."""
    if user["role"] != "admin":
        raise HTTPException(status_code=403, detail="Admin role required")
    return user
