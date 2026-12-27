"""Six-digit login codes of an authenticator app: TOTP, RFC 6238 (SHA-1, 30 seconds, 6 digits)."""
import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

STEP_SECONDS = 30
WINDOW = 1          # the code before and after are accepted too: phone clocks are not exact
ISSUER = "FlightWise"


def new_secret():
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii")


def code_at(secret, step):
    digest = hmac.new(base64.b32decode(secret), struct.pack(">Q", step), hashlib.sha1).digest()
    offset = digest[-1] & 15
    return f"{(struct.unpack('>I', digest[offset:offset + 4])[0] & 0x7FFFFFFF) % 1_000_000:06d}"


def matching_step(secret, code, now=None):
    """The time step whose code this is, or None."""
    current = int((time.time() if now is None else now) // STEP_SECONDS)
    for step in range(current - WINDOW, current + WINDOW + 1):
        if hmac.compare_digest(code_at(secret, step).encode(), code.encode()):
            return step
    return None


def uri(secret, email):
    """What the QR code holds."""
    return f"otpauth://totp/{ISSUER}:{quote(email)}?secret={secret}&issuer={ISSUER}&digits=6&period={STEP_SECONDS}"
