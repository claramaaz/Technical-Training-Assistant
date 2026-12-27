"""Profile, password and two-step login of the logged-in user (FR-004, UC-05). Routes: /me/*, /password/*,
/login/mfa. Database: migration 015.

Rules:
  - Changing the password, or turning two-step login on or off, asks for the current password again: an
    unattended open page is not enough.
  - Changing or resetting the password ends every other session, and an email says that it happened.
  - "Forgot password" gives the same answer whether the email exists or not (UC-05 A1). The link works once,
    for RESET_MINUTES. A reset does NOT turn two-step login off: access to the mailbox alone is not enough.
  - Wrong passwords and codes are limited per account (Limiter).
"""
import hashlib
import io
import re
import secrets
import threading
import time

import psycopg
import segno
from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Request, Response, UploadFile
from PIL import Image, ImageOps
from pydantic import BaseModel, Field

from backend import auth, mailer, totp
from migrate import connection_string  # the folder is added to sys.path by backend.auth

router = APIRouter()
RESET_MINUTES = 30
RESET_PAUSE_SECONDS = 60          # at most one reset email a minute for an account
RECOVERY_CODES = 8
AVATAR_SIZE = 256
MAX_AVATAR_BYTES = 5 * 1024 * 1024
MAX_AVATAR_PIXELS = 40_000_000    # a small file can unpack to a huge image


def connect():
    return psycopg.connect(connection_string())


def sha256(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class Limiter:
    """At most `limit` failures for a key in `seconds`. In memory: enough for the single server process
    we run; the counts restart with it."""

    def __init__(self, limit, seconds):
        self.limit, self.seconds, self.failures, self.lock = limit, seconds, {}, threading.Lock()

    def check(self, key):
        """Counts one attempt before it is judged, so parallel guesses cannot pass together."""
        now = time.monotonic()
        with self.lock:
            for old in [k for k, times in self.failures.items() if now - times[-1] >= self.seconds]:
                del self.failures[old]
            recent = [t for t in self.failures.get(key, []) if now - t < self.seconds]
            if len(recent) >= self.limit:
                raise HTTPException(status_code=429, detail="Too many attempts. Wait 15 minutes and try again.")
            self.failures[key] = recent + [now]

    def clear(self, key):
        with self.lock:
            self.failures.pop(key, None)


login_limit = Limiter(10, 15 * 60)      # key: email and address, so a stranger cannot lock somebody out
secret_limit = Limiter(5, 15 * 60)      # key: user id; current password and codes
forgot_limit = Limiter(10, 15 * 60)     # key: address


def client_address(request):
    return request.client.host if request.client else ""


# --- login, second step --------------------------------------------------------------------

def start_session(response, user):
    token = auth.make_token(user)
    response.set_cookie(auth.COOKIE_NAME, token, max_age=auth.TOKEN_MINUTES * 60, httponly=True,
                        samesite="strict", secure=auth.cookie_secure(), path="/")
    return token


def end_session(response):
    response.delete_cookie(auth.COOKIE_NAME, path="/", samesite="strict", secure=auth.cookie_secure(), httponly=True)


def use_code(conn, user_id, code):
    """True if this is a right app code or an unused recovery code. Each one works once only."""
    code = re.sub(r"[\s-]", "", code).lower()
    secret = conn.execute("SELECT mfa_secret FROM users WHERE id = %s AND mfa_enabled_at IS NOT NULL",
                          (user_id,)).fetchone()
    if secret is None:
        return False
    if re.fullmatch(r"[0-9]{6}", code):
        step = totp.matching_step(secret[0], code)
        return step is not None and conn.execute(
            "UPDATE users SET mfa_last_step = %s WHERE id = %s AND mfa_last_step < %s",
            (step, user_id, step)).rowcount == 1
    return conn.execute("DELETE FROM mfa_recovery_codes WHERE user_id = %s AND code_hash = %s",
                        (user_id, sha256(code))).rowcount == 1


class MfaLoginBody(BaseModel):
    mfa_token: str = Field(max_length=2000)
    code: str = Field(min_length=6, max_length=40)


@router.post("/login/mfa")
def login_mfa(body: MfaLoginBody, response: Response):
    claims = auth.read_mfa_token(body.mfa_token)
    row = None
    if claims:
        with connect() as conn:
            row = conn.execute("SELECT id, email, role, session_version FROM users WHERE id = %s AND session_version = %s",
                               (claims["id"], claims["session_version"])).fetchone()
    if row is None:
        raise HTTPException(status_code=401, detail="This login took too long. Enter your password again.")
    secret_limit.check(row[0])
    with connect() as conn:
        if not use_code(conn, row[0], body.code):
            raise HTTPException(status_code=400, detail="Wrong or already used code.")
    secret_limit.clear(row[0])
    user = dict(zip(("id", "email", "role", "session_version"), row))
    token = start_session(response, user)
    return {"email": user["email"], "role": user["role"], "access_token": token, "token_type": "bearer"}


# --- profile -------------------------------------------------------------------------------

@router.get("/me/profile")
def profile(user=Depends(auth.current_user)):
    with connect() as conn:
        row = conn.execute("""
            SELECT email, role, display_name, created_at, password_changed_at, mfa_enabled_at,
                   extract(epoch FROM avatar_updated_at)::bigint,
                   (SELECT count(*) FROM mfa_recovery_codes WHERE user_id = users.id)
            FROM users WHERE id = %s""", (user["id"],)).fetchone()
    if row is None:
        raise HTTPException(status_code=401, detail="Not authenticated")
    return dict(zip(("email", "role", "name", "created_at", "password_changed_at", "mfa_enabled_at",
                     "avatar_version", "recovery_codes_left"), row))


class NameBody(BaseModel):
    name: str = Field(max_length=60)


@router.patch("/me/profile")
def rename(body: NameBody, user=Depends(auth.current_user)):
    name = " ".join(body.name.split()) or None      # empty: back to the email
    with connect() as conn:
        conn.execute("UPDATE users SET display_name = %s WHERE id = %s", (name, user["id"]))
    return {"name": name}


@router.put("/me/avatar")
def set_avatar(file: UploadFile = File(...), user=Depends(auth.current_user)):
    data = file.file.read(MAX_AVATAR_BYTES + 1)
    if len(data) > MAX_AVATAR_BYTES:
        raise HTTPException(status_code=413, detail="The picture is larger than 5 MB.")
    try:
        image = Image.open(io.BytesIO(data), formats=("JPEG", "PNG", "WEBP"))
        if image.width * image.height > MAX_AVATAR_PIXELS:
            raise ValueError
        # Drawn again as a new file: nothing hidden in the upload (location, scripts) is kept or served.
        image = ImageOps.fit(ImageOps.exif_transpose(image).convert("RGB"), (AVATAR_SIZE, AVATAR_SIZE))
        out = io.BytesIO()
        image.save(out, "JPEG", quality=85)
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise HTTPException(status_code=422, detail="Choose a JPEG, PNG or WebP picture.") from None
    with connect() as conn:
        version = conn.execute("""UPDATE users SET avatar = %s, avatar_updated_at = now() WHERE id = %s
                                  RETURNING extract(epoch FROM avatar_updated_at)::bigint""",
                               (out.getvalue(), user["id"])).fetchone()[0]
    return {"avatar_version": version}


@router.delete("/me/avatar")
def delete_avatar(user=Depends(auth.current_user)):
    with connect() as conn:
        conn.execute("UPDATE users SET avatar = NULL, avatar_updated_at = NULL WHERE id = %s", (user["id"],))
    return {"avatar_version": None}


@router.get("/me/avatar")
def get_avatar(user=Depends(auth.current_user)):
    with connect() as conn:
        row = conn.execute("SELECT avatar FROM users WHERE id = %s", (user["id"],)).fetchone()
    if row is None or row[0] is None:
        raise HTTPException(status_code=404, detail="no picture")
    return Response(bytes(row[0]), media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


@router.post("/me/logout-everywhere")
def logout_everywhere(response: Response, user=Depends(auth.current_user)):
    with connect() as conn:
        conn.execute("UPDATE users SET session_version = session_version + 1 WHERE id = %s", (user["id"],))
    end_session(response)
    return {"status": "logged out"}


# --- password ------------------------------------------------------------------------------

def confirm_password(conn, user_id, password):
    """The email if the password is right. 400, not 401: the session itself is still valid."""
    secret_limit.check(user_id)
    email, password_hash = conn.execute("SELECT email, password_hash FROM users WHERE id = %s", (user_id,)).fetchone()
    if not auth.check_password(password, password_hash):
        raise HTTPException(status_code=400, detail="Your current password is wrong.")
    return email


def new_hash(password):
    try:
        return auth.hash_password(password)
    except ValueError:
        raise HTTPException(status_code=422, detail="Choose a password of 8 to 72 characters.") from None


def store_password(conn, user_id, password_hash):
    """Saves it, ends every session, cancels the reset links. Returns the user for a new session."""
    row = conn.execute("""UPDATE users SET password_hash = %s, password_changed_at = now(),
                                           session_version = session_version + 1
                          WHERE id = %s RETURNING id, email, role, session_version""",
                       (password_hash, user_id)).fetchone()
    conn.execute("DELETE FROM password_resets WHERE user_id = %s", (user_id,))
    return dict(zip(("id", "email", "role", "session_version"), row))


def notice(what):
    return (f"Hello,\n\n{what}\n\nIf this was you, there is nothing to do. If it was not, reset your password "
            f"now at {mailer.public_url()}/#/forgot and tell your instructor.\n\nFlightWise")


class PasswordBody(BaseModel):
    current_password: str = Field(min_length=1, max_length=200)
    new_password: str = Field(max_length=200)


@router.post("/me/password")
def change_password(body: PasswordBody, response: Response, tasks: BackgroundTasks, user=Depends(auth.current_user)):
    password_hash = new_hash(body.new_password)
    with connect() as conn:
        confirm_password(conn, user["id"], body.current_password)
        if body.new_password == body.current_password:
            raise HTTPException(status_code=422, detail="Choose a password different from the current one.")
        fresh = store_password(conn, user["id"], password_hash)
    secret_limit.clear(user["id"])
    start_session(response, fresh)            # this browser stays logged in, the others do not
    if mailer.configured():
        tasks.add_task(mailer.send, fresh["email"], "Your FlightWise password was changed",
                       notice("The password of your FlightWise account was just changed."))
    return {"status": "changed"}


def send_reset(email):
    """Runs after the answer was sent, so the time it takes does not show whether the account exists."""
    email = email.strip().lower()
    token = secrets.token_urlsafe(32)
    with connect() as conn:
        user = conn.execute("SELECT id FROM users WHERE email = %s FOR UPDATE", (email,)).fetchone()
        if user is None or conn.execute("""SELECT 1 FROM password_resets WHERE user_id = %s
                AND created_at > now() - make_interval(secs => %s)""", (user[0], RESET_PAUSE_SECONDS)).fetchone():
            return
        conn.execute("DELETE FROM password_resets WHERE user_id = %s", (user[0],))   # only the last link works
        conn.execute("""INSERT INTO password_resets (token_hash, user_id, expires_at)
                        VALUES (%s, %s, now() + make_interval(mins => %s))""", (sha256(token), user[0], RESET_MINUTES))
    # After "#": a browser never sends that part to a server, so the token is in no access log.
    sent = mailer.send(email, "Reset your FlightWise password",
                       f"Hello,\n\nSomeone asked to reset the password of your FlightWise account. To choose a new one, "
                       f"open this link within {RESET_MINUTES} minutes (it works once):\n\n"
                       f"{mailer.public_url()}/#/reset/{token}\n\n"
                       f"If it was not you, ignore this email: your password stays the same.\n\nFlightWise")
    if not sent:                               # let the user try again at once
        with connect() as conn:
            conn.execute("DELETE FROM password_resets WHERE token_hash = %s", (sha256(token),))


class ForgotBody(BaseModel):
    email: str = Field(min_length=3, max_length=254)


@router.post("/password/forgot", status_code=202)
def forgot_password(body: ForgotBody, request: Request, tasks: BackgroundTasks):
    if not mailer.configured():
        raise HTTPException(status_code=503, detail="This site cannot send emails yet. Ask your instructor to reset "
                                                    "your password.")
    forgot_limit.check(client_address(request))
    tasks.add_task(send_reset, body.email)
    return {"status": "sent if the account exists"}


class ResetBody(BaseModel):
    token: str = Field(min_length=20, max_length=100)
    new_password: str = Field(max_length=200)


@router.post("/password/reset")
def reset_password(body: ResetBody, tasks: BackgroundTasks):
    password_hash = new_hash(body.new_password)       # before the link is used up
    with connect() as conn:
        row = conn.execute("DELETE FROM password_resets WHERE token_hash = %s AND expires_at > now() RETURNING user_id",
                           (sha256(body.token),)).fetchone()
        if row is None:
            raise HTTPException(status_code=400, detail="This link has expired or was already used. Ask for a new one.")
        user = store_password(conn, row[0], password_hash)
    tasks.add_task(mailer.send, user["email"], "Your FlightWise password was changed",
                   notice("The password of your FlightWise account was just reset with an email link."))
    return {"status": "changed"}


# --- two-step login ------------------------------------------------------------------------

def new_recovery_codes(conn, user_id):
    codes = [secrets.token_hex(5) for _ in range(RECOVERY_CODES)]
    conn.execute("DELETE FROM mfa_recovery_codes WHERE user_id = %s", (user_id,))
    for code in codes:
        conn.execute("INSERT INTO mfa_recovery_codes (user_id, code_hash) VALUES (%s, %s)", (user_id, sha256(code)))
    return [f"{c[:5]}-{c[5:]}" for c in codes]


class ConfirmBody(BaseModel):
    password: str = Field(min_length=1, max_length=200)


class ConfirmCodeBody(ConfirmBody):
    code: str = Field(min_length=6, max_length=40)


class CodeBody(BaseModel):
    code: str = Field(min_length=6, max_length=40)


@router.post("/me/mfa/setup")
def mfa_setup(body: ConfirmBody, user=Depends(auth.current_user)):
    """The secret for the authenticator app. Nothing changes at login until /me/mfa/enable gets a right code."""
    with connect() as conn:
        email = confirm_password(conn, user["id"], body.password)
        secret = totp.new_secret()
        if conn.execute("UPDATE users SET mfa_secret = %s WHERE id = %s AND mfa_enabled_at IS NULL",
                        (secret, user["id"])).rowcount == 0:
            raise HTTPException(status_code=409, detail="Two-step login is already on.")
    secret_limit.clear(user["id"])
    # The QR code is drawn here: the secret is never sent to an outside QR service.
    qr = segno.make(totp.uri(secret, email), error="m").svg_data_uri(scale=5, border=3, light="#fff", dark="#102a4c")
    return {"secret": secret, "qr": qr}


@router.post("/me/mfa/enable")
def mfa_enable(body: CodeBody, tasks: BackgroundTasks, user=Depends(auth.current_user)):
    secret_limit.check(user["id"])
    with connect() as conn:
        row = conn.execute("SELECT mfa_secret, email FROM users WHERE id = %s AND mfa_enabled_at IS NULL FOR UPDATE",
                           (user["id"],)).fetchone()
        if row is None or row[0] is None:
            raise HTTPException(status_code=409, detail="Start the set-up again.")
        step = totp.matching_step(row[0], re.sub(r"\s", "", body.code))
        if step is None:
            raise HTTPException(status_code=400, detail="Wrong code. Check that your phone's clock is right.")
        conn.execute("UPDATE users SET mfa_enabled_at = now(), mfa_last_step = %s WHERE id = %s", (step, user["id"]))
        codes = new_recovery_codes(conn, user["id"])
    secret_limit.clear(user["id"])
    if mailer.configured():
        tasks.add_task(mailer.send, row[1], "Two-step login is on", notice("Two-step login was turned on for your FlightWise account."))
    return {"recovery_codes": codes}


def confirm_both(conn, user_id, body):
    email = confirm_password(conn, user_id, body.password)
    if not use_code(conn, user_id, body.code):
        raise HTTPException(status_code=400, detail="Wrong or already used code.")
    return email


@router.post("/me/mfa/recovery-codes")
def mfa_recovery_codes(body: ConfirmCodeBody, user=Depends(auth.current_user)):
    with connect() as conn:
        confirm_both(conn, user["id"], body)
        codes = new_recovery_codes(conn, user["id"])
    secret_limit.clear(user["id"])
    return {"recovery_codes": codes}


def clear_mfa(conn, user_id):
    conn.execute("UPDATE users SET mfa_secret = NULL, mfa_enabled_at = NULL, mfa_last_step = 0 WHERE id = %s", (user_id,))
    conn.execute("DELETE FROM mfa_recovery_codes WHERE user_id = %s", (user_id,))


@router.post("/me/mfa/disable")
def mfa_disable(body: ConfirmCodeBody, tasks: BackgroundTasks, user=Depends(auth.current_user)):
    with connect() as conn:
        email = confirm_both(conn, user["id"], body)
        clear_mfa(conn, user["id"])
    secret_limit.clear(user["id"])
    if mailer.configured():
        tasks.add_task(mailer.send, email, "Two-step login is off", notice("Two-step login was turned off for your FlightWise account."))
    return {"status": "off"}
