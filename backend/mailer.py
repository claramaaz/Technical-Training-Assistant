"""Sends the account emails (password reset link, security notices) through an SMTP server.

Settings, from the environment or .env:
  SMTP_HOST, SMTP_PORT (587), SMTP_USER, SMTP_PASSWORD, MAIL_FROM (default SMTP_USER)
  SMTP_SECURITY   starttls (default), ssl (port 465) or none (a test server on this computer only)
  PUBLIC_URL      address of the site, used in the links. It is a setting on purpose: a link built from
                  the request's Host header could be made to point to an attacker's site.
"""
import logging
import smtplib
import ssl
from email.message import EmailMessage

from backend.auth import _setting

log = logging.getLogger("uvicorn.error")
TIMEOUT_SECONDS = 15


def configured():
    return bool(_setting("SMTP_HOST") and _setting("PUBLIC_URL") and (_setting("MAIL_FROM") or _setting("SMTP_USER")))


def public_url():
    return _setting("PUBLIC_URL", "").rstrip("/")


def send(to, subject, text):
    """True if the mail server took the message. Never raises, and never logs the text (it may hold a link)."""
    if not configured():
        log.warning("email not sent: SMTP_HOST, PUBLIC_URL and MAIL_FROM are not all set")
        return False
    message = EmailMessage()
    message["From"] = _setting("MAIL_FROM") or _setting("SMTP_USER")
    message["To"], message["Subject"] = to, subject
    message.set_content(text)
    security = _setting("SMTP_SECURITY", "starttls").lower()
    try:
        host, port = _setting("SMTP_HOST"), int(_setting("SMTP_PORT", "587"))
        if security == "ssl":
            server = smtplib.SMTP_SSL(host, port, timeout=TIMEOUT_SECONDS, context=ssl.create_default_context())
        else:
            server = smtplib.SMTP(host, port, timeout=TIMEOUT_SECONDS)
        with server:
            if security == "starttls":
                server.starttls(context=ssl.create_default_context())
            if _setting("SMTP_USER") and _setting("SMTP_PASSWORD"):
                server.login(_setting("SMTP_USER"), _setting("SMTP_PASSWORD"))
            server.send_message(message)
        return True
    except (OSError, ValueError, smtplib.SMTPException) as exc:
        log.warning("email not sent (%s)", type(exc).__name__)
        return False
