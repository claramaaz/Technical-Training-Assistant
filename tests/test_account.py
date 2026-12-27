"""Profile, password, reset by email and two-step login, on a temporary database (skipped without PostgreSQL)."""
import io
import re
import time

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend import account, auth, mailer, totp
from backend.app import app

pytestmark = [pytest.mark.real_auth, pytest.mark.real_sessions]
EMAIL, PASSWORD, NEW = "mia@test.com", "correct-horse", "battery-staple"


# --- no database needed ---

def test_totp_matches_the_rfc_6238_vectors():
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"      # "12345678901234567890"
    for seconds, code in [(59, "287082"), (1111111109, "081804"), (1234567890, "005924"), (20000000000, "353130")]:
        assert totp.code_at(secret, seconds // 30) == code
        assert totp.matching_step(secret, code, now=seconds) == seconds // 30
        assert totp.matching_step(secret, code, now=seconds + 120) is None


def test_limiter_blocks_after_the_limit_and_clear_resets_it():
    limit = account.Limiter(2, 60)
    limit.check("a"), limit.check("a"), limit.check("b")
    with pytest.raises(account.HTTPException) as refused:
        limit.check("a")
    assert refused.value.status_code == 429
    limit.clear("a")
    limit.check("a")


def test_mfa_token_is_not_a_session_and_a_session_is_not_an_mfa_token():
    user = {"id": 1, "email": EMAIL, "role": "admin", "session_version": 0}
    assert auth.read_token(auth.make_mfa_token(user)) is None
    assert auth.read_mfa_token(auth.make_token(user)) is None
    assert auth.read_mfa_token(auth.make_mfa_token(user, now=time.time() - 600)) is None


def test_mailer_without_settings_sends_nothing(monkeypatch):
    monkeypatch.setattr(mailer, "_setting", lambda name, default=None: default)
    assert not mailer.configured() and mailer.send("a@b.c", "x", "y") is False


# --- with the database ---

@pytest.fixture
def site(db, pg_test_dsn, monkeypatch):
    """A site with one account; site.mails holds the emails (to, subject, text) instead of sending them."""
    db.execute("DELETE FROM users")
    db.execute("INSERT INTO users (email, password_hash, role) VALUES (%s, %s, 'learner')", (EMAIL, auth.hash_password(PASSWORD)))
    db.commit()
    monkeypatch.setattr(account, "connection_string", lambda: pg_test_dsn)
    monkeypatch.setattr(auth, "connection_string", lambda: pg_test_dsn)
    for limit in (account.login_limit, account.secret_limit, account.forgot_limit):
        limit.failures.clear()

    class Site:
        mails = []
        browser = staticmethod(lambda: TestClient(app))

        def login(self, password=PASSWORD):
            client = TestClient(app)
            client.answer = client.post("/login", json={"email": EMAIL, "password": password})
            return client

    site = Site()
    site.mails, site.db = [], db
    monkeypatch.setattr(mailer, "configured", lambda: True)
    monkeypatch.setattr(mailer, "public_url", lambda: "https://site.test")
    monkeypatch.setattr(mailer, "send", lambda *mail: site.mails.append(mail) or True)
    return site


def reset_token(site):
    return re.search(r"https://site\.test/#/reset/(\S+)", site.mails[-1][2]).group(1)


def turn_on(client, monkeypatch):
    """Two-step login on, with a clock the test moves. Returns (secret, recovery codes, clock)."""
    clock = {"now": 1_800_000_000.0}
    real = totp.matching_step
    monkeypatch.setattr(totp, "matching_step", lambda secret, code: real(secret, code, clock["now"]))
    setup = client.post("/me/mfa/setup", json={"password": PASSWORD}).json()
    assert setup["qr"].startswith("data:image/svg+xml")
    r = client.post("/me/mfa/enable", json={"code": totp.code_at(setup["secret"], int(clock["now"] // 30))})
    clock["now"] += 90
    return setup["secret"], r.json()["recovery_codes"], clock


def test_profile_name_and_picture(site):
    client = site.login()
    assert client.get("/me/profile").json()["name"] is None and client.get("/me/avatar").status_code == 404
    assert client.patch("/me/profile", json={"name": "  Mia   B "}).json() == {"name": "Mia B"}
    picture = io.BytesIO()
    Image.new("RGBA", (600, 300), "red").save(picture, "PNG")
    assert client.put("/me/avatar", files={"file": ("a.png", picture.getvalue())}).status_code == 200
    stored = client.get("/me/avatar")
    image = Image.open(io.BytesIO(stored.content))
    assert stored.headers["content-type"] == "image/jpeg" and image.format == "JPEG" and image.size == (256, 256)
    assert client.get("/me/profile").json()["avatar_version"]
    assert client.put("/me/avatar", files={"file": ("a.png", b"<svg onload=alert(1)>")}).status_code == 422
    client.delete("/me/avatar")
    assert client.get("/me/avatar").status_code == 404


@pytest.mark.parametrize("method,path", [("GET", "/me/profile"), ("PATCH", "/me/profile"), ("PUT", "/me/avatar"),
    ("DELETE", "/me/avatar"), ("GET", "/me/avatar"), ("POST", "/me/password"), ("POST", "/me/logout-everywhere"),
    ("POST", "/me/mfa/setup"), ("POST", "/me/mfa/enable"), ("POST", "/me/mfa/disable"), ("POST", "/me/mfa/recovery-codes")])
def test_account_routes_need_a_login(method, path):
    assert TestClient(app).request(method, path).status_code == 401


def test_change_password_keeps_this_session_and_ends_the_others(site):
    here, other = site.login(), site.login()
    change = lambda current, new: here.post("/me/password", json={"current_password": current, "new_password": new})
    assert change("wrong-one", NEW).status_code == 400
    assert change(PASSWORD, "short").status_code == 422 and change(PASSWORD, PASSWORD).status_code == 422
    assert other.get("/me").status_code == 200
    assert change(PASSWORD, NEW).status_code == 200
    assert here.get("/me").status_code == 200 and other.get("/me").status_code == 401
    assert site.login().answer.status_code == 401 and site.login(NEW).answer.status_code == 200
    assert site.mails[-1][0] == EMAIL and NEW not in site.mails[-1][2]


def test_logout_everywhere_deleted_account_and_changed_role_take_effect_at_once(site):
    one, two = site.login(), site.login()
    one.post("/me/logout-everywhere")
    assert one.get("/me").status_code == two.get("/me").status_code == 401
    client = site.login()
    site.db.execute("UPDATE users SET role = 'admin'"), site.db.commit()
    assert client.get("/admin/ping").status_code == 200
    site.db.execute("DELETE FROM users"), site.db.commit()
    assert client.get("/me").status_code == 401


def test_wrong_passwords_are_limited(site):
    codes = [site.login("nope-nope").answer.status_code for _ in range(11)]
    assert codes == [401] * 10 + [429]


def test_forgot_password_does_not_say_if_the_account_exists(site):
    known = site.browser().post("/password/forgot", json={"email": " Mia@Test.com"})
    unknown = site.browser().post("/password/forgot", json={"email": "nobody@test.com"})
    assert known.status_code == unknown.status_code == 202 and known.json() == unknown.json()
    assert [m[0] for m in site.mails] == [EMAIL]


def test_reset_link_works_once_and_ends_sessions(site):
    logged_in = site.login()
    site.browser().post("/password/forgot", json={"email": EMAIL})
    token = reset_token(site)
    assert site.db.execute("SELECT count(*) FROM password_resets WHERE token_hash = %s", (token,)).fetchone()[0] == 0  # hashed
    reset = lambda password: site.browser().post("/password/reset", json={"token": token, "new_password": password})
    assert reset("short").status_code == 422           # does not use the link up
    assert reset(NEW).status_code == 200 and reset("another-one").status_code == 400
    assert logged_in.get("/me").status_code == 401 and site.login(NEW).answer.status_code == 200


def test_expired_reset_link_is_refused_and_a_second_request_waits(site):
    for _ in range(2):
        site.browser().post("/password/forgot", json={"email": EMAIL})
    assert len(site.mails) == 1
    site.db.execute("UPDATE password_resets SET expires_at = now() - interval '1 second'"), site.db.commit()
    r = site.browser().post("/password/reset", json={"token": reset_token(site), "new_password": NEW})
    assert r.status_code == 400 and site.login().answer.status_code == 200


def test_forgot_password_says_so_when_the_site_cannot_send_email(site, monkeypatch):
    monkeypatch.setattr(mailer, "configured", lambda: False)
    assert site.browser().post("/password/forgot", json={"email": EMAIL}).status_code == 503


def test_two_step_login(site, monkeypatch):
    secret, recovery, clock = turn_on(site.login(), monkeypatch)
    assert len(set(recovery)) == 8
    client = site.login()
    assert client.answer.json().keys() == {"mfa_required", "mfa_token"} and client.get("/me").status_code == 401
    send = lambda c, code: c.post("/login/mfa", json={"mfa_token": c.answer.json()["mfa_token"], "code": code})
    code = totp.code_at(secret, int(clock["now"] // 30))
    assert send(client, "000000" if code != "000000" else "111111").status_code == 400
    assert send(client, code).status_code == 200 and client.get("/me").status_code == 200
    assert send(site.login(), code).status_code == 400                       # a code works once
    assert send(site.login(), recovery[0].upper()).status_code == 200
    assert send(site.login(), recovery[0]).status_code == 400                # so does a recovery code
    assert client.get("/me/profile").json()["recovery_codes_left"] == 7


def test_codes_are_limited(site, monkeypatch):
    turn_on(site.login(), monkeypatch)
    client = site.login()
    token = client.answer.json()["mfa_token"]
    codes = [client.post("/login/mfa", json={"mfa_token": token, "code": "abcdefgh"}).status_code for _ in range(6)]
    assert codes == [400] * 5 + [429]


def test_setup_alone_changes_nothing_and_needs_the_password(site):
    client = site.login()
    assert client.post("/me/mfa/setup", json={"password": "wrong-one"}).status_code == 400
    client.post("/me/mfa/setup", json={"password": PASSWORD})
    assert client.post("/me/mfa/enable", json={"code": "abcdef"}).status_code == 400
    assert site.login().get("/me").status_code == 200


def test_turning_off_needs_password_and_code_and_reset_keeps_it_on(site, monkeypatch):
    client = site.login()
    _, recovery, _ = turn_on(client, monkeypatch)
    site.browser().post("/password/forgot", json={"email": EMAIL})
    site.browser().post("/password/reset", json={"token": reset_token(site), "new_password": NEW})
    client = site.login(NEW)
    assert client.answer.json()["mfa_required"]
    client.post("/login/mfa", json={"mfa_token": client.answer.json()["mfa_token"], "code": recovery[0]})
    off = lambda password, code: client.post("/me/mfa/disable", json={"password": password, "code": code}).status_code
    assert off("wrong-one", recovery[1]) == 400 and off(NEW, "abcdefgh") == 400 and off(NEW, recovery[1]) == 200
    assert site.login(NEW).get("/me").status_code == 200


def test_admin_command_turns_two_step_login_off(site, monkeypatch):
    import create_user
    turn_on(site.login(), monkeypatch)
    assert create_user.reset_mfa(site.db, EMAIL) and not create_user.reset_mfa(site.db, "nobody@test.com")
    assert site.login().get("/me").status_code == 200
